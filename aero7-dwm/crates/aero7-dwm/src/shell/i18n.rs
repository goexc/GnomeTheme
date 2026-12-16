//! Five-language live internationalization (`en`, `zh-CN`, `zh-TW`, `ja`, `ko`) for Scheme I Shell UI.
//!
//! Aligns 100% with ADR-0001 L4 & ADR-0004 L15 (`org.gnome.shell.extensions.aero7-glass theme-language`).

/// Supported Aero7 Glass Suite UI languages.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Default)]
pub enum Lang {
    En,
    #[default]
    ZhCn,
    ZhTw,
    Ja,
    Ko,
}

impl Lang {
    /// Parse a GSettings/locale string (`en`, `zh-CN`, `zh_CN.UTF-8`, `zh-TW`, `ja`, `ko`).
    pub fn from_code(raw: &str) -> Self {
        let low = raw.trim().to_ascii_lowercase().replace('_', "-");
        if low.starts_with("zh-tw") || low.starts_with("zh-hk") || low.starts_with("zh-hant") {
            Self::ZhTw
        } else if low.starts_with("zh") {
            Self::ZhCn
        } else if low.starts_with("ja") {
            Self::Ja
        } else if low.starts_with("ko") {
            Self::Ko
        } else if low.starts_with("en") {
            Self::En
        } else {
            Self::ZhCn
        }
    }

    pub fn from_env() -> Self {
        for var in ["AERO7_DWM_LANG", "LC_ALL", "LC_MESSAGES", "LANG"] {
            if let Ok(val) = std::env::var(var) {
                if !val.trim().is_empty() && !val.eq_ignore_ascii_case("C") && !val.eq_ignore_ascii_case("POSIX") {
                    return Self::from_code(&val);
                }
            }
        }
        Self::En
    }

    pub const fn code(&self) -> &'static str {
        match self {
            Self::En => "en",
            Self::ZhCn => "zh-CN",
            Self::ZhTw => "zh-TW",
            Self::Ja => "ja",
            Self::Ko => "ko",
        }
    }

    #[cfg_attr(not(test), allow(dead_code))]
    pub const ALL: [Lang; 5] = [Self::En, Self::ZhCn, Self::ZhTw, Self::Ja, Self::Ko];
}

/// All canonical UI translation keys audited for 5-language completeness.
#[cfg_attr(not(test), allow(dead_code))]
pub const ALL_KEYS: &[&str] = &[
    "window.default_title",
    "start.search_placeholder",
    "start.shutdown_exit",
    "start.item.explorer",
    "start.item.explorer_sub",
    "start.item.controlpanel",
    "start.item.controlpanel_sub",
    "start.item.terminal",
    "start.item.terminal_sub",
    "start.item.notepad",
    "start.item.notepad_sub",
    "start.item.calc",
    "start.item.calc_sub",
    "start.item.taskmgr",
    "start.item.taskmgr_sub",
    "start.item.potplayer",
    "start.item.potplayer_sub",
    "start.item.dwm_demo",
    "start.item.dwm_demo_sub",
    "place.home",
    "place.documents",
    "place.pictures",
    "place.music",
    "place.computer",
    "place.controlpanel",
    "place.devices",
    "place.about_dwm",
    "desktop.computer",
    "desktop.user",
    "desktop.network",
    "desktop.recycle_bin",
    "ctx.refresh",
    "ctx.next_wallpaper",
    "ctx.display_settings",
    "ctx.personalize",
    "ctx.open_terminal",
    "lock.locked_title",
    "lock.locked_hint",
];

