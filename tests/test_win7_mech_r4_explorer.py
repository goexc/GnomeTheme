#!/usr/bin/env python3
"""
Unit tests for Round 4 Track R4-3 (Windows 7 Explorer Mechanism Parity):
  1. Win7 `Group by` classifiers (`name`, `date`, `type`, `size`), collapse filtering,
     prefs persistence, collapsible blue-line headers, menus & defensive Aero7ScrolledWindow.
  2. Properties `Security` tab (POSIX mode bits + `getfacl`/`setfacl` ACL parser,
     Allow/Deny toggles, `compute_updated_posix_mode`, error safety) & Multi-File
     Batch Properties (`N Files, M Folders`, total size, batch Read-only/Hidden/Security).
  3. Persistent incremental SQLite WAL `SearchIndex` (`upsert`, `remove`, `handle_fs_event`,
     throttled warmup, Win7 query syntax `kind:` / `ext:` / `size:` / `datemodified:`,
     and Explorer hybrid merge).
  4. 5-language `src/explorer/i18n.py` & `properties_dialog._FALLBACK_STRINGS` parity
     plus pure Unix LF integrity.
"""

from __future__ import annotations

import ast
import datetime
import importlib.util
import os
import re
import sqlite3
import stat
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
EXPLORER_DIR = REPO_ROOT / "src" / "explorer"
COMMON_DIR = REPO_ROOT / "src" / "apps" / "common"
LANGS = ("en", "zh-CN", "zh-TW", "ja", "ko")
PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_]+)\}")


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _parse_i18n_strings(py_path: Path) -> dict[str, dict[str, str]]:
    tree = ast.parse(py_path.read_text(encoding="utf-8"))
    for node in tree.body:
        val = node.value if isinstance(node, (ast.Assign, ast.AnnAssign)) else None
        if isinstance(val, ast.Dict):
            keys = [k.value for k in val.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)]
            if "en" in keys and "zh-CN" in keys:
                return ast.literal_eval(val)
    raise AssertionError(f"Could not locate 5-language dict in {py_path}")


class _StubI18n:
    def __init__(self, lang: str = "en", table: dict[str, str] | None = None) -> None:
        self.lang = lang
        self._table = dict(table or {})

    def t(self, key: str, **kwargs: object) -> str:
        raw = self._table.get(key, key)
        if kwargs:
            try:
                return raw.format(**kwargs)
            except Exception:
                return raw
        return raw


def _make_entry(
    name: str,
    *,
    is_dir: bool = False,
    size: int = 0,
    mtime: float = 0.0,
    type_key: str = "type.file",
    path: str = "",
) -> types.SimpleNamespace:
    return types.SimpleNamespace(
        name=name,
        display_name=name,
        is_dir=is_dir,
        size=size,
        mtime=mtime,
        type_key="type.folder" if is_dir else type_key,
        path=path or f"/tmp/{name}",
        uri=f"file:///tmp/{name}",
        source_location="",
    )


# ---------------------------------------------------------------------------
# 1. Win7 Group By Classifiers, Collapse Persistence & Wiring
# ---------------------------------------------------------------------------

