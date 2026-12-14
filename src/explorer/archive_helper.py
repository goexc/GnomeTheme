#!/usr/bin/env python3
"""
Aero7 Explorer - Pure-Stdlib Archive Helper (ZIP & TAR.*)
Provides archive format detection, path-traversal protection (Zip/Tar Slip),
and chunked async compress/extract workers compatible with OperationContext.
Zero third-party dependencies (uses Python stdlib zipfile + tarfile only).
"""

from __future__ import annotations

import inspect
import os
import stat
import tarfile
import time
import zipfile
from pathlib import Path
from typing import Any, Callable

CHUNK_SIZE = 256 * 1024  # 256 KiB streaming I/O buffer
MAX_EXTRACTED_BYTES = 4 * 1024 * 1024 * 1024  # 4 GiB decompression bomb safety cap


class ArchiveExtractionLimitError(ValueError):
    """Raised when actual decompressed bytes exceed the configured safety limit."""

SUPPORTED_TAR_SUFFIXES: tuple[str, ...] = (
    ".tar.gz",
    ".tar.bz2",
    ".tar.xz",
    ".tgz",
    ".tbz2",
    ".tbz",
    ".txz",
    ".tar",
)

SUPPORTED_ARCHIVE_SUFFIXES: tuple[str, ...] = (".zip",) + SUPPORTED_TAR_SUFFIXES


def is_supported_archive(path_or_name: str | Path | None) -> bool:
    """Return True if path/filename has a supported .zip or .tar.* extension."""
    if not path_or_name:
        return False
    low = str(path_or_name).lower()
    return any(low.endswith(sfx) for sfx in SUPPORTED_ARCHIVE_SUFFIXES)


def is_zip_archive(path_or_name: str | Path | None) -> bool:
    if not path_or_name:
        return False
    return str(path_or_name).lower().endswith(".zip")


def is_tar_archive(path_or_name: str | Path | None) -> bool:
    if not path_or_name:
        return False
    low = str(path_or_name).lower()
    return any(low.endswith(sfx) for sfx in SUPPORTED_TAR_SUFFIXES)


def archive_extract_folder_name(archive_path: Path) -> str:
    """Derive a clean subfolder name by stripping compound archive extensions."""
    name = archive_path.name
    low = name.lower()
    for sfx in SUPPORTED_ARCHIVE_SUFFIXES:
        if low.endswith(sfx):
            stripped = name[: -len(sfx)].rstrip(". ")
            return stripped or "Extracted"
    return archive_path.stem or "Extracted"


def unique_dest_path(dest_dir: Path, name: str, *, is_dir_hint: bool = False) -> Path:
    """Return a non-colliding path inside dest_dir, appending ' (2)', ' (3)', etc."""
    cand = dest_dir / name
    if not cand.exists() and not cand.is_symlink():
        return cand
    if is_dir_hint or cand.is_dir():
        stem, suffix = name, ""
    else:
        # Handle compound tar suffixes nicely when auto-renaming archives
        low = name.lower()
        matched_sfx = ""
        for sfx in SUPPORTED_TAR_SUFFIXES:
            if low.endswith(sfx) and len(name) > len(sfx):
                matched_sfx = name[-len(sfx) :]
                break
        if matched_sfx:
            stem = name[: -len(matched_sfx)]
            suffix = matched_sfx
        elif name.startswith(".") and name.count(".") == 1:
            stem, suffix = name, ""
        else:
            stem = cand.stem
            suffix = cand.suffix
    idx = 2
    while True:
        cand = dest_dir / f"{stem} ({idx}){suffix}"
        if not cand.exists() and not cand.is_symlink():
            return cand
        idx += 1


def default_zip_target(src_paths: list[Path], dest_dir: Path) -> Path:
    """Compute default non-colliding .zip path for compressing one or more items."""
    if len(src_paths) == 1:
        p = src_paths[0]
        if p.is_dir():
            base_name = p.name
        elif p.name.startswith(".") and p.name.count(".") == 1:
            base_name = p.name
        else:
            base_name = p.stem or p.name
        candidate = f"{base_name}.zip"
    else:
        parent_name = dest_dir.name or "Archive"
        candidate = f"{parent_name}.zip"
    return unique_dest_path(dest_dir, candidate, is_dir_hint=False)