/// Look up a localized string across all 5 supported languages.
pub fn t(lang: Lang, key: &str) -> &'static str {
    let idx = match lang {
        Lang::En => 0,
        Lang::ZhCn => 1,
        Lang::ZhTw => 2,
        Lang::Ja => 3,
        Lang::Ko => 4,
    };
    let row: [&'static str; 5] = match key {
        "window.default_title" => [
            "Aero7 Window",
            "Aero7 窗口",
            "Aero7 視窗",
            "Aero7 ウィンドウ",
            "Aero7 창",
        ],
        "start.search_placeholder" => [
            "Search programs and files...",
            "搜索程序和文件...",
            "搜尋程式及檔案...",
            "プログラムとファイルの検索...",
            "프로그램 및 파일 검색...",
        ],
        "start.shutdown_exit" => [
            "Shut down / Exit  ▸",
            "关机 / 退出  ▸",
            "關機 / 結束  ▸",
            "シャットダウン / 終了  ▸",
            "시스템 종료 / 끝내기  ▸",
        ],
        "start.item.explorer" => [
            "Windows Explorer",
            "文件资源管理器",
            "檔案總管",
            "エクスプローラー",
            "파일 탐색기",
        ],
        "start.item.explorer_sub" => [
            "Aero7 Explorer (aero_dwm_v1)",
            "Aero7 资源管理器 (真毛玻璃)",
            "Aero7 檔案總管 (真毛玻璃)",
            "Aero7 エクスプローラー (DWM)",
            "Aero7 탐색기 (DWM 글래스)",
        ],
        "start.item.controlpanel" => [
            "Control Panel",
            "控制面板",
            "控制台",
            "コントロール パネル",
            "제어판",
        ],
        "start.item.controlpanel_sub" => [
            "Personalization & System",
            "个性化、显示与系统设置",
            "個人化、顯示與系統設定",
            "個人設定とシステム設定",
            "개인 설정 및 시스템 설정",
        ],
        "start.item.terminal" => [
            "Terminal (Ptyxis)",
            "终端 (Ptyxis)",
            "終端機 (Ptyxis)",
            "端末 (Ptyxis)",
            "터미널 (Ptyxis)",
        ],
        "start.item.terminal_sub" => [
            "AlmaLinux System Terminal",
            "AlmaLinux 系统终端",
            "AlmaLinux 系統終端機",
            "AlmaLinux システム端末",
            "AlmaLinux 시스템 터미널",
        ],
        "start.item.notepad" => [
            "Notepad",
            "记事本",
            "記事本",
            "メモ帳",
            "메모장",
        ],
        "start.item.notepad_sub" => [
            "Aero7 Text Editor",
            "Aero7 纯文本编辑器",
            "Aero7 純文字編輯器",
            "Aero7 テキストエディター",
            "Aero7 텍스트 편집기",
        ],
        "start.item.calc" => [
            "Calculator",
            "计算器",
            "小算盤",
            "電卓",
            "계산기",
        ],
        "start.item.calc_sub" => [
            "Standard / Scientific / Stats",
            "标准 / 科学 / 程序员 / 统计",
            "標準 / 工程 / 程式 / 統計",
            "標準 / 関数 / プログラマー",
            "표준 / 공학 / 프로그래머",
        ],
        "start.item.taskmgr" => [
            "Task Manager",
            "任务管理器",
            "工作管理員",
            "タスク マネージャー",
            "작업 관리자",
        ],
        "start.item.taskmgr_sub" => [
            "Processes & Live Telemetry",
            "进程与实时硬件性能监控",
            "處理程序與即時硬體效能監控",
            "プロセスとリアルタイム監視",
            "프로세스 및 실시간 성능 모니터",
        ],
        "start.item.potplayer" => [
            "PotPlayer",
            "PotPlayer 播放器",
            "PotPlayer 播放器",
            "PotPlayer プレーヤー",
            "PotPlayer 플레이어",
        ],
        "start.item.potplayer_sub" => [
            "Qt6 / libmpv Media Player",
            "Qt6 / libmpv 硬件媒体播放器",
            "Qt6 / libmpv 硬體媒體播放器",
            "Qt6 / libmpv メディアプレーヤー",
            "Qt6 / libmpv 미디어 플레이어",
        ],
        "start.item.dwm_demo" => [
            "Extended Glass Demo",
            "延展玻璃演示 (DWM)",
            "延伸玻璃示範 (DWM)",
            "拡張ガラスデモ (DWM)",
            "확장 글래스 데모 (DWM)",
        ],
        "start.item.dwm_demo_sub" => [
            "aero_dwm_v1 Native Client",
            "aero_dwm_v1 原生协议演示",
            "aero_dwm_v1 原生協定示範",
            "aero_dwm_v1 ネイティブクライアント",
            "aero_dwm_v1 네이티브 클라이언트",
        ],
        "place.home" => [
            "Personal Folder",
            "主文件夹",
            "個人資料夾",
            "個人用フォルダー",
            "개인 폴더",
        ],
        "place.documents" => [
            "Documents",
            "文档",
            "文件",
            "ドキュメント",
            "문서",
        ],
        "place.pictures" => [
            "Pictures",
            "图片",
            "圖片",
            "ピクチャ",
            "사진",
        ],
        "place.music" => [
            "Music",
            "音乐",
            "音樂",
            "ミュージック",
            "음악",
        ],
        "place.computer" => [
            "Computer",
            "计算机",
            "電腦",
            "コンピューター",
            "컴퓨터",
        ],
        "place.controlpanel" => [
            "Control Panel",
            "控制面板",
            "控制台",
            "コントロール パネル",
            "제어판",
        ],
        "place.devices" => [
            "Devices and Printers",
            "设备和打印机",
            "裝置和印表機",
            "デバイスとプリンター",
            "장치 및 프린터",
        ],
        "place.about_dwm" => [
            "Aero7 DWM Alpha",
            "Aero7 DWM (Alpha)",
            "Aero7 DWM (Alpha)",
            "Aero7 DWM (Alpha)",
            "Aero7 DWM (Alpha)",
        ],
        "desktop.computer" => [
            "Computer",
            "计算机",
            "電腦",
            "コンピューター",
            "컴퓨터",
        ],
        "desktop.user" => [
            "User Files",
            "用户文件",
            "使用者檔案",
            "ユーザー",
            "사용자 파일",
        ],
        "desktop.network" => [
            "Network",
            "网络",
            "網路",
            "ネットワーク",
            "네트워크",
        ],
        "desktop.recycle_bin" => [
            "Recycle Bin",
            "回收站",
            "資源回收筒",
            "ごみ箱",
            "휴지통",
        ],
        "ctx.refresh" => [
            "Refresh",
            "刷新(E)",
            "重新整理(E)",
            "最新の情報に更新(E)",
            "새로 고침(E)",
        ],
        "ctx.next_wallpaper" => [
            "Next desktop background",
            "下一个桌面背景(N)",
            "下一個桌面背景(N)",
            "次のデスクトップの背景(N)",
            "다음 바탕 화면 배경(N)",
        ],
        "ctx.display_settings" => [
            "Screen resolution",
            "屏幕分辨率(C)",
            "螢幕解析度(C)",
            "画面の解像度(C)",
            "화면 해상도(C)",
        ],
        "ctx.personalize" => [
            "Personalize",
            "个性化(R)",
            "個人化(R)",
            "個人設定(R)",
            "개인 설정(R)",
        ],
        "ctx.open_terminal" => [
            "Open Terminal here",
            "在此打开终端(T)",
            "在此開啟終端機(T)",
            "ここで端末を開く(T)",
            "여기서 터미널 열기(T)",
        ],
        "lock.locked_title" => [
            "Session Locked",
            "会话已锁定",
            "工作階段已鎖定",
            "セッションはロックされています",
            "세션이 잠겼습니다",
        ],
        "lock.locked_hint" => [
            "Waiting for ext-session-lock-v1 client...",
            "等待锁屏客户端 (ext-session-lock-v1)...",
            "正在等待鎖定畫面用戶端 (ext-session-lock-v1)...",
            "ロック画面クライアントを待機中...",
            "잠금 화면 클라이언트 대기 중...",
        ],
        _ => ["", "", "", "", ""],
    };
    row[idx]
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_all_5_languages_complete_and_non_empty() {
        for &lang in &Lang::ALL {
            for &key in ALL_KEYS {
                let val = t(lang, key);
                assert!(
                    !val.trim().is_empty(),
                    "Missing translation for lang={} key={}",
                    lang.code(),
                    key
                );
            }
        }
    }

    #[test]
    fn test_lang_parsing_variants() {
        assert_eq!(Lang::from_code("en_US.UTF-8"), Lang::En);
        assert_eq!(Lang::from_code("zh-CN"), Lang::ZhCn);
        assert_eq!(Lang::from_code("zh_CN.UTF-8"), Lang::ZhCn);
        assert_eq!(Lang::from_code("zh-TW"), Lang::ZhTw);
        assert_eq!(Lang::from_code("zh_HK"), Lang::ZhTw);
        assert_eq!(Lang::from_code("ja_JP.UTF-8"), Lang::Ja);
        assert_eq!(Lang::from_code("ko-KR"), Lang::Ko);
    }
}