class TestWin7ExplorerGrouping(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.grp = _load_module("r4_explorer_grouping", EXPLORER_DIR / "explorer_grouping.py")
        cls.i18n_en = _parse_i18n_strings(EXPLORER_DIR / "i18n.py")["en"]
        cls.tr = _StubI18n("en", cls.i18n_en).t

    def test_name_grouping_exact_win7_buckets_and_unicode(self) -> None:
        entries = [
            _make_entry("2026_budget.xlsx"),
            _make_entry("Alpha.txt"),
            _make_entry("hotel", is_dir=True),
            _make_entry("Invoice.pdf"),
            _make_entry("photo.png"),
            _make_entry("Quarter.docx"),
            _make_entry("zeta.zip"),
            _make_entry("中文报告.pdf"),
            _make_entry("_scratch.tmp"),
            _make_entry("Éclair.txt"),
        ]
        buckets = self.grp.group_entries(entries, "name", translate=self.tr)
        labels = [b.label for b in buckets]
        self.assertEqual(labels, ["0-9", "A-H", "I-P", "Q-Z", "Other"])

        by_label = {b.label: [e.name for e in b.entries] for b in buckets}
        self.assertEqual(by_label["0-9"], ["2026_budget.xlsx"])
        self.assertEqual(set(by_label["A-H"]), {"Alpha.txt", "hotel", "Éclair.txt"})
        self.assertEqual(set(by_label["I-P"]), {"Invoice.pdf", "photo.png"})
        self.assertEqual(set(by_label["Q-Z"]), {"Quarter.docx", "zeta.zip"})
        self.assertEqual(set(by_label["Other"]), {"中文报告.pdf", "_scratch.tmp"})

    def test_date_grouping_calendar_day_accurate_and_mtime_alias(self) -> None:
        # Wednesday 2026-06-10 15:30:00 (Mon=08, Tue=09, Wed=10)
        now = datetime.datetime(2026, 6, 10, 15, 30, 0)
        ts_today = datetime.datetime(2026, 6, 10, 8, 0, 0).timestamp()
        ts_yesterday = datetime.datetime(2026, 6, 9, 23, 59, 0).timestamp()
        ts_earlier_week = datetime.datetime(2026, 6, 8, 12, 0, 0).timestamp()
        ts_earlier_month = datetime.datetime(2026, 6, 2, 10, 0, 0).timestamp()
        ts_earlier_year = datetime.datetime(2026, 2, 14, 9, 0, 0).timestamp()
        ts_long_ago = datetime.datetime(2025, 12, 31, 23, 59, 0).timestamp()

        entries = [
            _make_entry("f_old.txt", mtime=ts_long_ago),
            _make_entry("f_year.txt", mtime=ts_earlier_year),
            _make_entry("f_month.txt", mtime=ts_earlier_month),
            _make_entry("f_week.txt", mtime=ts_earlier_week),
            _make_entry("f_yest.txt", mtime=ts_yesterday),
            _make_entry("f_today.txt", mtime=ts_today),
        ]
        buckets = self.grp.group_entries(entries, "date", translate=self.tr, now=now)
        self.assertEqual(
            [b.label for b in buckets],
            [
                "Today",
                "Yesterday",
                "Earlier this week",
                "Earlier this month",
                "Earlier this year",
                "A long time ago",
            ],
        )
        self.assertEqual([b.entries[0].name for b in buckets], [
            "f_today.txt",
            "f_yest.txt",
            "f_week.txt",
            "f_month.txt",
            "f_year.txt",
            "f_old.txt",
        ])

        # Legacy "mtime" alias normalizes cleanly to "date"
        self.assertEqual(self.grp.normalize_group_by("mtime"), "date")
        buckets_alias = self.grp.group_entries(entries, "mtime", translate=self.tr, now=now)
        self.assertEqual([b.key for b in buckets_alias], [b.key for b in buckets])

        # Jan 1 boundary: Dec 31 must still be Yesterday, not A long time ago
        jan1 = datetime.datetime(2026, 1, 1, 10, 0, 0)
        dec31 = datetime.datetime(2025, 12, 31, 20, 0, 0).timestamp()
        k, lbl = self.grp.classify_date_bucket(dec31, now=jan1, translate=self.tr)
        self.assertEqual(k, "date:1_yesterday")
        self.assertEqual(lbl, "Yesterday")

    def test_type_grouping_folders_first_then_localized_labels(self) -> None:
        entries = [
            _make_entry("song.mp3", type_key="type.audio"),
            _make_entry("Docs", is_dir=True),
            _make_entry("photo.png", type_key="type.image"),
            _make_entry("readme.txt", type_key="type.document"),
            _make_entry("Videos", is_dir=True),
        ]
        buckets = self.grp.group_entries(entries, "type", translate=self.tr)
        self.assertEqual(buckets[0].key, "type:0_folder")
        self.assertEqual(buckets[0].count, 2)
        non_folder_labels = [b.label for b in buckets[1:]]
        self.assertEqual(non_folder_labels, sorted(non_folder_labels, key=str.lower))

    def test_size_grouping_all_eight_win7_buckets(self) -> None:
        kb = 1024
        mb = 1024 * 1024
        entries = [
            _make_entry("MyFolder", is_dir=True, size=0),
            _make_entry("zero.txt", size=0),
            _make_entry("tiny.txt", size=5 * kb),
            _make_entry("small.txt", size=50 * kb),
            _make_entry("medium.bin", size=512 * kb),
            _make_entry("large.bin", size=4 * mb),
            _make_entry("huge.iso", size=64 * mb),
            _make_entry("gigantic.mkv", size=256 * mb),
        ]
        buckets = self.grp.group_entries(entries, "size", translate=self.tr)
        self.assertEqual(
            [b.label for b in buckets],
            [
                "Unspecified",
                "Empty (0 KB)",
                "Tiny (0 - 10 KB)",
                "Small (10 - 100 KB)",
                "Medium (100 KB - 1 MB)",
                "Large (1 - 16 MB)",
                "Huge (16 - 128 MB)",
                "Gigantic (> 128 MB)",
            ],
        )

    def test_collapse_state_toggle_and_filtering(self) -> None:
        entries = [_make_entry("Alpha.txt"), _make_entry("Zeta.txt")]
        buckets = self.grp.group_entries(entries, "name", translate=self.tr)
        collapsed: set[str] = set()

        # Collapse first group
        now_exp = self.grp.toggle_group_collapse(collapsed, buckets[0].key)
        self.assertFalse(now_exp)
        self.assertIn(buckets[0].key, collapsed)

        plan = self.grp.filter_visible_entries(buckets, collapsed)
        self.assertEqual(len(plan), 2)
        self.assertFalse(plan[0][1])
        self.assertEqual(plan[0][2], [])
        self.assertTrue(plan[1][1])
        self.assertEqual(len(plan[1][2]), 1)

        # Expand again
        now_exp2 = self.grp.toggle_group_collapse(collapsed, buckets[0].key)
        self.assertTrue(now_exp2)
        plan2 = self.grp.filter_visible_entries(buckets, collapsed)
        self.assertTrue(plan2[0][1])
        self.assertEqual(len(plan2[0][2]), 1)

    def test_views_menus_css_and_optional_scrolled_window_wiring(self) -> None:
        views_src = (EXPLORER_DIR / "explorer_views.py").read_text(encoding="utf-8")
        menus_src = (EXPLORER_DIR / "explorer_menus.py").read_text(encoding="utf-8")
        exp_src = (EXPLORER_DIR / "aero7_explorer.py").read_text(encoding="utf-8")
        css_src = (EXPLORER_DIR / "explorer.css").read_text(encoding="utf-8")

        self.assertIn("explorer_grouping", views_src)
        self.assertIn("◢", views_src)
        self.assertIn("▸", views_src)
        self.assertIn("Aero7ScrolledWindow", views_src)
        self.assertIn("show_group_by_popover", menus_src)
        self.assertIn("populate_group_submenu", menus_src)
        self.assertIn("collapsed_groups", exp_src)
        self.assertIn("_merge_search_entries", exp_src)
        self.assertIn("upsert_directory_entries", exp_src)
        self.assertIn("handle_fs_event", exp_src)
        self.assertIn("#1e395b", css_src.lower())
        self.assertIn(".aero7-section-rule", css_src)
        self.assertIn("linear-gradient", css_src)


# ---------------------------------------------------------------------------
# 2. Properties Security Tab (POSIX + getfacl/setfacl) & Multi-File Batch
# ---------------------------------------------------------------------------

class TestWin7PropertiesSecurityAndBatch(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.props = _load_module("r4_properties_dialog", EXPLORER_DIR / "properties_dialog.py")
        cls.i18n = _StubI18n("en", cls.props._FALLBACK_STRINGS["en"])

    def test_getfacl_parser_handles_base_and_extended_principals(self) -> None:
        sample = """
        # file: /tmp/report.pdf
        user::rwx
        user:bob:r-x
        user:carol:r--          #effective:r--
        group::r-x
        group:devs:rw-
        mask::rwx
        other::r--
        default:user::rwx
        """
        principals = self.props.parse_getfacl_output(
            sample,
            owner_name="alice",
            group_name="wheel",
            i18n=self.i18n,
        )
        # Verify exact ordered entries: owner, group, other, named_users, named_groups
        self.assertEqual(len(principals), 6)
        self.assertEqual(principals[0].display_name, "alice (user)")
        self.assertEqual((principals[0].read, principals[0].write, principals[0].execute), (True, True, True))
        self.assertEqual(principals[1].display_name, "wheel (group)")
        self.assertEqual((principals[1].read, principals[1].write, principals[1].execute), (True, False, True))
        self.assertEqual(principals[2].display_name, "Everyone (other)")
        self.assertEqual((principals[2].read, principals[2].write, principals[2].execute), (True, False, False))
        self.assertEqual(principals[3].display_name, "bob (user)")
        self.assertEqual(principals[3].acl_spec_prefix, "u:bob")
        self.assertTrue(principals[3].is_extended)
        self.assertEqual(principals[4].display_name, "carol (user)")
        self.assertEqual((principals[4].read, principals[4].write, principals[4].execute), (True, False, False))
        self.assertEqual(principals[5].display_name, "devs (group)")
        self.assertEqual(principals[5].acl_spec_prefix, "g:devs")
        self.assertEqual((principals[5].read, principals[5].write, principals[5].execute), (True, True, False))

    def test_read_security_principals_falls_back_cleanly_without_getfacl(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aero7_r4_sec_") as td:
            f = Path(td) / "demo.txt"
            f.write_text("hello", encoding="utf-8")
            with mock.patch.object(self.props.shutil, "which", return_value=None):
                principals = self.props.read_security_principals(f, i18n=self.i18n)
            self.assertEqual(len(principals), 3)
            self.assertEqual([p.kind for p in principals], ["owner", "group", "other"])
            self.assertIn("(user)", principals[0].display_name)
            self.assertIn("(group)", principals[1].display_name)
            self.assertIn("(other)", principals[2].display_name)

    def test_security_allow_deny_toggles_and_compute_updated_posix_mode(self) -> None:
        allow_map = self.props.rwx_to_security_allow_map(True, True, True)
        self.assertTrue(all(allow_map.values()))
        allow_ro = self.props.rwx_to_security_allow_map(True, False, False)
        self.assertTrue(allow_ro["read"])
        self.assertFalse(allow_ro["write"])
        self.assertFalse(allow_ro["modify"])
        self.assertFalse(allow_ro["read_execute"])
        self.assertFalse(allow_ro["full_control"])

        # Toggling Allow & Deny
        self.assertEqual(
            self.props.apply_security_perm_toggle((True, False, False), "full_control", allow=True, active=True),
            (True, True, True),
        )
        self.assertEqual(
            self.props.apply_security_perm_toggle((True, True, True), "write", allow=False, active=True),
            (True, False, True),
        )
        self.assertEqual(
            self.props.apply_security_perm_toggle((True, True, True), "full_control", allow=False, active=True),
            (False, False, False),
        )

        # compute_updated_posix_mode preserves special setuid/sticky bits (0o1000)
        principals = [
            self.props.AclPrincipal("owner", "alice", "alice (user)", True, True, True),
            self.props.AclPrincipal("group", "wheel", "wheel (group)", True, False, True),
            self.props.AclPrincipal("other", "Everyone", "Everyone (other)", False, False, False),
        ]
        updated = self.props.compute_updated_posix_mode(0o1644, principals)
        self.assertEqual(updated, 0o1750)

    def test_apply_security_principals_calls_chmod_and_setfacl_and_handles_permission_error(self) -> None:
        principals = [
            self.props.AclPrincipal("owner", "alice", "alice (user)", True, True, False),
            self.props.AclPrincipal("group", "wheel", "wheel (group)", True, False, False),
            self.props.AclPrincipal("other", "Everyone", "Everyone (other)", False, False, False),
            self.props.AclPrincipal("named_user", "bob", "bob (user)", True, False, True, True, "u:bob"),
        ]
        chmod_calls: list[tuple[object, int]] = []
        ok_proc = types.SimpleNamespace(returncode=0, stdout="", stderr="")
        with mock.patch.object(self.props.os, "chmod", side_effect=lambda p, m: chmod_calls.append((p, m))):
            with mock.patch.object(self.props.subprocess, "run", return_value=ok_proc) as run_mock:
                new_mode, specs = self.props.apply_security_principals(
                    "/tmp/sample.txt",
                    0o644,
                    principals,
                    setfacl_bin="/usr/bin/setfacl",
                )
        self.assertEqual(new_mode, 0o640)
        self.assertEqual(chmod_calls, [("/tmp/sample.txt", 0o640)])
        self.assertEqual(specs, ["u:bob:r-x"])
        run_mock.assert_called_once()
        cmd = run_mock.call_args[0][0]
        self.assertEqual(cmd[:3], ["/usr/bin/setfacl", "-m", "u:bob:r-x"])

        # Failed setfacl raises PermissionError cleanly
        fail_proc = types.SimpleNamespace(returncode=1, stdout="", stderr="Operation not permitted")
        with mock.patch.object(self.props.os, "chmod"):
            with mock.patch.object(self.props.subprocess, "run", return_value=fail_proc):
                with self.assertRaises(PermissionError):
                    self.props.apply_security_principals(
                        "/tmp/sample.txt",
                        0o640,
                        principals,
                        setfacl_bin="/usr/bin/setfacl",
                    )

    def test_multi_file_batch_aggregation_and_attributes(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aero7_r4_batch_") as td:
            root = Path(td)
            f1 = root / "alpha.txt"
            f2 = root / "beta.txt"
            sub = root / "folder_a"
            sub.mkdir()
            f1.write_bytes(b"a" * 300)
            f2.write_bytes(b"b" * 700)
            (sub / "inside.txt").write_bytes(b"c" * 500)

            # Accepts raw str/Path list directly!
            summary = self.props.aggregate_entries_summary(
                [str(f1), str(f2), sub],
                self.i18n,
                recursive=True,
            )
            self.assertEqual(summary.file_count, 3)
            self.assertEqual(summary.folder_count, 1)
            self.assertEqual(summary.total_bytes, 1500)
            self.assertGreaterEqual(summary.total_size_on_disk, 1500)
            self.assertIn(str(root), summary.common_location)
            formatted_hdr = self.i18n.t(
                "props.multi_summary",
                files=summary.file_count,
                folders=summary.folder_count,
            )
            self.assertEqual(formatted_hdr, "3 Files, 1 Folders")

            # Batch Read-only + Hidden apply cleanly across files
            updated, errors = self.props.apply_batch_attributes(
                [f1, f2],
                readonly=True,
                hidden=True,
            )
            self.assertEqual(errors, [])
            self.assertEqual(len(updated), 2)
            self.assertTrue((root / ".alpha.txt").exists())
            self.assertTrue((root / ".beta.txt").exists())
            # Restore writable so Windows TemporaryDirectory cleanup succeeds
            updated2, errors2 = self.props.apply_batch_attributes(
                [root / ".alpha.txt", root / ".beta.txt"],
                readonly=False,
                hidden=False,
            )
            self.assertEqual(errors2, [])
            self.assertEqual(len(updated2), 2)
            self.assertTrue(f1.exists())
            self.assertTrue(f2.exists())

            # PermissionError collected safely without crashing
            with mock.patch.object(self.props.os, "chmod", side_effect=PermissionError("Access denied")):
                _upd, errs = self.props.apply_batch_attributes([f1], readonly=True)
            self.assertEqual(len(errs), 1)
            self.assertIn("Access denied", errs[0][1])

    def test_properties_dialog_security_and_batch_ast_contract(self) -> None:
        src = (EXPLORER_DIR / "properties_dialog.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        cls_node = next(
            n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == "Aero7PropertiesDialog"
        )
        init_fn = next(
            n for n in cls_node.body if isinstance(n, ast.FunctionDef) and n.name == "__init__"
        )
        self.assertEqual([a.arg for a in init_fn.args.args], ["self", "parent", "entry", "i18n", "on_changed"])
        kw_names = [a.arg for a in init_fn.args.kwonlyargs]
        self.assertIn("path", kw_names)
        self.assertIn("paths", kw_names)
        self.assertIn("_build_security_tab", src)
        self.assertIn("_on_sec_edit_clicked", src)
        self.assertIn("_on_multi_hidden_toggled", src)


# ---------------------------------------------------------------------------
# 3. Persistent Incremental SQLite WAL Search Index & Win7 Query Syntax
# ---------------------------------------------------------------------------

class TestWin7PersistentSearchIndex(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.sidx = _load_module("r4_search_index", EXPLORER_DIR / "search_index.py")

    def test_sqlite_schema_wal_and_indexes(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aero7_r4_idx_") as td:
            db_path = Path(td) / "search_index.db"
            with self.sidx.SearchIndex(db_path) as idx:
                self.assertEqual(idx.journal_mode(), "wal")
            conn = sqlite3.connect(str(db_path))
            try:
                cols = {
                    row[1]
                    for row in conn.execute("PRAGMA table_info(entries);").fetchall()
                }
                self.assertEqual(
                    cols,
                    {"path", "parent_dir", "name", "name_lower", "ext", "size", "mtime", "is_dir", "indexed_at"},
                )
                indexes = {
                    row[1]
                    for row in conn.execute("PRAGMA index_list(entries);").fetchall()
                }
                self.assertIn("idx_entries_parent_dir", indexes)
                self.assertIn("idx_entries_name_lower", indexes)
                self.assertIn("idx_entries_ext", indexes)
            finally:
                conn.close()

    def test_incremental_upsert_prune_remove_and_fs_events(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aero7_r4_fs_") as td:
            root = Path(td) / "workspace"
            sub = root / "sub"
            sub.mkdir(parents=True)
            f1 = root / "notes.txt"
            f2 = sub / "deep.pdf"
            f1.write_text("alpha", encoding="utf-8")
            f2.write_bytes(b"%PDF-1.4")

            db_path = Path(td) / "index.db"
            with self.sidx.SearchIndex(db_path) as idx:
                n = idx.upsert_directory_entries(root)
                self.assertEqual(n, 2)
                self.assertTrue(idx.has_indexed_tree(root))
                idx.upsert_directory_entries(sub)
                self.assertEqual(idx.entry_count(), 3)

                # Simulated Gio.FileMonitor create event
                f3 = root / "created_live.png"
                f3.write_bytes(b"\x89PNG\r\n\x1a\n")
                idx.handle_fs_event("created", f3)
                hits = idx.query("created_live", root_dir=root)
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0].ext, "png")

                # Simulated rename event
                f4 = root / "renamed_live.png"
                f3.rename(f4)
                idx.handle_fs_event("renamed", f3, f4)
                self.assertEqual(idx.query("created_live", root_dir=root), [])
                self.assertEqual(len(idx.query("renamed_live", root_dir=root)), 1)

                # Recursive folder delete removes subtree
                idx.handle_fs_event("deleted", sub)
                self.assertEqual(idx.query("deep", root_dir=root), [])

                # Prune stale direct child on directory reload
                f1.unlink()
                idx.upsert_directory_entries(root, prune_missing=True)
                self.assertEqual(idx.query("notes", root_dir=root), [])

    def test_win7_query_syntax_kind_ext_size_datemodified_and_latency(self) -> None:
        now = datetime.datetime(2026, 6, 10, 14, 0, 0)
        ts_today = datetime.datetime(2026, 6, 10, 9, 0, 0).timestamp()
        ts_yesterday = datetime.datetime(2026, 6, 9, 12, 0, 0).timestamp()
        ts_thisweek = datetime.datetime(2026, 6, 8, 12, 0, 0).timestamp()
        ts_thismonth = datetime.datetime(2026, 6, 2, 12, 0, 0).timestamp()
        ts_old = datetime.datetime(2025, 4, 1, 12, 0, 0).timestamp()

        with tempfile.TemporaryDirectory(prefix="aero7_r4_q_") as td:
            root = Path(td) / "files"
            root.mkdir()
            db_path = Path(td) / "q.db"
            with self.sidx.SearchIndex(db_path) as idx:
                rows = [
                    ("vacation_photo.jpg", 2 * 1024 * 1024, ts_today, False),
                    ("trailer.mp4", 40 * 1024 * 1024, ts_yesterday, False),
                    ("symphony.flac", 8 * 1024 * 1024, ts_thisweek, False),
                    ("annual_report.pdf", 50 * 1024, ts_thismonth, False),
                    ("empty_note.txt", 0, ts_today, False),
                    ("tiny_memo.txt", 4 * 1024, ts_today, False),
                    ("medium_doc.docx", 500 * 1024, ts_old, False),
                    ("Projects", 0, ts_today, True),
                    (".hidden_secret.pdf", 1024, ts_today, False),
                ]
                for nm, sz, mt, is_d in rows:
                    idx.upsert_entry(
                        root / nm,
                        parent_dir=str(root),
                        name=nm,
                        size=sz,
                        mtime=mt,
                        is_dir=is_d,
                    )

                # kind: filters
                self.assertEqual([h.name for h in idx.query("kind:picture", root_dir=root)], ["vacation_photo.jpg"])
                self.assertEqual([h.name for h in idx.query("kind:video", root_dir=root)], ["trailer.mp4"])
                self.assertEqual([h.name for h in idx.query("kind:music", root_dir=root)], ["symphony.flac"])
                self.assertEqual([h.name for h in idx.query("kind:folder", root_dir=root)], ["Projects"])
                doc_names = {h.name for h in idx.query("kind:document", root_dir=root)}
                self.assertEqual(doc_names, {"annual_report.pdf", "empty_note.txt", "tiny_memo.txt", "medium_doc.docx"})

                # ext: filters (both with and without leading dot; hidden excluded by default)
                self.assertEqual([h.name for h in idx.query("ext:.pdf", root_dir=root)], ["annual_report.pdf"])
                self.assertEqual([h.name for h in idx.query("ext:pdf", root_dir=root)], ["annual_report.pdf"])
                self.assertEqual(
                    {h.name for h in idx.query("ext:.pdf", root_dir=root, show_hidden=True)},
                    {"annual_report.pdf", ".hidden_secret.pdf"},
                )

                # size: filters (comparators + presets)
                gt_1mb = {h.name for h in idx.query("size:>1MB", root_dir=root)}
                self.assertEqual(gt_1mb, {"vacation_photo.jpg", "trailer.mp4", "symphony.flac"})
                lt_100kb = {h.name for h in idx.query("size:<100KB", root_dir=root)}
                self.assertEqual(lt_100kb, {"annual_report.pdf", "empty_note.txt", "tiny_memo.txt"})
                self.assertEqual([h.name for h in idx.query("size:empty", root_dir=root)], ["empty_note.txt"])
                self.assertEqual([h.name for h in idx.query("size:tiny", root_dir=root)], ["tiny_memo.txt"])
                self.assertEqual([h.name for h in idx.query("size:small", root_dir=root)], ["annual_report.pdf"])
                self.assertEqual([h.name for h in idx.query("size:medium", root_dir=root)], ["medium_doc.docx"])
                self.assertEqual(
                    {h.name for h in idx.query("size:large", root_dir=root)},
                    {"vacation_photo.jpg", "symphony.flac"},
                )
                self.assertEqual([h.name for h in idx.query("size:huge", root_dir=root)], ["trailer.mp4"])

                # datemodified: filters (calendar-day accurate via `now`)
                self.assertEqual(
                    {h.name for h in idx.query("datemodified:today", root_dir=root, now=now)},
                    {"vacation_photo.jpg", "empty_note.txt", "tiny_memo.txt", "Projects"},
                )
                self.assertEqual(
                    [h.name for h in idx.query("datemodified:yesterday", root_dir=root, now=now)],
                    ["trailer.mp4"],
                )
                self.assertEqual(
                    {h.name for h in idx.query("datemodified:thisweek", root_dir=root, now=now)},
                    {"vacation_photo.jpg", "trailer.mp4", "symphony.flac", "empty_note.txt", "tiny_memo.txt", "Projects"},
                )
                self.assertEqual(
                    {h.name for h in idx.query("datemodified:thismonth", root_dir=root, now=now)},
                    {
                        "vacation_photo.jpg",
                        "trailer.mp4",
                        "symphony.flac",
                        "annual_report.pdf",
                        "empty_note.txt",
                        "tiny_memo.txt",
                        "Projects",
                    },
                )

                # Combined Win7 query + latency budget (<50ms)
                t0 = time.perf_counter()
                combo = idx.query("annual ext:.pdf size:small datemodified:thismonth", root_dir=root, now=now)
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                self.assertEqual([h.name for h in combo], ["annual_report.pdf"])
                self.assertLess(elapsed_ms, 50.0)

    def test_throttled_background_warmup_respects_depth_and_cap(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aero7_r4_warm_") as td:
            root = Path(td) / "Documents"
            d = root
            for lvl in range(6):
                d = d / f"lvl{lvl}"
                d.mkdir(parents=True)
                (d / f"file_{lvl}.txt").write_text(f"level {lvl}", encoding="utf-8")

            db_path = Path(td) / "warm.db"
            with self.sidx.SearchIndex(db_path) as idx:
                th = idx.start_background_warmup(
                    roots=[root],
                    max_depth=2,
                    max_entries=100,
                    batch_size=5,
                    yield_seconds=0.001,
                )
                th.join(timeout=5.0)
                self.assertFalse(th.is_alive())
                self.assertTrue(idx.has_indexed_tree(root))
                # Depth 0, 1, 2 visited; deeper lvl5 file skipped by max_depth=2
                self.assertTrue(len(idx.query("file_0", root_dir=root)) == 1)
                self.assertEqual(idx.query("file_5", root_dir=root), [])


# ---------------------------------------------------------------------------
# 4. 5-Language i18n Parity & Pure Unix LF Gate
# ---------------------------------------------------------------------------

class TestWin7R4ExplorerI18nAndFormatting(unittest.TestCase):
    def test_explorer_i18n_5lang_parity_for_all_new_r4_keys(self) -> None:
        tbl = _parse_i18n_strings(EXPLORER_DIR / "i18n.py")
        en = tbl["en"]
        required_new_keys = (
            "group.size_unspecified",
            "group.size_huge",
            "group.size_gigantic",
            "group.date_today",
            "group.date_yesterday",
            "group.date_earlier_week",
            "group.date_earlier_month",
            "group.date_earlier_year",
            "group.date_long_ago",
            "props.tab_security",
            "props.sec_object_name",
            "props.sec_principals_hdr",
            "props.sec_edit_hint",
            "props.sec_edit_btn",
            "props.sec_editing_active",
            "props.sec_perms_for",
            "props.sec_allow",
            "props.sec_deny",
            "props.sec_perm_full",
            "props.sec_perm_modify",
            "props.sec_perm_rx",
            "props.sec_perm_read",
            "props.sec_perm_write",
            "props.sec_everyone",
            "props.sec_kind_user",
            "props.sec_kind_group",
            "props.sec_kind_other",
            "props.sec_multi_note",
            "props.sec_perm_denied_msg",
            "props.multi_summary",
            "props.multi_selected_items",
        )
        for key in required_new_keys:
            self.assertIn(key, en, f"Missing key in src/explorer/i18n.py[en]: {key}")

        en_keys = set(en.keys())
        for lang in LANGS:
            self.assertIn(lang, tbl)
            self.assertEqual(set(tbl[lang].keys()), en_keys, f"Key mismatch for {lang}")
            for k, en_val in en.items():
                val = tbl[lang][k]
                self.assertTrue(val.strip(), f"Empty translation {lang}.{k}")
                self.assertEqual(
                    set(PLACEHOLDER_RE.findall(val)),
                    set(PLACEHOLDER_RE.findall(en_val)),
                    f"Placeholder mismatch for {lang}.{k}",
                )

    def test_all_r4_explorer_files_use_pure_lf(self) -> None:
        targets = (
            EXPLORER_DIR / "explorer_grouping.py",
            EXPLORER_DIR / "search_index.py",
            EXPLORER_DIR / "explorer_views.py",
            EXPLORER_DIR / "explorer_menus.py",
            EXPLORER_DIR / "aero7_explorer.py",
            EXPLORER_DIR / "properties_dialog.py",
            EXPLORER_DIR / "explorer.css",
            EXPLORER_DIR / "i18n.py",
            Path(__file__).resolve(),
        )
        for path in targets:
            self.assertTrue(path.is_file(), f"Missing file: {path}")
            self.assertNotIn(b"\r\n", path.read_bytes(), f"{path.name} contains CRLF")


if __name__ == "__main__":
    unittest.main()
