"""Authentic PotPlayer keyboard shortcut catalog (exact default bindings)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ShortcutEntry:
    action_id: str
    key: str
    category: str
    label_en: str
    label_zh: str


# Authentic PotPlayer default hotkey table!
SHORTCUT_CATALOG: tuple[ShortcutEntry, ...] = (
    # File / Open
    ShortcutEntry("open_file", "Ctrl+O", "File", "Open File(s)", "打开文件"),
    ShortcutEntry("open_folder", "F2", "File", "Open Folder", "打开文件夹"),
    ShortcutEntry("open_url", "Ctrl+U", "File", "Open URL / Stream", "打开网络链接"),
    ShortcutEntry("load_subtitle", "Alt+O", "Subtitle", "Load External Subtitle", "载入外部字幕"),
    # Playback transport
    ShortcutEntry("play_pause", "Space", "Playback", "Play / Pause", "播放 / 暂停"),
    ShortcutEntry("stop", "F4", "Playback", "Stop Playback", "停止播放"),
    ShortcutEntry("prev_file", "PgUp", "Playback", "Previous File / Chapter", "上一个文件"),
    ShortcutEntry("next_file", "PgDown", "Playback", "Next File / Chapter", "下一个文件"),
    ShortcutEntry("seek_back_short", "Left", "Playback", "Seek Backward (5s)", "后退 5 秒"),
    ShortcutEntry("seek_fwd_short", "Right", "Playback", "Seek Forward (5s)", "前进 5 秒"),
    ShortcutEntry("seek_back_med", "Ctrl+Left", "Playback", "Seek Backward (30s)", "后退 30 秒"),
    ShortcutEntry("seek_fwd_med", "Ctrl+Right", "Playback", "Seek Forward (30s)", "前进 30 秒"),
    ShortcutEntry("seek_back_long", "Shift+Left", "Playback", "Seek Backward (1m)", "后退 1 分钟"),
    ShortcutEntry("seek_fwd_long", "Shift+Right", "Playback", "Seek Forward (1m)", "前进 1 分钟"),
    ShortcutEntry("seek_back_extra", "Alt+Left", "Playback", "Seek Backward (5m)", "后退 5 分钟"),
    ShortcutEntry("seek_fwd_extra", "Alt+Right", "Playback", "Seek Forward (5m)", "前进 5 分钟"),
    ShortcutEntry("frame_back", "D", "Playback", "Previous Frame", "上一帧 (逐帧后退)"),
    ShortcutEntry("frame_next", "F", "Playback", "Next Frame", "下一帧 (逐帧前进)"),
    ShortcutEntry("jump_to", "G", "Playback", "Jump To Time", "跳转到指定时间"),
    ShortcutEntry("speed_toggle", "Z", "Playback", "Reset / Toggle Speed (1.0x)", "正常速度 / 切换上次倍速"),
    ShortcutEntry("speed_down", "X", "Playback", "Decrease Speed (-0.1x)", "减速 (-0.1x)"),
    ShortcutEntry("speed_up", "C", "Playback", "Increase Speed (+0.1x)", "加速 (+0.1x)"),
    ShortcutEntry("ab_set_a", "[", "Playback", "A-B Repeat: Set Point A", "A-B 循环：设定起点 A"),
    ShortcutEntry("ab_set_b", "]", "Playback", "A-B Repeat: Set Point B", "A-B 循环：设定终点 B"),
    ShortcutEntry("ab_clear", "\\", "Playback", "A-B Repeat: Clear", "A-B 循环：取消"),
    ShortcutEntry("bookmark_add", "P", "Playback", "Add Bookmark", "添加书签"),
    ShortcutEntry("bookmark_manage", "H", "Playback", "Manage Bookmarks", "管理书签"),
    # Audio
    ShortcutEntry("volume_up", "Up", "Audio", "Volume Up (+5%)", "音量增加 (+5%)"),
    ShortcutEntry("volume_down", "Down", "Audio", "Volume Down (-5%)", "音量减小 (-5%)"),
    ShortcutEntry("mute", "M", "Audio", "Toggle Mute", "静音 / 取消静音"),
    ShortcutEntry("audio_track_cycle", "Alt+A", "Audio", "Cycle Audio Track", "切换音轨"),
    ShortcutEntry("audio_eq_toggle", "Shift+E", "Audio", "Toggle Audio Equalizer", "开关声音均衡器"),
    ShortcutEntry("audio_norm_toggle", "Shift+N", "Audio", "Toggle Volume Normalizer", "开关音量规格化"),
    ShortcutEntry("audio_sync_minus", "Shift+,", "Audio", "Audio Sync -50ms", "声音同步 -50ms"),
    ShortcutEntry("audio_sync_plus", "Shift+.", "Audio", "Audio Sync +50ms", "声音同步 +50ms"),
    ShortcutEntry("audio_sync_reset", "Shift+/", "Audio", "Reset Audio Sync", "重置声音同步"),
    # Subtitle
    ShortcutEntry("sub_toggle", "Alt+H", "Subtitle", "Show / Hide Subtitles", "显示 / 隐藏字幕"),
    ShortcutEntry("sub_track_cycle", "Alt+L", "Subtitle", "Cycle Subtitle Track", "切换字幕轨"),
    ShortcutEntry("sub_sync_minus", ",", "Subtitle", "Subtitle Sync -0.5s (<)", "字幕同步提前 -0.5s"),
    ShortcutEntry("sub_sync_plus", ".", "Subtitle", "Subtitle Sync +0.5s (>)", "字幕同步延迟 +0.5s"),
    ShortcutEntry("sub_sync_reset", "/", "Subtitle", "Reset Subtitle Sync", "重置字幕同步"),
    ShortcutEntry("sub_bigger", "Alt+PgUp", "Subtitle", "Increase Subtitle Size", "放大字幕"),
    ShortcutEntry("sub_smaller", "Alt+PgDown", "Subtitle", "Decrease Subtitle Size", "缩小字幕"),
    ShortcutEntry("sub_up", "Alt+Up", "Subtitle", "Move Subtitle Up", "字幕上移"),
    ShortcutEntry("sub_down", "Alt+Down", "Subtitle", "Move Subtitle Down", "字幕下移"),
    # Video & Color & Capture
    ShortcutEntry("video_eq_reset", "Q", "Video", "Reset Video Color Controls", "重置画面色彩参数"),
    ShortcutEntry("brightness_down", "W", "Video", "Decrease Brightness", "降低亮度"),
    ShortcutEntry("brightness_up", "E", "Video", "Increase Brightness", "提高亮度"),
    ShortcutEntry("contrast_down", "R", "Video", "Decrease Contrast", "降低对比度"),
    ShortcutEntry("contrast_up", "T", "Video", "Increase Contrast", "提高对比度"),
    ShortcutEntry("saturation_down", "Y", "Video", "Decrease Saturation", "降低饱和度"),
    ShortcutEntry("saturation_up", "U", "Video", "Increase Saturation", "提高饱和度"),
    ShortcutEntry("hue_down", "I", "Video", "Decrease Hue", "减少色调"),
    ShortcutEntry("hue_up", "O", "Video", "Increase Hue", "增加色调"),
    ShortcutEntry("rotate_cw", "Alt+K", "Video", "Rotate Video 90°", "旋转画面 90°"),
    ShortcutEntry("capture_source", "Ctrl+E", "Video", "Save Source Frame", "截存当前源画面"),
    ShortcutEntry("capture_screen", "Ctrl+Alt+E", "Video", "Save Screen Frame", "截存当前实画面"),
    ShortcutEntry("capture_copy", "Ctrl+C", "Video", "Copy Frame to Clipboard", "复制画面到剪贴板"),
    ShortcutEntry("capture_storyboard", "Alt+N", "Video", "Create Storyboard Grid", "创建缩略图连拍概览"),
    # Window / Panels / Info
    ShortcutEntry("fullscreen", "Return", "Window", "Toggle Fullscreen", "切换全屏"),
    ShortcutEntry("fullscreen_alt", "Alt+Return", "Window", "Toggle Fullscreen (Alt)", "切换全屏 (Alt)"),
    ShortcutEntry("borderless", "Shift+Return", "Window", "Toggle Borderless Mode", "切换无边框模式"),
    ShortcutEntry("always_on_top", "Ctrl+T", "Window", "Cycle Always on Top", "切换窗口置顶模式"),
    ShortcutEntry("size_50", "1", "Window", "50% Window Size", "0.5 倍窗口尺寸"),
    ShortcutEntry("size_100", "2", "Window", "100% Window Size", "1.0 倍原始窗口尺寸"),
    ShortcutEntry("size_150", "3", "Window", "150% Window Size", "1.5 倍窗口尺寸"),
    ShortcutEntry("size_200", "4", "Window", "200% Window Size", "2.0 倍窗口尺寸"),
    ShortcutEntry("preferences", "F5", "Panels", "Preferences", "选项 / 参数设置"),
    ShortcutEntry("playlist_toggle", "F6", "Panels", "Toggle Playlist", "显示 / 隐藏播放列表"),
    ShortcutEntry("control_panel", "F7", "Panels", "Toggle Control Panel", "显示 / 隐藏控制面板"),
    ShortcutEntry("osd_stats", "Tab", "Info", "Toggle Playback Info Overlay", "开关屏幕简短播放信息"),
    ShortcutEntry("media_info", "Ctrl+F1", "Info", "File / Codec Properties", "属性与解码信息"),
    ShortcutEntry("boss_key", "F12", "Window", "Boss Key (Hide & Pause)", "老板键"),
)


def shortcut_map_by_id() -> dict[str, ShortcutEntry]:
    return {entry.action_id: entry for entry in SHORTCUT_CATALOG}
