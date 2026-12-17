"""Unit tests for PotPlayer standard Freedesktop MPRIS2 D-Bus service."""

from __future__ import annotations

import unittest

from potplayer.core.mpris_service import (
    MPRIS_BUS_NAME,
    MPRIS_OBJECT_PATH,
    MPRIS_PLAYER_IFACE,
    MPRIS_ROOT_IFACE,
    MprisPlaybackState,
    MprisService,
    build_mpris_metadata,
)


class TestMprisService(unittest.TestCase):
    def test_constants_match_freedesktop_spec(self) -> None:
        self.assertEqual(MPRIS_OBJECT_PATH, "/org/mpris/MediaPlayer2")
        self.assertEqual(MPRIS_ROOT_IFACE, "org.mpris.MediaPlayer2")
        self.assertEqual(MPRIS_PLAYER_IFACE, "org.mpris.MediaPlayer2.Player")
        self.assertTrue(MPRIS_BUS_NAME.startswith("org.mpris.MediaPlayer2."))

    def test_build_mpris_metadata_empty_and_populated(self) -> None:
        empty = MprisPlaybackState()
        self.assertEqual(build_mpris_metadata(empty), {})

        st = MprisPlaybackState(
            playback_status="Playing",
            title="Demo Clip",
            artist="Creator",
            album="Showcase",
            media_path="/tmp/demo clip.mkv",
            duration_us=125_000_000,
        )
        meta = build_mpris_metadata(st)
        self.assertTrue(meta["mpris:trackid"].startswith("/org/mpris/MediaPlayer2/Track/"))
        self.assertEqual(meta["xesam:title"], "Demo Clip")
        self.assertEqual(meta["xesam:artist"], ["Creator"])
        self.assertEqual(meta["xesam:album"], "Showcase")
        self.assertEqual(meta["mpris:length"], 125_000_000)
        self.assertTrue(meta["xesam:url"].startswith("file://"))
        self.assertIn("demo%20clip.mkv", meta["xesam:url"])

    def test_update_state_and_dispatch_commands_headless_safe(self) -> None:
        events: list[tuple[str, object]] = []
        svc = MprisService(
            on_play=lambda: events.append(("play", None)),
            on_pause=lambda: events.append(("pause", None)),
            on_play_pause=lambda: events.append(("play_pause", None)),
            on_stop=lambda: events.append(("stop", None)),
            on_next=lambda: events.append(("next", None)),
            on_previous=lambda: events.append(("previous", None)),
            on_seek_us=lambda us: events.append(("seek", us)),
            on_raise=lambda: events.append(("raise", None)),
            on_quit=lambda: events.append(("quit", None)),
            on_set_volume=lambda vol: events.append(("volume", vol)),
        )

        # On Windows / headless test hosts without Linux QtDBus, start() degrades cleanly.
        svc.start()

        diff = svc.update_state(
            playback_status="Playing",
            title="Track 01",
            media_path="/music/track01.flac",
            duration_sec=240.5,
            position_sec=12.0,
            volume=0.75,
            can_go_next=True,
            can_go_previous=True,
        )
        self.assertEqual(diff["PlaybackStatus"], "Playing")
        self.assertIn("Metadata", diff)
        self.assertEqual(diff["Metadata"]["mpris:length"], 240_500_000)
        self.assertAlmostEqual(diff["Volume"], 0.75, places=4)
        self.assertTrue(diff["CanGoNext"])
        self.assertTrue(diff["CanGoPrevious"])

        # Position-only update does not spam PropertiesChanged keys.
        pos_diff = svc.update_state(position_sec=15.25)
        self.assertEqual(pos_diff, {})
        self.assertEqual(svc.state.position_us, 15_250_000)

        for cmd in ("play", "pause", "play_pause", "stop", "next", "previous", "raise", "quit"):
            self.assertTrue(svc.dispatch_command(cmd))
        self.assertTrue(svc.dispatch_command("seek_us", 5_000_000))
        self.assertTrue(svc.dispatch_command("set_volume", 0.5))
        self.assertFalse(svc.dispatch_command("nonexistent"))

        names = [e[0] for e in events]
        self.assertEqual(
            names,
            ["play", "pause", "play_pause", "stop", "next", "previous", "raise", "quit", "seek", "volume"],
        )
        svc.stop()
        self.assertFalse(svc.active)


if __name__ == "__main__":
    unittest.main()
