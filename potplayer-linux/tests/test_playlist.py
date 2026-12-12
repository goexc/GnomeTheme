"""Tests for multi-album playlist manager, natural sorting, sibling discovery, and .dpl/.m3u8/.pls I/O."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from potplayer.core.constants import (
    DISCOVER_ALL_IN_FOLDER,
    DISCOVER_SELECTED_ONLY,
    DISCOVER_SIMILAR,
    REPEAT_ALL,
    REPEAT_ONE,
    REPEAT_SEQUENTIAL,
    REPEAT_SHUFFLE,
)
from potplayer.core.playlist import (
    PlaylistAlbum,
    PlaylistItem,
    PlaylistManager,
    discover_sibling_media,
    load_playlist_file,
    natural_sort_key,
    parse_dpl,
    parse_m3u,
    parse_pls,
    save_playlist_file,
    serialize_dpl,
    serialize_m3u8,
)


class PlaylistTests(unittest.TestCase):
    def test_natural_sort_orders_episodes_numerically(self) -> None:
        names = ["Show_E10.mkv", "Show_E2.mkv", "Show_E1.mkv", "Show_E20.mkv", "Show_E3.mkv"]
        names.sort(key=natural_sort_key)
        self.assertEqual(names, ["Show_E1.mkv", "Show_E2.mkv", "Show_E3.mkv", "Show_E10.mkv", "Show_E20.mkv"])

    def test_sibling_discovery_modes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            files = [
                "Anime_S01E01_1080p.mkv",
                "Anime_S01E02_1080p.mkv",
                "Anime_S01E10_1080p.mkv",
                "CompletelyDifferentMovie.mp4",
                "notes.txt",
            ]
            for f in files:
                (root / f).write_bytes(b"0")

            target = root / "Anime_S01E02_1080p.mkv"

            similar = [p.name for p in discover_sibling_media(target, DISCOVER_SIMILAR)]
            self.assertEqual(similar, ["Anime_S01E01_1080p.mkv", "Anime_S01E02_1080p.mkv", "Anime_S01E10_1080p.mkv"])

            all_media = [p.name for p in discover_sibling_media(target, DISCOVER_ALL_IN_FOLDER)]
            self.assertEqual(len(all_media), 4)
            self.assertIn("CompletelyDifferentMovie.mp4", all_media)
            self.assertNotIn("notes.txt", all_media)

            only_one = [p.name for p in discover_sibling_media(target, DISCOVER_SELECTED_ONLY)]
            self.assertEqual(only_one, ["Anime_S01E02_1080p.mkv"])

    def test_dpl_roundtrip(self) -> None:
        items = [
            PlaylistItem(path="/videos/ep01.mkv", title="Episode 01", duration=1440.5),
            PlaylistItem(path="https://example.com/live.m3u8", title="Live Stream", duration=0.0),
        ]
        dpl_text = serialize_dpl(items, current_index=0, playtime_ms=12345)
        self.assertTrue(dpl_text.startswith("DAUMPLAYLIST\n"))
        self.assertIn("playname=/videos/ep01.mkv", dpl_text)
        self.assertIn("1*duration2*1440500", dpl_text)

        parsed = parse_dpl(dpl_text)
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0].path, "/videos/ep01.mkv")
        self.assertEqual(parsed[0].title, "Episode 01")
        self.assertAlmostEqual(parsed[0].duration, 1440.5, places=2)
        self.assertEqual(parsed[1].path, "https://example.com/live.m3u8")

    def test_m3u8_and_pls_parsing(self) -> None:
        items = [
            PlaylistItem(path="/media/song1.flac", title="Track One", duration=215.0),
            PlaylistItem(path="/media/song2.mp3", title="Track Two", duration=180.0),
        ]
        m3u_txt = serialize_m3u8(items)
        parsed = parse_m3u(m3u_txt)
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0].title, "Track One")
        self.assertEqual(parsed[1].duration, 180.0)

        pls_txt = "[playlist]\nFile1=/a/b.mp4\nTitle1=Clip B\nLength1=95\nNumberOfEntries=1\n"
        pls_items = parse_pls(pls_txt)
        self.assertEqual(len(pls_items), 1)
        self.assertEqual(pls_items[0].title, "Clip B")
        self.assertEqual(pls_items[0].duration, 95.0)

    def test_repeat_and_shuffle_order(self) -> None:
        alb = PlaylistAlbum(
            name="Test",
            items=[PlaylistItem(path=f"/v/{i}.mp4") for i in range(4)],
            current_index=3,
        )
        self.assertEqual(alb.next_index(REPEAT_SEQUENTIAL, manual=False), -1)
        self.assertEqual(alb.next_index(REPEAT_ALL, manual=False), 0)
        self.assertEqual(alb.next_index(REPEAT_ONE, manual=False), 3)
        nxt = alb.next_index(REPEAT_SHUFFLE, manual=False)
        self.assertIn(nxt, (0, 1, 2))

    def test_multi_album_persistence_and_file_io(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            f1 = root / "ep1.mkv"
            f2 = root / "ep2.mkv"
            f1.write_bytes(b"1")
            f2.write_bytes(b"2")

            state_file = root / "playlist_state.json"
            mgr = PlaylistManager(default_album_name="Default", storage_path=state_file)
            cur = mgr.open_targets([str(f2)], discover_mode=DISCOVER_SIMILAR)
            self.assertIsNotNone(cur)
            self.assertEqual(Path(cur.path).name, "ep2.mkv")
            self.assertEqual(len(mgr.active_album.items), 2)
            self.assertEqual(mgr.active_album.current_index, 1)

            mgr.add_album("Movies")
            mgr.save_state()

            mgr2 = PlaylistManager(storage_path=state_file)
            mgr2.load_state()
            self.assertEqual(len(mgr2.albums), 2)
            self.assertEqual(mgr2.albums[1].name, "Movies")

            dpl_path = root / "export.dpl"
            save_playlist_file(dpl_path, mgr.albums[0].items, current_index=1)
            reloaded = load_playlist_file(dpl_path)
            self.assertEqual(len(reloaded), 2)


if __name__ == "__main__":
    unittest.main()
