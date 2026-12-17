#!/usr/bin/env python3
"""
Aero7 Explorer - Bottom Details Pane, Status Bar & 16KB-Capped Live Preview Pane

Extracted from aero7_explorer.py to isolate metadata inspection, async directory
item counting, status bar summaries, and image/video/text live previews.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
import shutil
import stat
import struct
import sys
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")

from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402


def _bootstrap_common_path() -> None:
    here = Path(__file__).resolve().parent
    candidates = (
        here.parent / "apps" / "common",
        Path.home() / ".local" / "share" / "aero7-apps" / "common",
        Path("/usr/share/aero7-glass-suite/apps/common"),
        here,
    )
    for cand in reversed(candidates):
        if cand.is_dir():
            s = str(cand)
            if s not in sys.path:
                sys.path.insert(0, s)


_bootstrap_common_path()

import fs_backend as fs  # noqa: E402
from aero7_window import make_color_icon  # noqa: E402
from properties_dialog import parse_image_dimensions  # noqa: E402
from thumbnailer import classify_media_kind  # noqa: E402

PREVIEW_TEXT_BYTE_CAP = 16384
PREVIEW_TEXT_CHAR_CAP = 4000
DRIVE_CRITICAL_THRESHOLD = 0.90
_METADATA_CACHE_MAX = 512


@dataclass(frozen=True)
class MediaMetadata:
    """Adaptive Details Pane metadata extracted via pure Python stdlib."""

    kind: str = "generic"  # "image" | "audio" | "generic"
    width: int | None = None
    height: int | None = None
    duration_sec: float | None = None
    artist: str = ""
    album: str = ""
    title: str = ""
    bitrate_kbps: int | None = None


_METADATA_CACHE: dict[tuple[str, float, int], MediaMetadata] = {}


def clear_metadata_cache() -> None:
    """Clear the Details Pane media metadata cache."""
    _METADATA_CACHE.clear()


def format_duration(seconds: float | None) -> str:
    """Format duration in Win7 Details Pane style (`M:SS` or `H:MM:SS`)."""
    if seconds is None or seconds < 0:
        return ""
    total = int(round(seconds))
    hrs = total // 3600
    mins = (total % 3600) // 60
    secs = total % 60
    if hrs > 0:
        return f"{hrs}:{mins:02d}:{secs:02d}"
    return f"{mins}:{secs:02d}"


def _parse_vorbis_comment_block(blob: bytes) -> dict[str, str]:
    """Parse a Vorbis Comment payload (`vendor_len + vendor + count + comments`)."""
    tags: dict[str, str] = {}
    if len(blob) < 8:
        return tags
    pos = 0
    vendor_len = struct.unpack_from("<I", blob, pos)[0]
    pos += 4 + vendor_len
    if pos + 4 > len(blob):
        return tags
    count = struct.unpack_from("<I", blob, pos)[0]
    pos += 4
    for _ in range(min(count, 256)):
        if pos + 4 > len(blob):
            break
        clen = struct.unpack_from("<I", blob, pos)[0]
        pos += 4
        if clen <= 0 or pos + clen > len(blob):
            break
        raw = blob[pos : pos + clen]
        pos += clen
        try:
            text = raw.decode("utf-8", errors="replace")
        except Exception:
            continue
        if "=" in text:
            k, v = text.split("=", 1)
            key = k.strip().upper()
            val = v.strip()
            if key and val and key not in tags:
                tags[key] = val
    return tags


def parse_wav_metadata(path: str | Path) -> MediaMetadata | None:
    """Pure-stdlib RIFF/WAVE header & optional INFO metadata parser."""
    try:
        with open(path, "rb") as fp:
            hdr = fp.read(12)
            if len(hdr) < 12 or hdr[:4] != b"RIFF" or hdr[8:12] != b"WAVE":
                return None
            byte_rate = 0
            data_size = 0
            artist = ""
            album = ""
            title = ""
            # Scan RIFF subchunks safely (bounded iterations)
            for _ in range(64):
                ch = fp.read(8)
                if len(ch) < 8:
                    break
                cid = ch[:4]
                csize = struct.unpack("<I", ch[4:8])[0]
                if cid == b"fmt " and csize >= 16:
                    fmt_data = fp.read(min(csize, 64))
                    if len(fmt_data) >= 16:
                        _afmt, _ch, _sr, byte_rate, _ba, _bps = struct.unpack("<HHIIHH", fmt_data[:16])
                    rem = csize - len(fmt_data)
                    if rem > 0:
                        fp.seek(rem, os.SEEK_CUR)
                elif cid == b"data":
                    data_size = csize
                    fp.seek(csize, os.SEEK_CUR)
                elif cid == b"LIST" and 4 <= csize <= 65536:
                    list_blob = fp.read(csize)
                    if list_blob[:4] == b"INFO":
                        pos = 4
                        while pos + 8 <= len(list_blob):
                            sid = list_blob[pos : pos + 4]
                            slen = struct.unpack_from("<I", list_blob, pos + 4)[0]
                            pos += 8
                            if pos + slen > len(list_blob):
                                break
                            val = list_blob[pos : pos + slen].rstrip(b"\x00").decode("utf-8", errors="replace").strip()
                            if sid == b"IART" and val and not artist:
                                artist = val
                            elif sid == b"IPRD" and val and not album:
                                album = val
                            elif sid == b"INAM" and val and not title:
                                title = val
                            pos += slen + (slen & 1)
                else:
                    fp.seek(csize, os.SEEK_CUR)
                if csize & 1:
                    fp.seek(1, os.SEEK_CUR)
            dur = (data_size / float(byte_rate)) if (byte_rate > 0 and data_size > 0) else None
            br = int(round((byte_rate * 8.0) / 1000.0)) if byte_rate > 0 else None
            return MediaMetadata(
                kind="audio",
                duration_sec=dur,
                artist=artist,
                album=album,
                title=title,
                bitrate_kbps=br,
            )
    except OSError:
        return None
    except Exception:
        return None


def parse_flac_metadata(path: str | Path) -> MediaMetadata | None:
    """Pure-stdlib FLAC STREAMINFO + VORBIS_COMMENT metadata parser."""
    try:
        p = Path(path)
        file_size = p.stat().st_size
        with open(p, "rb") as fp:
            if fp.read(4) != b"fLaC":
                return None
            dur: float | None = None
            artist = ""
            album = ""
            title = ""
            for _ in range(32):
                bh = fp.read(4)
                if len(bh) < 4:
                    break
                is_last = bool(bh[0] & 0x80)
                btype = bh[0] & 0x7F
                blen = (bh[1] << 16) | (bh[2] << 8) | bh[3]
                if btype == 0 and blen >= 34:
                    sinfo = fp.read(34)
                    if len(sinfo) == 34:
                        packed = struct.unpack(">Q", sinfo[10:18])[0]
                        sample_rate = (packed >> 44) & 0xFFFFF
                        total_samples = packed & 0xFFFFFFFFF
                        if sample_rate > 0 and total_samples > 0:
                            dur = total_samples / float(sample_rate)
                    if blen > 34:
                        fp.seek(blen - 34, os.SEEK_CUR)
                elif btype == 4 and 8 <= blen <= 262144:
                    blob = fp.read(blen)
                    tags = _parse_vorbis_comment_block(blob)
                    artist = tags.get("ARTIST") or tags.get("ALBUMARTIST") or artist
                    album = tags.get("ALBUM") or album
                    title = tags.get("TITLE") or title
                else:
                    fp.seek(blen, os.SEEK_CUR)
                if is_last:
                    break
            br = int(round((file_size * 8.0) / (dur * 1000.0))) if (dur and dur > 0 and file_size > 0) else None
            return MediaMetadata(
                kind="audio",
                duration_sec=dur,
                artist=artist,
                album=album,
                title=title,
                bitrate_kbps=br,
            )
    except OSError:
        return None
    except Exception:
        return None


def _read_ogg_page(fp: Any) -> tuple[int, bytes] | None:
    hdr = fp.read(27)
    if len(hdr) < 27 or hdr[:4] != b"OggS":
        return None
    granule = struct.unpack_from("<q", hdr, 6)[0]
    n_segs = hdr[26]
    segs = fp.read(n_segs)
    if len(segs) < n_segs:
        return None
    body_len = sum(segs)
    if body_len > 262144:
        return None
    body = fp.read(body_len)
    return granule, body


def parse_ogg_vorbis_metadata(path: str | Path) -> MediaMetadata | None:
    """Pure-stdlib Ogg Vorbis identification, Vorbis Comment & granule duration parser."""
    try:
        p = Path(path)
        file_size = p.stat().st_size
        with open(p, "rb") as fp:
            page1 = _read_ogg_page(fp)
            if page1 is None:
                return None
            _g1, body1 = page1
            if len(body1) < 28 or body1[:7] != b"\x01vorbis":
                return None
            sample_rate = struct.unpack_from("<I", body1, 12)[0]
            br_nom = struct.unpack_from("<i", body1, 20)[0]
            bitrate_kbps = int(round(br_nom / 1000.0)) if br_nom > 0 else None

            artist = ""
            album = ""
            title = ""
            # Check up to 3 subsequent pages for the \x03vorbis comment packet
            for _ in range(3):
                nxt = _read_ogg_page(fp)
                if nxt is None:
                    break
                _gn, body_n = nxt
                idx = body_n.find(b"\x03vorbis")
                if idx >= 0:
                    tags = _parse_vorbis_comment_block(body_n[idx + 7 :])
                    artist = tags.get("ARTIST") or tags.get("ALBUMARTIST") or artist
                    album = tags.get("ALBUM") or album
                    title = tags.get("TITLE") or title
                    break

            # Scan tail of file for final OggS page granule position to compute duration
            dur: float | None = None
            tail_window = min(file_size, 65536)
            if tail_window >= 27 and sample_rate > 0:
                fp.seek(file_size - tail_window)
                tail = fp.read(tail_window)
                pos = tail.rfind(b"OggS")
                while pos >= 0:
                    if pos + 14 <= len(tail):
                        granule = struct.unpack_from("<q", tail, pos + 6)[0]
                        if granule > 0:
                            dur = granule / float(sample_rate)
                            break
                    pos = tail.rfind(b"OggS", 0, pos)

            if bitrate_kbps is None and dur and dur > 0 and file_size > 0:
                bitrate_kbps = int(round((file_size * 8.0) / (dur * 1000.0)))
            return MediaMetadata(
                kind="audio",
                duration_sec=dur,
                artist=artist,
                album=album,
                title=title,
                bitrate_kbps=bitrate_kbps,
            )
    except OSError:
        return None
    except Exception:
        return None


def _decode_id3_text(payload: bytes) -> str:
    if not payload:
        return ""
    enc = payload[0]
    raw = payload[1:]
    try:
        if enc == 0:
            return raw.split(b"\x00", 1)[0].decode("latin-1", errors="replace").strip()
        if enc == 1:
            return raw.decode("utf-16", errors="replace").split("\x00", 1)[0].strip()
        if enc == 2:
            return raw.decode("utf-16-be", errors="replace").split("\x00", 1)[0].strip()
        if enc == 3:
            return raw.split(b"\x00", 1)[0].decode("utf-8", errors="replace").strip()
    except Exception:
        pass
    return raw.decode("utf-8", errors="replace").strip("\x00 ").strip()


_MPEG1_L3_BITRATES = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0)
_MPEG2_L3_BITRATES = (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 0)


def parse_id3v2_mp3_metadata(path: str | Path) -> MediaMetadata | None:
    """Pure-stdlib ID3v2 (v2.2/v2.3/v2.4) + MPEG Layer III frame header parser."""
    try:
        p = Path(path)
        file_size = p.stat().st_size
        with open(p, "rb") as fp:
            head = fp.read(10)
            if len(head) < 4:
                return None

            artist = ""
            album = ""
            title = ""
            dur: float | None = None
            audio_offset = 0

            if len(head) == 10 and head[:3] == b"ID3":
                ver_major = head[3]
                flags = head[5]
                tag_size = (
                    ((head[6] & 0x7F) << 21)
                    | ((head[7] & 0x7F) << 14)
                    | ((head[8] & 0x7F) << 7)
                    | (head[9] & 0x7F)
                )
                audio_offset = 10 + tag_size
                read_cap = min(tag_size, 262144)
                tag_blob = fp.read(read_cap)
                pos = 0
                if (flags & 0x40) and ver_major in (3, 4) and len(tag_blob) >= 4:
                    if ver_major == 4:
                        ext_sz = (
                            ((tag_blob[0] & 0x7F) << 21)
                            | ((tag_blob[1] & 0x7F) << 14)
                            | ((tag_blob[2] & 0x7F) << 7)
                            | (tag_blob[3] & 0x7F)
                        )
                    else:
                        ext_sz = struct.unpack_from(">I", tag_blob, 0)[0] + 4
                    pos = min(len(tag_blob), max(0, ext_sz))

                if ver_major == 2:
                    while pos + 6 <= len(tag_blob):
                        fid = tag_blob[pos : pos + 3]
                        if fid[0] == 0:
                            break
                        fsz = (tag_blob[pos + 3] << 16) | (tag_blob[pos + 4] << 8) | tag_blob[pos + 5]
                        pos += 6
                        if fsz <= 0 or pos + fsz > len(tag_blob):
                            break
                        payload = tag_blob[pos : pos + fsz]
                        pos += fsz
                        if fid == b"TP1" and not artist:
                            artist = _decode_id3_text(payload)
                        elif fid == b"TAL" and not album:
                            album = _decode_id3_text(payload)
                        elif fid == b"TT2" and not title:
                            title = _decode_id3_text(payload)
                        elif fid == b"TLE" and dur is None:
                            ms_txt = _decode_id3_text(payload)
                            if ms_txt.isdigit():
                                dur = int(ms_txt) / 1000.0
                elif ver_major in (3, 4):
                    while pos + 10 <= len(tag_blob):
                        fid = tag_blob[pos : pos + 4]
                        if fid[0] == 0:
                            break
                        if ver_major == 4:
                            fsz = (
                                ((tag_blob[pos + 4] & 0x7F) << 21)
                                | ((tag_blob[pos + 5] & 0x7F) << 14)
                                | ((tag_blob[pos + 6] & 0x7F) << 7)
                                | (tag_blob[pos + 7] & 0x7F)
                            )
                        else:
                            fsz = struct.unpack_from(">I", tag_blob, pos + 4)[0]
                        pos += 10
                        if fsz <= 0 or pos + fsz > len(tag_blob):
                            break
                        payload = tag_blob[pos : pos + fsz]
                        pos += fsz
                        if fid in (b"TPE1", b"TPE2") and not artist:
                            artist = _decode_id3_text(payload)
                        elif fid == b"TALB" and not album:
                            album = _decode_id3_text(payload)
                        elif fid == b"TIT2" and not title:
                            title = _decode_id3_text(payload)
                        elif fid == b"TLEN" and dur is None:
                            ms_txt = _decode_id3_text(payload)
                            if ms_txt.isdigit():
                                dur = int(ms_txt) / 1000.0

            # Scan for first valid MPEG audio frame header for bitrate
            bitrate_kbps: int | None = None
            if audio_offset < file_size:
                fp.seek(audio_offset)
                scan = fp.read(min(8192, file_size - audio_offset))
                for i in range(max(0, len(scan) - 3)):
                    if scan[i] == 0xFF and (scan[i + 1] & 0xE0) == 0xE0:
                        ver_bits = (scan[i + 1] >> 3) & 0x03
                        layer_bits = (scan[i + 1] >> 1) & 0x03
                        br_idx = (scan[i + 2] >> 4) & 0x0F
                        sr_idx = (scan[i + 2] >> 2) & 0x03
                        if ver_bits != 1 and layer_bits == 1 and 1 <= br_idx <= 14 and sr_idx != 3:
                            table = _MPEG1_L3_BITRATES if ver_bits == 3 else _MPEG2_L3_BITRATES
                            bitrate_kbps = table[br_idx]
                            break

            # Fallback ID3v1 tail (128 bytes) if tags missing
            if (not artist or not album or not title) and file_size >= 128:
                fp.seek(file_size - 128)
                v1 = fp.read(128)
                if len(v1) == 128 and v1[:3] == b"TAG":
                    if not title:
                        title = v1[3:33].rstrip(b"\x00 ").decode("latin-1", errors="replace").strip()
                    if not artist:
                        artist = v1[33:63].rstrip(b"\x00 ").decode("latin-1", errors="replace").strip()
                    if not album:
                        album = v1[63:93].rstrip(b"\x00 ").decode("latin-1", errors="replace").strip()

            if dur is None and bitrate_kbps and bitrate_kbps > 0 and file_size > audio_offset:
                audio_bytes = file_size - audio_offset
                dur = (audio_bytes * 8.0) / (bitrate_kbps * 1000.0)

            if not (artist or album or title or dur is not None or bitrate_kbps is not None):
                return None
            return MediaMetadata(
                kind="audio",
                duration_sec=dur,
                artist=artist,
                album=album,
                title=title,
                bitrate_kbps=bitrate_kbps,
            )
    except OSError:
        return None
    except Exception:
        return None


def extract_file_metadata(path: str | Path | None, content_type: str = "") -> MediaMetadata:
    """Cached pure-stdlib metadata extractor for Details Pane (images + MP3/FLAC/OGG/WAV)."""
    if not path:
        return MediaMetadata()
    p = Path(path)
    try:
        st = p.stat()
        if not stat.S_ISREG(st.st_mode):
            return MediaMetadata()
        cache_key = (str(p), float(st.st_mtime), int(st.st_size))
    except OSError:
        return MediaMetadata()

    cached = _METADATA_CACHE.get(cache_key)
    if cached is not None:
        return cached

    ext = p.suffix.lower()
    ctype = (content_type or "").lower()
    result = MediaMetadata()

    if ext in fs.IMAGE_EXTS or ctype.startswith("image/"):
        dims = parse_image_dimensions(p)
        if dims is not None:
            result = MediaMetadata(kind="image", width=dims[0], height=dims[1])
    elif ext in fs.AUDIO_EXTS or ctype.startswith("audio/"):
        parsed: MediaMetadata | None = None
        if ext == ".wav" or "wav" in ctype:
            parsed = parse_wav_metadata(p)
        elif ext == ".flac" or "flac" in ctype:
            parsed = parse_flac_metadata(p)
        elif ext in (".ogg", ".oga") or "ogg" in ctype:
            parsed = parse_ogg_vorbis_metadata(p)
        elif ext == ".mp3" or "mpeg" in ctype:
            parsed = parse_id3v2_mp3_metadata(p)
        else:
            # Sniff header bytes for generic audio extensions
            for parser in (
                parse_flac_metadata,
                parse_ogg_vorbis_metadata,
                parse_wav_metadata,
                parse_id3v2_mp3_metadata,
            ):
                parsed = parser(p)
                if parsed is not None:
                    break
        if parsed is not None:
            result = parsed

    if len(_METADATA_CACHE) >= _METADATA_CACHE_MAX:
        _METADATA_CACHE.clear()
    _METADATA_CACHE[cache_key] = result
    return result


def build_details_and_status_panes(win: Any) -> None:
    """Build Win7 bottom ice-blue Details Pane (with top drag resize grip) and Status Bar."""
    win.details_pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    win.details_pane.add_css_class("aero7-details-pane")
    win.details_pane.set_vexpand(False)
    win.details_pane.set_vexpand_set(True)
    win.details_pane.set_valign(Gtk.Align.END)
    win.details_pane.set_size_request(-1, win._details_height)
    win.client_frame.append(win.details_pane)

    win.details_grip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    win.details_grip.add_css_class("aero7-details-grip")
    win.details_grip.set_size_request(-1, 4)
    win.details_grip.set_hexpand(True)
    win.details_grip.set_cursor_from_name("ns-resize")
    grip_drag = Gtk.GestureDrag()
    grip_drag.set_button(1)
    grip_drag.connect("drag-begin", lambda g, x, y: on_details_grip_begin(win, g, x, y))
    grip_drag.connect("drag-update", lambda g, ox, oy: on_details_grip_update(win, g, ox, oy))
    win.details_grip.add_controller(grip_drag)
    grip_dbl = Gtk.GestureClick()
    grip_dbl.set_button(1)
    grip_dbl.connect("pressed", lambda g, n, x, y: on_details_grip_click(win, g, n, x, y))
    win.details_grip.add_controller(grip_dbl)
    win.details_pane.append(win.details_grip)

    win.details_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
    win.details_inner.add_css_class("aero7-details-inner")
    win.details_inner.set_hexpand(True)
    win.details_inner.set_vexpand(True)
    win.details_inner.set_valign(Gtk.Align.CENTER)
    win.details_pane.append(win.details_inner)

    win.details_icon_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    win.details_icon_box.set_valign(Gtk.Align.CENTER)
    win.details_inner.append(win.details_icon_box)

    win.details_meta_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=24)
    win.details_meta_box.set_hexpand(True)
    win.details_meta_box.set_valign(Gtk.Align.CENTER)
    win.details_inner.append(win.details_meta_box)

    win.status_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
    win.status_bar.add_css_class("aero7-status-bar")
    win.status_bar.set_valign(Gtk.Align.END)
    win.status_bar.set_visible(win.show_status_bar)
    win.client_frame.append(win.status_bar)

    win.status_left_lbl = Gtk.Label(label="", xalign=0.0)
    win.status_left_lbl.add_css_class("aero7-status-text")
    win.status_left_lbl.set_ellipsize(Pango.EllipsizeMode.END)
    win.status_bar.append(win.status_left_lbl)

    win.status_sep_mid = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
    win.status_sep_mid.add_css_class("aero7-status-sep")
    win.status_bar.append(win.status_sep_mid)

    win.status_mid_lbl = Gtk.Label(label="", xalign=0.0)
    win.status_mid_lbl.add_css_class("aero7-status-text")
    win.status_mid_lbl.set_hexpand(True)
    win.status_mid_lbl.set_ellipsize(Pango.EllipsizeMode.END)
    win.status_bar.append(win.status_mid_lbl)

    win.status_right_lbl = Gtk.Label(label="", xalign=1.0)
    win.status_right_lbl.add_css_class("aero7-status-text")
    win.status_right_lbl.add_css_class("aero7-status-right")
    win.status_right_lbl.set_ellipsize(Pango.EllipsizeMode.END)
    win.status_bar.append(win.status_right_lbl)


def on_details_grip_begin(win: Any, _gesture: Any, _x: float, _y: float) -> None:
    cur_h = win.details_pane.get_height()
    win._details_drag_start_h = max(66, cur_h if cur_h > 0 else win._details_height)


def on_details_grip_update(win: Any, _gesture: Any, _offset_x: float, offset_y: float) -> None:
    new_h = max(66, min(260, int(round(win._details_drag_start_h - offset_y))))
    if new_h != win._details_height:
        win._details_height = new_h
        win.details_pane.set_size_request(-1, new_h)


def on_details_grip_click(win: Any, _gesture: Any, n_press: int, _x: float, _y: float) -> None:
    if n_press == 2:
        win._details_height = 66
        win.details_pane.set_size_request(-1, 66)


def count_dir_items_async(
    win: Any,
    path_str: str,
    seq_attr: str,
    on_result: Callable[[int | None], None],
) -> None:
    if win._destroyed:
        return
    seq = getattr(win, seq_attr, 0) + 1
    setattr(win, seq_attr, seq)

    def _deliver(cnt: int | None) -> bool:
        if win._destroyed or getattr(win, seq_attr, 0) != seq:
            return False
        on_result(cnt)
        return False

    def _worker() -> None:
        if win._destroyed or getattr(win, seq_attr, 0) != seq:
            return
        try:
            cnt: int | None = sum(1 for _ in Path(path_str).iterdir())
        except OSError:
            cnt = None
        GLib.idle_add(_deliver, cnt)

    try:
        win._dir_count_executor.submit(_worker)
    except RuntimeError:
        pass


def update_status_bar(win: Any) -> None:
    t = win.i18n.t

    # Right segment: free space on current local volume (when applicable)
    right_text = ""
    cur_p = win._current_local_path()
    if cur_p:
        try:
            du = shutil.disk_usage(cur_p)
            right_text = f"{t('details.space_lbl')} {fs.format_size(du.free)}"
        except OSError:
            pass

    if win.current_uri == fs.COMPUTER_URI:
        hard, rem = fs.list_computer_drives(t("place.root"))
        total_d = len(hard) + len(rem)
        left_text = t("details.one_item") if total_d == 1 else t("details.items", n=total_d)
        mid_text = ""
        if win.selected_drive is not None:
            drv = win.selected_drive
            mid_text = f"{drv.name}  ·  {t('computer.free_of', free=fs.format_size(drv.free_bytes), total=fs.format_size(drv.total_bytes))}"
            right_text = f"{t('details.space_lbl')} {fs.format_size(drv.free_bytes)}"
        win.status_left_lbl.set_text(left_text)
        win.status_sep_mid.set_visible(bool(mid_text))
        win.status_mid_lbl.set_text(mid_text)
        win.status_right_lbl.set_text(right_text)
        return

    shown = len(win.filtered_entries)
    total = len(win.entries)
    if win.search_query and shown != total:
        left_text = t("status.filtered", shown=shown, total=total)
    else:
        left_text = t("details.one_item") if shown == 1 else t("details.items", n=shown)

    mid_text = ""
    if win.selected_entries:
        sel = fs.summarize_selection(win.selected_entries)
        cnt_txt = t("details.selected_one") if sel.total_count == 1 else t("details.selected", n=sel.total_count)
        if sel.files_only:
            mid_text = t("status.sel_with_size", count_text=cnt_txt, size=fs.format_size(sel.total_file_bytes))
        elif sel.has_files and sel.has_folders:
            sz_txt = t("details.size_plus_folders", size=fs.format_size(sel.total_file_bytes), folders=sel.folder_count)
            mid_text = t("status.sel_with_size", count_text=cnt_txt, size=sz_txt)
        elif sel.total_count > 1 and sel.folders_only:
            mid_text = t("status.sel_with_size", count_text=cnt_txt, size=t("details.sel_folders", n=sel.folder_count))
        else:
            mid_text = cnt_txt
    else:
        folder_sum = fs.summarize_selection(win.filtered_entries)
        if folder_sum.has_files:
            mid_text = t("status.folder_files_size", size=fs.format_size(folder_sum.total_file_bytes))

    win.status_left_lbl.set_text(left_text)
    win.status_sep_mid.set_visible(bool(mid_text))
    win.status_mid_lbl.set_text(mid_text)
    win.status_right_lbl.set_text(right_text)


def update_details_pane(win: Any) -> None:
    if win._destroyed:
        return
    win._details_count_seq += 1
    win.status_bar.set_visible(win.show_status_bar)
    if win.show_status_bar:
        update_status_bar(win)
    details_gen = win.thumbnailer.begin_generation("details")
    win.details_pane.set_visible(win.show_details_pane)
    if not win.show_details_pane:
        return
    while child := win.details_icon_box.get_first_child():
        win.details_icon_box.remove(child)
    while child := win.details_meta_box.get_first_child():
        win.details_meta_box.remove(child)

    t = win.i18n.t

    def add_primary_col(primary: str, subtitle: str | None = None, *, max_chars: int = 30) -> None:
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        col.add_css_class("aero7-details-primary-col")
        col.set_valign(Gtk.Align.CENTER)
        p_lbl = Gtk.Label(label=primary, xalign=0.0)
        p_lbl.add_css_class("aero7-details-primary")
        p_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        p_lbl.set_max_width_chars(max_chars)
        col.append(p_lbl)
        if subtitle:
            s_lbl = Gtk.Label(label=subtitle, xalign=0.0)
            s_lbl.add_css_class("aero7-details-sub")
            s_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            s_lbl.set_max_width_chars(max_chars)
            col.append(s_lbl)
        win.details_meta_box.append(col)

    def add_kv_col(
        pairs: list[tuple[str, str]],
        *,
        max_chars: int = 30,
        ellip: Pango.EllipsizeMode = Pango.EllipsizeMode.END,
    ) -> list[Gtk.Label]:
        val_labels: list[Gtk.Label] = []
        if not pairs:
            return val_labels
        grid = Gtk.Grid()
        grid.set_column_spacing(6)
        grid.set_row_spacing(2)
        grid.set_valign(Gtk.Align.CENTER)
        for row_idx, (k, v) in enumerate(pairs):
            kl = Gtk.Label(label=k, xalign=1.0)
            kl.add_css_class("aero7-details-key")
            kl.set_halign(Gtk.Align.END)
            kl.set_valign(Gtk.Align.CENTER)
            vl = Gtk.Label(label=v, xalign=0.0)
            vl.add_css_class("aero7-details-val")
            vl.set_halign(Gtk.Align.START)
            vl.set_valign(Gtk.Align.CENTER)
            vl.set_ellipsize(ellip)
            if max_chars > 0:
                vl.set_max_width_chars(max_chars)
            grid.attach(kl, 0, row_idx, 1, 1)
            grid.attach(vl, 1, row_idx, 1, 1)
            val_labels.append(vl)
        win.details_meta_box.append(grid)
        return val_labels

    # Case 1: Drive selected in Computer View
    if win.current_uri == fs.COMPUTER_URI:
        drv = win.selected_drive
        if drv is not None:
            win.details_icon_box.append(make_color_icon(drv.icon_name, 44, "aero7-details-icon"))
            add_primary_col(drv.name, t("type.removable" if drv.is_removable else "type.drive"))

            # Win7 Details Pane graphical capacity bar (blue fill, crimson red >= 90%) + free of total
            cap_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            cap_col.add_css_class("aero7-details-drive-col")
            cap_col.set_valign(Gtk.Align.CENTER)
            pbar = Gtk.ProgressBar()
            pbar.add_css_class("aero7-drive-bar")
            pbar.add_css_class("aero7-details-drive-bar")
            used_frac = drv.used_fraction
            if used_frac >= DRIVE_CRITICAL_THRESHOLD:
                pbar.add_css_class("critical")
            pbar.set_fraction(used_frac)
            cap_col.append(pbar)
            cap_lbl = Gtk.Label(
                label=t(
                    "computer.free_of",
                    free=fs.format_size(drv.free_bytes),
                    total=fs.format_size(drv.total_bytes),
                ),
                xalign=0.0,
            )
            cap_lbl.add_css_class("aero7-details-val")
            cap_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            cap_col.append(cap_lbl)
            win.details_meta_box.append(cap_col)

            if drv.mount_path:
                add_kv_col(
                    [(t("details.loc_lbl"), drv.mount_path)],
                    max_chars=28,
                    ellip=Pango.EllipsizeMode.MIDDLE,
                )
        else:
            win.details_icon_box.append(make_color_icon("computer", 44, "aero7-details-icon"))
            info = win._computer_summary
            hostname = info.get("hostname") or t("nav.computer")
            add_primary_col(hostname, None, max_chars=28)
            col1: list[tuple[str, str]] = []
            if info.get("workgroup"):
                col1.append((t("details.workgroup_lbl"), info["workgroup"]))
            if info.get("processor"):
                col1.append((t("details.processor_lbl"), info["processor"]))
            add_kv_col(col1, max_chars=30)
            if info.get("memory"):
                add_kv_col([(t("details.memory_lbl"), info["memory"])], max_chars=20)
        return

    # Case 2: Single file/folder selected (66px details pane @ Win7 125% with 44px preview icon + adaptive metadata)
    if len(win.selected_entries) == 1:
        e = win.selected_entries[0]
        win.details_icon_box.append(win._make_entry_visual(e, 44, scope="details", generation=details_gen))
        add_primary_col(win._entry_label(e), t(e.type_key))

        media_meta = extract_file_metadata(e.path, e.content_type) if (not e.is_dir and e.path) else MediaMetadata()

        if media_meta.kind == "image" and media_meta.width and media_meta.height:
            add_kv_col(
                [
                    (t("details.dimensions_lbl"), f"{media_meta.width} × {media_meta.height}"),
                    (t("details.size_lbl"), fs.format_size(e.size)),
                ],
                max_chars=24,
            )
            loc_str = str(Path(e.trash_orig_path).parent) if e.trash_orig_path else (str(Path(e.path).parent) if e.path else "")
            col2: list[tuple[str, str]] = [(t("details.mod_lbl"), fs.format_mtime(e.mtime) or "—")]
            if loc_str:
                col2.append((t("details.loc_lbl"), loc_str))
            add_kv_col(col2, max_chars=28, ellip=Pango.EllipsizeMode.MIDDLE)
            return

        if media_meta.kind == "audio" and (
            media_meta.artist
            or media_meta.album
            or media_meta.duration_sec is not None
            or media_meta.bitrate_kbps is not None
        ):
            audio_col1: list[tuple[str, str]] = []
            if media_meta.artist:
                audio_col1.append((t("details.artist_lbl"), media_meta.artist))
            if media_meta.album:
                audio_col1.append((t("details.album_lbl"), media_meta.album))
            if len(audio_col1) < 2:
                audio_col1.append((t("details.size_lbl"), fs.format_size(e.size)))
            add_kv_col(audio_col1[:2], max_chars=26)

            audio_col2: list[tuple[str, str]] = []
            if media_meta.duration_sec is not None:
                audio_col2.append((t("details.duration_lbl"), format_duration(media_meta.duration_sec)))
            if media_meta.bitrate_kbps is not None:
                audio_col2.append((t("details.bitrate_lbl"), f"{media_meta.bitrate_kbps} kbps"))
            if not audio_col2:
                audio_col2.append((t("details.mod_lbl"), fs.format_mtime(e.mtime) or "—"))
            add_kv_col(audio_col2[:2], max_chars=24)
            return

        meta_col1: list[tuple[str, str]] = [(t("details.mod_lbl"), fs.format_mtime(e.mtime) or "—")]
        dir_count_idx: int | None = None
        if not e.is_dir:
            meta_col1.append((t("details.size_lbl"), fs.format_size(e.size)))
        elif e.path:
            dir_count_idx = len(meta_col1)
            meta_col1.append((t("props.contains_lbl"), "…"))
        col1_labels = add_kv_col(meta_col1, max_chars=24)
        if dir_count_idx is not None and e.path and dir_count_idx < len(col1_labels):
            cnt_lbl = col1_labels[dir_count_idx]

            def _on_dir_cnt(sub_n: int | None, _lbl: Gtk.Label = cnt_lbl) -> None:
                if _lbl.get_root() is None:
                    return
                if sub_n is None:
                    _lbl.set_text("—")
                else:
                    _lbl.set_text(t("details.one_item") if sub_n == 1 else t("details.items", n=sub_n))

            count_dir_items_async(win, e.path, "_details_count_seq", _on_dir_cnt)

        meta_col2: list[tuple[str, str]] = []
        if e.trash_orig_path:
            loc_str = str(Path(e.trash_orig_path).parent)
        elif e.path:
            loc_str = str(Path(e.path).parent)
        else:
            loc_str = win._display_name_for_uri(win.current_uri)
        if loc_str:
            meta_col2.append((t("details.loc_lbl"), loc_str))
        if e.path:
            try:
                perm_str = stat.filemode(os.lstat(e.path).st_mode)[1:]
                meta_col2.append((t("details.perms_lbl"), perm_str))
            except OSError:
                pass
        add_kv_col(meta_col2, max_chars=28, ellip=Pango.EllipsizeMode.MIDDLE)
        return

    # Case 3: Multi-selection with total file size & file/folder breakdown
    if len(win.selected_entries) > 1:
        sel = fs.summarize_selection(win.selected_entries)
        win.details_icon_box.append(make_color_icon(win.selected_entries[0].icon_name, 44, "aero7-details-icon"))
        if sel.has_files and sel.has_folders:
            breakdown = t("details.sel_mix", files=sel.file_count, folders=sel.folder_count)
        elif sel.files_only:
            breakdown = t("details.sel_files", n=sel.file_count)
        else:
            breakdown = t("details.sel_folders", n=sel.folder_count)
        add_primary_col(t("details.selected", n=sel.total_count), breakdown)

        if sel.files_only:
            add_kv_col([(t("details.total_size_lbl"), fs.format_size(sel.total_file_bytes))], max_chars=26)
        elif sel.has_files and sel.has_folders:
            add_kv_col(
                [(
                    t("details.total_size_lbl"),
                    t("details.size_plus_folders", size=fs.format_size(sel.total_file_bytes), folders=sel.folder_count),
                )],
                max_chars=28,
            )
        else:
            add_kv_col([(t("details.type_lbl"), t("type.folder"))], max_chars=24)

        cur_p = win._current_local_path()
        if cur_p:
            add_kv_col([(t("details.loc_lbl"), cur_p)], max_chars=28, ellip=Pango.EllipsizeMode.MIDDLE)
        return

    # Case 4: Folder summary (nothing selected)
    win.details_icon_box.append(make_color_icon(win._icon_for_uri(win.current_uri), 44, "aero7-details-icon"))
    n = len(win.filtered_entries)
    total = len(win.entries)
    if win.search_query and n != total:
        cnt_text = t("status.filtered", shown=n, total=total)
    else:
        cnt_text = t("details.one_item") if n == 1 else t("details.items", n=n)
    add_primary_col(cnt_text, win._display_name_for_uri(win.current_uri))

    meta_col1 = []
    cur_p = win._current_local_path()
    if cur_p:
        try:
            du = shutil.disk_usage(cur_p)
            meta_col1.append((t("details.space_lbl"), fs.format_size(du.free)))
        except OSError:
            pass
    folder_sum = fs.summarize_selection(win.filtered_entries)
    if folder_sum.has_files:
        meta_col1.append((t("details.total_size_lbl"), fs.format_size(folder_sum.total_file_bytes)))
    add_kv_col(meta_col1, max_chars=24)

    meta_col2 = []
    if folder_sum.has_files and folder_sum.has_folders:
        meta_col2.append((
            t("props.contains_lbl"),
            t("details.sel_mix", files=folder_sum.file_count, folders=folder_sum.folder_count),
        ))
    if cur_p:
        meta_col2.append((t("details.loc_lbl"), cur_p))
    add_kv_col(meta_col2, max_chars=28, ellip=Pango.EllipsizeMode.MIDDLE)


def on_preview_toggled(win: Any, btn: Gtk.ToggleButton) -> None:
    win.show_preview_pane = btn.get_active()
    win._sync_preview_icon()
    win.preview_box.set_visible(win.show_preview_pane)
    if win.show_preview_pane:
        w = win.get_width() or 780
        win.content_paned.set_position(max(280, w - 380))
    update_preview_pane(win)


def read_capped_text_preview(path_str: str) -> str | None:
    """Read at most 16 KiB from a text/script file and decode cleanly for live preview."""
    try:
        with open(path_str, "rb") as pf:
            raw = pf.read(PREVIEW_TEXT_BYTE_CAP)
        return raw.decode("utf-8", errors="replace")[:PREVIEW_TEXT_CHAR_CAP]
    except OSError:
        return None


def update_preview_pane(win: Any) -> None:
    if win._destroyed:
        return
    win._preview_count_seq += 1
    prev_gen = win.thumbnailer.begin_generation("preview")
    if not win.show_preview_pane:
        return
    while child := win.preview_box.get_first_child():
        win.preview_box.remove(child)

    t = win.i18n.t
    if len(win.selected_entries) != 1:
        lbl = Gtk.Label(label=t("preview.empty"))
        lbl.add_css_class("aero7-empty-label")
        lbl.set_wrap(True)
        win.preview_box.append(lbl)
        return

    e = win.selected_entries[0]
    title = Gtk.Label(label=win._entry_label(e), xalign=0.0)
    title.add_css_class("aero7-preview-title")
    title.set_ellipsize(Pango.EllipsizeMode.END)
    win.preview_box.append(title)

    if e.is_dir:
        win.preview_box.append(make_color_icon(e.icon_name, 80, "aero7-file-icon"))
        info = Gtk.Label(
            label=t("preview.loading") if e.path else t("preview.folder", name=e.display_name, n=0),
            xalign=0.0,
        )
        info.add_css_class("aero7-file-sublabel")
        win.preview_box.append(info)
        if e.path:
            folder_name = e.display_name

            def _on_prev_cnt(sub_n: int | None, _lbl: Gtk.Label = info, _name: str = folder_name) -> None:
                if _lbl.get_root() is None:
                    return
                _lbl.set_text(t("preview.folder", name=_name, n=(sub_n or 0)))

            count_dir_items_async(win, e.path, "_preview_count_seq", _on_prev_cnt)
        return

    media_kind = classify_media_kind(e.path, e.content_type) if e.path else None
    if e.path and media_kind in ("image", "video"):
        is_vid = media_kind == "video"
        cached_tex = win.thumbnailer.lookup_memory(e.path, e.mtime, 240)
        if cached_tex is not None:
            win.preview_box.append(
                win._make_thumb_frame(cached_tex, 240, is_video=is_vid, expand_v=True)
            )
            return

        stack = Gtk.Stack()
        stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        stack.set_transition_duration(140)
        stack.set_vexpand(True)
        stack.set_hexpand(True)

        ph_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        ph_box.set_valign(Gtk.Align.START)
        ph_box.append(make_color_icon(e.icon_name, 96, "aero7-file-icon"))
        ph_lbl = Gtk.Label(label=t("preview.loading"), xalign=0.0)
        ph_lbl.add_css_class("aero7-file-sublabel")
        ph_lbl.set_wrap(True)
        ph_box.append(ph_lbl)
        stack.add_named(ph_box, "placeholder")
        stack.set_visible_child_name("placeholder")
        win.preview_box.append(stack)

        fallback_msg = (
            t("preview.video_no_tool")
            if (is_vid and not win.thumbnailer.has_video_support)
            else t("preview.unsupported")
        )

        def _on_prev_ready(tex: Gdk.Texture | None) -> None:
            try:
                if stack.get_root() is None:
                    return
                if tex is not None:
                    if stack.get_child_by_name("thumb") is None:
                        frame = win._make_thumb_frame(tex, 240, is_video=is_vid, expand_v=True)
                        stack.add_named(frame, "thumb")
                    stack.set_visible_child_name("thumb")
                else:
                    ph_lbl.set_text(fallback_msg)
            except Exception:
                pass

        scheduled = win.thumbnailer.request_async(
            e.path,
            e.mtime,
            240,
            _on_prev_ready,
            file_size=e.size,
            content_type=e.content_type,
            scope="preview",
            generation=prev_gen,
        )
        if not scheduled:
            ph_lbl.set_text(fallback_msg)
        return

    if e.path and (Path(e.path).suffix.lower() in fs.TEXT_EXTS or Path(e.path).suffix.lower() in fs.SCRIPT_EXTS):
        snippet = read_capped_text_preview(e.path)
        if snippet is not None:
            scroll = Gtk.ScrolledWindow()
            scroll.set_vexpand(True)
            tv = Gtk.TextView()
            tv.add_css_class("aero7-preview-text")
            tv.set_editable(False)
            tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
            tv.get_buffer().set_text(snippet)
            scroll.set_child(tv)
            win.preview_box.append(scroll)
            return

    win.preview_box.append(make_color_icon(e.icon_name, 96, "aero7-file-icon"))
    uns = Gtk.Label(label=t("preview.unsupported"), xalign=0.0)
    uns.add_css_class("aero7-file-sublabel")
    uns.set_wrap(True)
    win.preview_box.append(uns)