def _is_within_dir(base_real: str, candidate_real: str) -> bool:
    """Return True iff candidate_real equals base_real or lies inside base_real."""
    b = os.path.normcase(base_real)
    c = os.path.normcase(candidate_real)
    if c == b:
        return True
    prefix = b if b.endswith(os.sep) else b + os.sep
    return c.startswith(prefix)


def _assert_no_symlink_escape(
    dest_dir: Path,
    target: Path,
    *,
    allow_target_symlink: bool = False,
) -> Path:
    """
    Verify that target and every existing ancestor up to target.parent stay
    strictly inside os.path.realpath(dest_dir) after symlink resolution.
    Raises ValueError on any symlink or lexical escape attempt.
    """
    try:
        dest_real = os.path.realpath(str(dest_dir))
        dest_abs = os.path.abspath(str(dest_dir))
        target_abs = os.path.abspath(str(target))
    except OSError as exc:
        raise ValueError(f"Unsafe archive target path: {target}") from exc

    if _is_within_dir(dest_real, target_abs):
        rel = os.path.relpath(target_abs, dest_real)
    elif _is_within_dir(dest_abs, target_abs):
        rel = os.path.relpath(target_abs, dest_abs)
    else:
        raise ValueError(f"Unsafe archive target outside destination: {target}")

    if rel in ("", ".") or rel == ".." or rel.startswith(".." + os.sep):
        raise ValueError(f"Unsafe archive target outside destination: {target}")

    parts = [p for p in Path(rel).parts if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        raise ValueError(f"Unsafe archive target outside destination: {target}")

    cur = dest_real
    for part in parts[:-1]:
        cur = os.path.join(cur, part)
        try:
            real_cur = os.path.realpath(cur)
        except OSError as exc:
            raise ValueError(f"Unsafe archive ancestor path: {target}") from exc
        if not _is_within_dir(dest_real, real_cur):
            raise ValueError(f"Symlink escape detected in ancestor of {target}")

    cur_target = os.path.join(cur, parts[-1])
    if not allow_target_symlink:
        try:
            real_target = os.path.realpath(cur_target)
        except OSError as exc:
            raise ValueError(f"Unsafe archive target path: {target}") from exc
        if real_target == dest_real or not _is_within_dir(dest_real, real_target):
            raise ValueError(f"Symlink escape detected for archive target {target}")
    return Path(cur_target)


def _open_file_nofollow_wb(path: Path):
    """Open a regular file for writing without ever following a symlink."""
    if path.is_symlink():
        path.unlink()
    flags = (
        os.O_WRONLY
        | os.O_CREAT
        | os.O_TRUNC
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_BINARY", 0)
    )
    fd = os.open(str(path), flags, 0o644)
    try:
        return os.fdopen(fd, "wb")
    except Exception:
        os.close(fd)
        raise


def safe_member_target(
    dest_base: Path,
    member_name: str,
    *,
    is_symlink_member: bool = False,
) -> Path | None:
    """
    Resolve an archive member path inside dest_base while blocking Zip/Tar Slip
    path traversal (absolute paths, Windows drive letters, '..' escapes, NUL bytes,
    and symlink-based escapes across existing ancestors).
    Returns None if the member path is unsafe or empty.
    """
    if not member_name or "\x00" in member_name:
        return None
    normalized = member_name.replace("\\", "/")
    if normalized.startswith("/"):
        return None
    # Reject drive-letter prefixes like C:/...
    if len(normalized) >= 2 and normalized[1] == ":" and normalized[0].isalpha():
        return None

    parts: list[str] = []
    for part in normalized.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            return None
        parts.append(part)

    if not parts:
        return None

    base_resolved = os.path.abspath(str(dest_base))
    candidate = os.path.abspath(os.path.join(base_resolved, *parts))
    try:
        common = os.path.commonpath([base_resolved, candidate])
    except ValueError:
        return None
    if common != base_resolved or candidate == base_resolved:
        return None

    try:
        dest_real = os.path.realpath(str(dest_base))
        cur = dest_real
        for part in parts[:-1]:
            cur = os.path.join(cur, part)
            if os.path.lexists(cur):
                real_cur = os.path.realpath(cur)
                if not _is_within_dir(dest_real, real_cur):
                    return None
        cur_target = os.path.join(cur, parts[-1])
        if not is_symlink_member:
            real_target = os.path.realpath(cur_target)
            if real_target == dest_real or not _is_within_dir(dest_real, real_target):
                return None
    except OSError:
        return None

    return Path(candidate)


def _resolve_archive_conflict(
    ctx: Any,
    *,
    src_name: str,
    src_size: int,
    src_mtime: float,
    dest_path: Path,
    src_path: Path | None = None,
    remaining_conflicts: int = 0,
) -> str:
    """Call ctx.resolve_conflict while keeping backward compatibility with 5-arg stubs."""
    fn = ctx.resolve_conflict
    kwargs: dict[str, Any] = {
        "src_name": src_name,
        "src_size": src_size,
        "src_mtime": src_mtime,
        "dest_path": dest_path,
        "is_dir": False,
    }
    try:
        params = inspect.signature(fn).parameters
        accepts_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
        if accepts_var_kw or "src_path" in params:
            kwargs["src_path"] = src_path
        if accepts_var_kw or "remaining_conflicts" in params:
            kwargs["remaining_conflicts"] = max(0, int(remaining_conflicts))
    except (TypeError, ValueError):
        pass
    return str(fn(**kwargs))


def _clamp_zip_datetime(dt: tuple[int, int, int, int, int, int]) -> tuple[int, int, int, int, int, int]:
    """ZIP format only supports timestamps >= 1980-01-01 00:00:00."""
    if dt[0] < 1980:
        return (1980, 1, 1, 0, 0, 0)
    if dt[0] > 2107:
        return (2107, 12, 31, 23, 59, 58)
    return dt


def _zip_info_mtime(info: zipfile.ZipInfo) -> float:
    try:
        dt = info.date_time
        return time.mktime((dt[0], dt[1], dt[2], dt[3], dt[4], dt[5], 0, 0, -1))
    except Exception:
        return 0.0


def _collect_compress_plan(
    src_paths: list[Path],
    zip_out_path: Path,
    is_cancelled: Callable[[], bool],
) -> tuple[list[tuple[Path, str, int, bool]], int]:
    """
    Scan source files/folders for ZIP compression.
    Returns (plan_items, total_bytes) where each plan item is:
      (source_path, arcname, size_bytes, is_dir)
    """
    plan: list[tuple[Path, str, int, bool]] = []
    total_bytes = 0
    out_resolved = os.path.abspath(str(zip_out_path))

    for src in src_paths:
        if is_cancelled():
            break
        if not src.exists():
            continue
        src_abs = os.path.abspath(str(src))
        if src_abs == out_resolved:
            continue

        if src.is_dir() and not src.is_symlink():
            root_arc = src.name
            has_any_child = False
            stack: list[tuple[Path, str]] = [(src, root_arc)]
            while stack:
                if is_cancelled():
                    break
                cur_dir, cur_arc = stack.pop()
                children: list[os.DirEntry[str]] = []
                try:
                    with os.scandir(cur_dir) as it:
                        children = sorted(it, key=lambda d: d.name.lower())
                except OSError:
                    continue
                if not children:
                    plan.append((cur_dir, cur_arc.rstrip("/") + "/", 0, True))
                    continue
                has_any_child = True
                # Push subdirs in reverse so alphabetical order is preserved when popping
                subdirs: list[tuple[Path, str]] = []
                for entry in children:
                    if is_cancelled():
                        break
                    child_p = Path(entry.path)
                    if os.path.abspath(entry.path) == out_resolved:
                        continue
                    child_arc = f"{cur_arc}/{entry.name}"
                    try:
                        if entry.is_symlink():
                            # Avoid symlink recursion loops; store regular file targets if file, skip dir symlinks
                            if entry.is_file(follow_symlinks=True):
                                sz = entry.stat(follow_symlinks=True).st_size
                                plan.append((child_p, child_arc, sz, False))
                                total_bytes += sz
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            subdirs.append((child_p, child_arc))
                        elif entry.is_file(follow_symlinks=False):
                            sz = entry.stat(follow_symlinks=False).st_size
                            plan.append((child_p, child_arc, sz, False))
                            total_bytes += sz
                    except OSError:
                        continue
                for sd in reversed(subdirs):
                    stack.append(sd)
            if not has_any_child and not plan:
                plan.append((src, root_arc.rstrip("/") + "/", 0, True))
        else:
            try:
                sz = src.stat().st_size
            except OSError:
                sz = 0
            plan.append((src, src.name, sz, False))
            total_bytes += sz

    return plan, total_bytes


def compress_to_zip_worker(
    src_paths: list[Path],
    zip_out_path: Path,
    ctx: Any,
) -> Path:
    """
    Async worker compressing src_paths into zip_out_path with chunked streaming,
    pause/cancel support, and real-time byte progress updates through ctx.
    """
    ctx.set_phase_scanning()
    plan, total_bytes = _collect_compress_plan(src_paths, zip_out_path, ctx.is_cancelled)
    if ctx.is_cancelled():
        return zip_out_path

    file_items = [item for item in plan if not item[3]]
    total_items = max(len(file_items), len(plan), 1)
    ctx.set_totals(total_items=total_items, total_bytes=total_bytes)

    zip_out_path.parent.mkdir(parents=True, exist_ok=True)
    completed_ok = False
    try:
        with zipfile.ZipFile(
            zip_out_path,
            mode="w",
            compression=zipfile.ZIP_DEFLATED,
            allowZip64=True,
        ) as zf:
            for src_p, arcname, sz, is_dir in plan:
                ctx.wait_if_paused()
                if ctx.is_cancelled():
                    break

                ctx.set_current_item(
                    name=src_p.name,
                    src_dir=str(src_p.parent),
                    dst_dir=str(zip_out_path),
                )

                try:
                    if is_dir:
                        zinfo = zipfile.ZipInfo(arcname)
                        try:
                            st = src_p.stat()
                            zinfo.date_time = _clamp_zip_datetime(time.localtime(st.st_mtime)[:6])
                            zinfo.external_attr = (stat.S_IMODE(st.st_mode) & 0xFFFF) << 16 | 0x10
                        except OSError:
                            zinfo.date_time = (1980, 1, 1, 0, 0, 0)
                        zf.writestr(zinfo, b"")
                        ctx.item_done()
                    else:
                        zinfo = zipfile.ZipInfo.from_file(src_p, arcname)
                        zinfo.date_time = _clamp_zip_datetime(zinfo.date_time)
                        zinfo.compress_type = zipfile.ZIP_DEFLATED
                        use_zip64 = sz >= (1 << 31)
                        with open(src_p, "rb") as in_f, zf.open(zinfo, "w", force_zip64=use_zip64) as out_f:
                            while True:
                                ctx.wait_if_paused()
                                if ctx.is_cancelled():
                                    break
                                buf = in_f.read(CHUNK_SIZE)
                                if not buf:
                                    break
                                out_f.write(buf)
                                ctx.add_bytes(len(buf))
                        if ctx.is_cancelled():
                            break
                        ctx.item_done()
                except Exception as exc:
                    ctx.record_error(f"{src_p.name}: {exc}")
                    ctx.item_done()

            completed_ok = not ctx.is_cancelled()
    finally:
        if not completed_ok:
            try:
                if zip_out_path.exists():
                    zip_out_path.unlink()
            except OSError:
                pass

    return zip_out_path


def _extract_zip(
    archive_path: Path,
    dest_dir: Path,
    ctx: Any,
    *,
    max_extracted_bytes: int = MAX_EXTRACTED_BYTES,
) -> None:
    extracted_bytes = 0
    with zipfile.ZipFile(archive_path, "r") as zf:
        infos = zf.infolist()
        file_infos = [i for i in infos if not i.is_dir()]
        total_bytes = sum(max(0, i.file_size) for i in file_infos)
        ctx.set_totals(total_items=max(len(file_infos), 1), total_bytes=total_bytes)

        # Pre-count colliding file members so Conflict dialog shows "next N conflicts"
        pending_conflicts = 0
        for fi in file_infos:
            cand = safe_member_target(dest_dir, fi.filename)
            if cand is not None and (cand.exists() or cand.is_symlink()):
                pending_conflicts += 1

        for info in infos:
            ctx.wait_if_paused()
            if ctx.is_cancelled():
                break

            target = safe_member_target(dest_dir, info.filename)
            if target is None:
                # Ignore bare root directory entries like "./" silently; warn on actual traversal
                cleaned = info.filename.replace("\\", "/").strip("/")
                if cleaned not in ("", "."):
                    ctx.record_error(ctx.t("op.err_unsafe_archive_path", name=info.filename))
                continue

            if info.is_dir():
                try:
                    _assert_no_symlink_escape(dest_dir, target)
                    target.mkdir(parents=True, exist_ok=True)
                except (OSError, ValueError) as exc:
                    ctx.record_error(f"{info.filename}: {exc}")
                continue

            ctx.set_current_item(
                name=target.name,
                src_dir=archive_path.name,
                dst_dir=str(target.parent),
            )

            try:
                _assert_no_symlink_escape(dest_dir, target)
                target.parent.mkdir(parents=True, exist_ok=True)
                final_target = target
                if final_target.exists() or final_target.is_symlink():
                    pending_conflicts = max(0, pending_conflicts - 1)
                    src_mtime = _zip_info_mtime(info)
                    decision = _resolve_archive_conflict(
                        ctx,
                        src_name=target.name,
                        src_size=max(0, info.file_size),
                        src_mtime=src_mtime,
                        dest_path=final_target,
                        src_path=archive_path / info.filename,
                        remaining_conflicts=pending_conflicts,
                    )
                    if decision == "cancel":
                        break
                    if decision == "skip":
                        ctx.add_bytes(max(0, info.file_size))
                        ctx.item_done()
                        continue
                    if decision == "keep_both":
                        final_target = unique_dest_path(target.parent, target.name, is_dir_hint=False)
                    elif decision == "replace":
                        if final_target.is_dir() and not final_target.is_symlink():
                            ctx.record_error(f"{target.name}: destination is a directory")
                            ctx.item_done()
                            continue

                _assert_no_symlink_escape(dest_dir, final_target)
                bomb_error: ArchiveExtractionLimitError | None = None
                with zf.open(info, "r") as in_f, _open_file_nofollow_wb(final_target) as out_f:
                    while True:
                        ctx.wait_if_paused()
                        if ctx.is_cancelled():
                            break
                        buf = in_f.read(CHUNK_SIZE)
                        if not buf:
                            break
                        extracted_bytes += len(buf)
                        if max_extracted_bytes > 0 and extracted_bytes > max_extracted_bytes:
                            bomb_error = ArchiveExtractionLimitError(
                                f"Archive extraction exceeded limit of {max_extracted_bytes} bytes"
                            )
                            break
                        out_f.write(buf)
                        ctx.add_bytes(len(buf))

                if bomb_error is not None:
                    try:
                        final_target.unlink(missing_ok=True)
                    except OSError:
                        pass
                    raise bomb_error

                if ctx.is_cancelled():
                    try:
                        final_target.unlink(missing_ok=True)
                    except OSError:
                        pass
                    break

                # Restore safe permission bits & mtime if stored in Unix ZIP metadata
                unix_mode = (info.external_attr >> 16) & 0o777
                if unix_mode and not final_target.is_symlink():
                    try:
                        os.chmod(final_target, unix_mode)
                    except OSError:
                        pass
                mtime = _zip_info_mtime(info)
                if mtime > 0 and not final_target.is_symlink():
                    try:
                        os.utime(final_target, (mtime, mtime))
                    except OSError:
                        pass
                ctx.item_done()
            except ArchiveExtractionLimitError:
                raise
            except Exception as exc:
                ctx.record_error(f"{info.filename}: {exc}")
                ctx.item_done()

        if not file_infos and not ctx.is_cancelled():
            ctx.item_done()


def _extract_tar(
    archive_path: Path,
    dest_dir: Path,
    ctx: Any,
    *,
    max_extracted_bytes: int = MAX_EXTRACTED_BYTES,
) -> None:
    extracted_bytes = 0
    dest_real = os.path.realpath(str(dest_dir))
    with tarfile.open(archive_path, "r:*") as tf:
        members = tf.getmembers()
        file_members = [m for m in members if m.isfile()]
        total_bytes = sum(max(0, m.size) for m in file_members)
        ctx.set_totals(total_items=max(len(file_members), 1), total_bytes=total_bytes)

        pending_conflicts = 0
        for fm in file_members:
            cand = safe_member_target(dest_dir, fm.name)
            if cand is not None and (cand.exists() or cand.is_symlink()):
                pending_conflicts += 1

        for member in members:
            ctx.wait_if_paused()
            if ctx.is_cancelled():
                break

            target = safe_member_target(dest_dir, member.name, is_symlink_member=member.issym())
            if target is None:
                cleaned = member.name.replace("\\", "/").strip("/")
                if cleaned not in ("", "."):
                    ctx.record_error(ctx.t("op.err_unsafe_archive_path", name=member.name))
                continue

            if member.isdir():
                try:
                    _assert_no_symlink_escape(dest_dir, target)
                    target.mkdir(parents=True, exist_ok=True)
                except (OSError, ValueError) as exc:
                    ctx.record_error(f"{member.name}: {exc}")
                continue

            if member.issym():
                # Allow relative symlinks only if resolved target (from realpath(parent)) stays inside dest_real
                try:
                    link_target = member.linkname
                    norm_link = (link_target or "").replace("\\", "/")
                    has_drive = len(norm_link) >= 2 and norm_link[1] == ":" and norm_link[0].isalpha()
                    if (
                        not link_target
                        or "\x00" in link_target
                        or os.path.isabs(link_target)
                        or norm_link.startswith("/")
                        or has_drive
                    ):
                        ctx.record_error(ctx.t("op.err_unsafe_archive_path", name=member.name))
                        continue
                    _assert_no_symlink_escape(dest_dir, target, allow_target_symlink=True)
                    real_parent = os.path.realpath(str(target.parent))
                    if not _is_within_dir(dest_real, real_parent):
                        ctx.record_error(ctx.t("op.err_unsafe_archive_path", name=member.name))
                        continue
                    resolved_link = os.path.realpath(os.path.join(real_parent, link_target))
                    if not _is_within_dir(dest_real, resolved_link):
                        ctx.record_error(ctx.t("op.err_unsafe_archive_path", name=member.name))
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    real_parent_after = os.path.realpath(str(target.parent))
                    resolved_link_after = os.path.realpath(os.path.join(real_parent_after, link_target))
                    if not _is_within_dir(dest_real, real_parent_after) or not _is_within_dir(
                        dest_real, resolved_link_after
                    ):
                        ctx.record_error(ctx.t("op.err_unsafe_archive_path", name=member.name))
                        continue
                    if not target.exists() and not target.is_symlink():
                        os.symlink(link_target, target)
                except (OSError, ValueError) as exc:
                    ctx.record_error(f"{member.name}: {exc}")
                continue

            if not member.isfile():
                continue

            ctx.set_current_item(
                name=target.name,
                src_dir=archive_path.name,
                dst_dir=str(target.parent),
            )

            try:
                _assert_no_symlink_escape(dest_dir, target)
                target.parent.mkdir(parents=True, exist_ok=True)
                final_target = target
                if final_target.exists() or final_target.is_symlink():
                    pending_conflicts = max(0, pending_conflicts - 1)
                    decision = _resolve_archive_conflict(
                        ctx,
                        src_name=target.name,
                        src_size=max(0, member.size),
                        src_mtime=float(member.mtime or 0.0),
                        dest_path=final_target,
                        src_path=archive_path / member.name,
                        remaining_conflicts=pending_conflicts,
                    )
                    if decision == "cancel":
                        break
                    if decision == "skip":
                        ctx.add_bytes(max(0, member.size))
                        ctx.item_done()
                        continue
                    if decision == "keep_both":
                        final_target = unique_dest_path(target.parent, target.name, is_dir_hint=False)
                    elif decision == "replace":
                        if final_target.is_dir() and not final_target.is_symlink():
                            ctx.record_error(f"{target.name}: destination is a directory")
                            ctx.item_done()
                            continue

                _assert_no_symlink_escape(dest_dir, final_target)
                in_f = tf.extractfile(member)
                if in_f is None:
                    ctx.item_done()
                    continue
                bomb_error: ArchiveExtractionLimitError | None = None
                with in_f, _open_file_nofollow_wb(final_target) as out_f:
                    while True:
                        ctx.wait_if_paused()
                        if ctx.is_cancelled():
                            break
                        buf = in_f.read(CHUNK_SIZE)
                        if not buf:
                            break
                        extracted_bytes += len(buf)
                        if max_extracted_bytes > 0 and extracted_bytes > max_extracted_bytes:
                            bomb_error = ArchiveExtractionLimitError(
                                f"Archive extraction exceeded limit of {max_extracted_bytes} bytes"
                            )
                            break
                        out_f.write(buf)
                        ctx.add_bytes(len(buf))

                if bomb_error is not None:
                    try:
                        final_target.unlink(missing_ok=True)
                    except OSError:
                        pass
                    raise bomb_error

                if ctx.is_cancelled():
                    try:
                        final_target.unlink(missing_ok=True)
                    except OSError:
                        pass
                    break

                safe_mode = member.mode & 0o777
                if safe_mode and not final_target.is_symlink():
                    try:
                        os.chmod(final_target, safe_mode)
                    except OSError:
                        pass
                if member.mtime > 0 and not final_target.is_symlink():
                    try:
                        os.utime(final_target, (member.mtime, member.mtime))
                    except OSError:
                        pass
                ctx.item_done()
            except ArchiveExtractionLimitError:
                raise
            except Exception as exc:
                ctx.record_error(f"{member.name}: {exc}")
                ctx.item_done()

        if not file_members and not ctx.is_cancelled():
            ctx.item_done()


def extract_archive_worker(
    archive_path: Path,
    dest_dir: Path,
    to_subfolder: bool,
    ctx: Any,
    *,
    max_extracted_bytes: int = MAX_EXTRACTED_BYTES,
) -> Path:
    """
    Async worker extracting .zip or .tar.* into dest_dir (or a new subfolder inside it).
    """
    ctx.set_phase_scanning()
    created_sub: Path | None = None
    actual_dest = dest_dir
    if to_subfolder:
        folder_name = archive_extract_folder_name(archive_path)
        actual_dest = unique_dest_path(dest_dir, folder_name, is_dir_hint=True)
        actual_dest.mkdir(parents=True, exist_ok=True)
        created_sub = actual_dest
    else:
        actual_dest.mkdir(parents=True, exist_ok=True)

    ctx.set_locations(src_label=archive_path.name, dst_label=actual_dest.name or str(actual_dest))

    try:
        if is_zip_archive(archive_path):
            _extract_zip(archive_path, actual_dest, ctx, max_extracted_bytes=max_extracted_bytes)
        elif is_tar_archive(archive_path):
            _extract_tar(archive_path, actual_dest, ctx, max_extracted_bytes=max_extracted_bytes)
        else:
            ctx.record_error(f"Unsupported archive format: {archive_path.name}")
    except Exception as exc:
        ctx.record_error(f"{archive_path.name}: {exc}")
    finally:
        # Clean up empty created subfolder if cancelled before writing anything
        if ctx.is_cancelled() and created_sub is not None:
            try:
                if created_sub.exists() and not any(created_sub.iterdir()):
                    created_sub.rmdir()
            except OSError:
                pass

    return actual_dest
