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
                if !val.trim().is_empty()
                    && !val.eq_ignore_ascii_case("C")
                    && !val.eq_ignore_ascii_case("POSIX")
                {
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
    "start.all_programs",
    "start.back",
    "start.search_results",
    "start.no_results",
    "start.run_command",
    "start.shutdown",
    "start.shutdown_exit",
    "start.power.lock",
    "start.power.logoff",
    "start.power.restart",
    "start.power.shutdown",
    "start.power.exit_dwm",
    "start.cat.accessories",
    "start.cat.internet",
    "start.cat.system",
    "start.cat.office",
    "start.cat.graphics",
    "start.cat.media",
    "start.cat.development",
    "start.cat.other",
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
    "sysmenu.restore",
    "sysmenu.move",
    "sysmenu.size",
    "sysmenu.minimize",
    "sysmenu.maximize",
    "sysmenu.close",
    "start.jumplist.pinned",
    "start.jumplist.recent",
    "start.jumplist.tasks",
    "start.jumplist.new_window",
    "start.search.programs_group",
    "start.search.control_panel_group",
    "start.search.files_group",
    "ctx.view_large",
    "ctx.view_medium",
    "ctx.view_small",
    "ctx.auto_arrange",
    "ctx.align_to_grid",
    "ctx.sort_name",
    "ctx.sort_type",
    "ctx.paste",
    "ctx.new_folder",
    "ctx.new_text_doc",
    "ctx.empty_recycle_bin",
    "ctx.gadgets",
    "ctx.icon.open",
    "ctx.icon.cut",
    "ctx.icon.copy",
    "ctx.icon.delete",
    "ctx.icon.rename",
    "ctx.icon.properties",
    "desktop.new_folder_default",
    "desktop.new_text_doc_default",
    "tb.cascade",
    "tb.stacked",
    "tb.side_by_side",
    "tb.show_desktop",
    "tb.task_manager",
    "tb.lock_taskbar",
    "tb.small_icons",
    "tb.auto_hide",
    "tb.dock_top",
    "tb.dock_bottom",
    "tb.combine_cycle",
    "tb.properties",
    "jump.pinned",
    "jump.recent",
    "jump.tasks",
    "jump.new_window",
    "jump.pin",
    "jump.unpin",
    "jump.close_window",
    "jump.close_all",
    "switcher.desktop",
    "winp.title",
    "winp.computer_only",
    "winp.duplicate",
    "winp.extend",
    "winp.projector_only",
    "flyout.volume.title",
    "flyout.volume.mixer",
    "flyout.volume.muted",
    "flyout.network.title",
    "flyout.network.connected",
    "flyout.network.disconnected",
    "flyout.network.wired",
    "flyout.network.wifi",
    "flyout.network.center",
    "flyout.network.connect",
    "flyout.network.disconnect",
    "flyout.network.password_placeholder",
    "flyout.clock.change_settings",
    "flyout.power.title",
    "flyout.power.ac",
    "flyout.power.battery",
    "flyout.power.balanced",
    "flyout.power.performance",
    "flyout.power.saver",
    "flyout.power.notifications",
    "flyout.power.no_notifications",
    "flyout.power.clear_all",
    "flyout.power.open_center",
    "flyout.tray.overflow_title",
    "flyout.tray.empty",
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
        "window.default_title" => ["Aero7 Window", "Aero7 窗口", "Aero7 視窗", "Aero7 ウィンドウ", "Aero7 창"],
        "start.search_placeholder" => [
            "Search programs and files",
            "搜索程序和文件",
            "搜尋程式及檔案",
            "プログラムとファイルの検索",
            "프로그램 및 파일 검색",
        ],
        "start.all_programs" => ["All Programs", "所有程序", "所有程式", "すべてのプログラム", "모든 프로그램"],
        "start.back" => ["Back", "返回", "返回", "戻る", "뒤로"],
        "start.search_results" => ["Programs", "程序", "程式", "プログラム", "프로그램"],
        "start.no_results" => ["No items match your search.", "没有匹配的项目。", "找不到符合的項目。", "一致する項目がありません。", "일치하는 항목이 없습니다."],
        "start.run_command" => ["Run command", "运行命令", "執行命令", "コマンドを実行", "명령 실행"],
        "start.shutdown" => ["Shut down", "关机", "關機", "シャットダウン", "시스템 종료"],
        "start.shutdown_exit" => ["Shut down", "关机", "關機", "シャットダウン", "시스템 종료"],
        "start.power.lock" => ["Lock (Win+L)", "锁定 (Win+L)", "鎖定 (Win+L)", "ロック (Win+L)", "잠금 (Win+L)"],
        "start.power.logoff" => ["Log off", "注销", "登出", "ログオフ", "로그오프"],
        "start.power.restart" => ["Restart", "重新启动", "重新啟動", "再起動", "다시 시작"],
        "start.power.shutdown" => ["Shut down", "关机", "關機", "シャットダウン", "시스템 종료"],
        "start.power.exit_dwm" => ["Exit Aero7 DWM", "退出 Aero7 DWM", "結束 Aero7 DWM", "Aero7 DWM を終了", "Aero7 DWM 종료"],
        "start.cat.accessories" => ["Accessories", "附件", "附屬應用程式", "アクセサリ", "보조프로그램"],
        "start.cat.internet" => ["Internet", "网络与互联网", "網際網路", "インターネット", "인터넷"],
        "start.cat.system" => ["System Tools", "系统工具", "系統工具", "システム ツール", "시스템 도구"],
        "start.cat.office" => ["Office", "办公", "辦公", "オフィス", "오피스"],
        "start.cat.graphics" => ["Graphics", "图像", "美工繪圖", "グラフィックス", "그래픽"],
        "start.cat.media" => ["Sound & Video", "影音", "影音", "サウンドとビデオ", "음악 및 비디오"],
        "start.cat.development" => ["Development", "编程开发", "開發工具", "プログラミング", "개발"],
        "start.cat.other" => ["Other Applications", "其他程序", "其他程式", "その他", "기타"],
        "start.item.explorer" => ["Windows Explorer", "文件资源管理器", "檔案總管", "エクスプローラー", "파일 탐색기"],
        "start.item.explorer_sub" => ["Aero7 Explorer (aero_dwm_v1)", "Aero7 资源管理器 (真毛玻璃)", "Aero7 檔案總管 (真毛玻璃)", "Aero7 エクスプローラー (DWM)", "Aero7 탐색기 (DWM 글래스)"],
        "start.item.controlpanel" => ["Control Panel", "控制面板", "控制台", "コントロール パネル", "제어판"],
        "start.item.controlpanel_sub" => ["Personalization & System", "个性化、显示与系统设置", "個人化、顯示與系統設定", "個人設定とシステム設定", "개인 설정 및 시스템 설정"],
        "start.item.terminal" => ["Command Prompt", "命令提示符", "命令提示字元", "コマンド プロンプト", "명령 프롬프트"],
        "start.item.terminal_sub" => ["Win7-Style Bash Console", "仿 Win7 风格 Bash 命令行", "仿 Win7 風格 Bash 命令列", "Win7 風 Bash コンソール", "Win7 스타일 Bash 콘솔"],
        "start.item.notepad" => ["Notepad", "记事本", "記事本", "メモ帳", "메모장"],
        "start.item.notepad_sub" => ["Aero7 Text Editor", "Aero7 纯文本编辑器", "Aero7 純文字編輯器", "Aero7 テキストエディター", "Aero7 텍스트 편집기"],
        "start.item.calc" => ["Calculator", "计算器", "小算盤", "電卓", "계산기"],
        "start.item.calc_sub" => ["Standard / Scientific / Stats", "标准 / 科学 / 程序员 / 统计", "標準 / 工程 / 程式 / 統計", "標準 / 関数 / プログラマー", "표준 / 공학 / 프로그래머"],
        "start.item.taskmgr" => ["Task Manager", "任务管理器", "工作管理員", "タスク マネージャー", "작업 관리자"],
        "start.item.taskmgr_sub" => ["Processes & Live Telemetry", "进程与实时硬件性能监控", "處理程序與即時硬體效能監控", "プロセスとリアルタイム監視", "프로세스 및 실시간 성능 모니터"],
        "start.item.potplayer" => ["PotPlayer", "PotPlayer 播放器", "PotPlayer 播放器", "PotPlayer プレーヤー", "PotPlayer 플레이어"],
        "start.item.potplayer_sub" => ["Qt6 / libmpv Media Player", "Qt6 / libmpv 硬件媒体播放器", "Qt6 / libmpv 硬體媒體播放器", "Qt6 / libmpv メディアプレーヤー", "Qt6 / libmpv 미디어 플레이어"],
        "start.item.dwm_demo" => ["Extended Glass Demo", "延展玻璃演示 (DWM)", "延伸玻璃示範 (DWM)", "拡張ガラスデモ (DWM)", "확장 글래스 데모 (DWM)"],
        "start.item.dwm_demo_sub" => ["aero_dwm_v1 Native Client", "aero_dwm_v1 原生协议演示", "aero_dwm_v1 原生協定示範", "aero_dwm_v1 ネイティブクライアント", "aero_dwm_v1 네이티브 클라이언트"],
        "place.home" => ["Personal Folder", "主文件夹", "個人資料夾", "個人用フォルダー", "개인 폴더"],
        "place.documents" => ["Documents", "文档", "文件", "ドキュメント", "문서"],
        "place.pictures" => ["Pictures", "图片", "圖片", "ピクチャ", "사진"],
        "place.music" => ["Music", "音乐", "音樂", "ミュージック", "음악"],
        "place.computer" => ["Computer", "计算机", "電腦", "コンピューター", "컴퓨터"],
        "place.controlpanel" => ["Control Panel", "控制面板", "控制台", "コントロール パネル", "제어판"],
        "place.devices" => ["Devices and Printers", "设备和打印机", "裝置和印表機", "デバイスとプリンター", "장치 및 프린터"],
        "place.about_dwm" => ["Default Programs", "默认程序", "預設程式", "既定のプログラム", "기본 프로그램"],
        "desktop.computer" => ["Computer", "计算机", "電腦", "コンピューター", "컴퓨터"],
        "desktop.user" => ["User Files", "用户文件", "使用者檔案", "ユーザー", "사용자 파일"],
        "desktop.network" => ["Network", "网络", "網路", "ネットワーク", "네트워크"],
        "desktop.recycle_bin" => ["Recycle Bin", "回收站", "資源回收筒", "ごみ箱", "휴지통"],
        "ctx.refresh" => ["Refresh", "刷新(E)", "重新整理(E)", "最新の情報に更新(E)", "새로 고침(E)"],
        "ctx.next_wallpaper" => ["Next desktop background", "下一个桌面背景(N)", "下一個桌面背景(N)", "次のデスクトップの背景(N)", "다음 바탕 화면 배경(N)"],
        "ctx.display_settings" => ["Screen resolution", "屏幕分辨率(C)", "螢幕解析度(C)", "画面の解像度(C)", "화면 해상도(C)"],
        "ctx.personalize" => ["Personalize", "个性化(R)", "個人化(R)", "個人設定(R)", "개인 설정(R)"],
        "ctx.open_terminal" => ["Open command window here", "在此处打开命令窗口(W)", "在此處開啟命令視窗(W)", "コマンド ウィンドウをここで開く(W)", "여기서 명령 창 열기(W)"],
        "tb.cascade" => ["Cascade windows", "层叠窗口(D)", "重疊顯示視窗(D)", "重ねて表示(D)", "창 계단식 배열(D)"],
        "tb.stacked" => ["Show windows stacked", "堆叠显示窗口(E)", "上下並排顯示視窗(E)", "上下に並べて表示(E)", "창 가로 정렬 보기(E)"],
        "tb.side_by_side" => ["Show windows side by side", "并排显示窗口(I)", "並排顯示視窗(I)", "左右に並べて表示(I)", "창 세로 정렬 보기(I)"],
        "tb.show_desktop" => ["Show the desktop", "显示桌面(S)", "顯示桌面(S)", "デスクトップを表示(S)", "바탕 화면 보기(S)"],
        "tb.task_manager" => ["Start Task Manager", "启动任务管理器(K)", "啟動工作管理員(K)", "タスク マネージャーの起動(K)", "작업 관리자 시작(K)"],
        "tb.lock_taskbar" => ["Lock the taskbar", "锁定任务栏(L)", "鎖定工作列(L)", "タスク バーを固定する(L)", "작업 표시줄 잠금(L)"],
        "tb.small_icons" => ["Use small icons", "使用小图标", "使用小圖示", "小さいアイコンを使う", "작은 아이콘 사용"],
        "tb.auto_hide" => ["Auto-hide the taskbar", "自动隐藏任务栏", "自動隱藏工作列", "タスク バーを自動的に隠す", "작업 표시줄 자동 숨기기"],
        "tb.dock_top" => ["Dock taskbar on Top", "停靠到屏幕顶部", "停駐於螢幕頂端", "タスク バーを上に配置", "작업 표시줄 상단 고정"],
        "tb.dock_bottom" => ["Dock taskbar on Bottom", "停靠到屏幕底部", "停駐於螢幕底端", "タスク バーを下に配置", "작업 표시줄 하단 고정"],
        "tb.combine_cycle" => ["Switch combine mode", "切换按钮合并模式", "切換按鈕合併模式", "結合モードを切替", "단추 하나로 합치기 전환"],
        "tb.properties" => ["Properties", "属性(R)", "內容(R)", "プロパティ(R)", "속성(R)"],
        "jump.pinned" => ["Pinned", "已固定", "已釘選", "ピン留め済み", "고정됨"],
        "jump.recent" => ["Recent", "最近使用", "最近項目", "最近使ったもの", "최근 항목"],
        "jump.tasks" => ["Tasks", "任务", "工作", "タスク", "작업"],
        "jump.new_window" => ["Open new window", "打开新窗口", "開啟新視窗", "新しいウィンドウを開く", "새 창 열기"],
        "jump.pin" => ["Pin this program to taskbar", "将此程序锁定到任务栏", "將此程式釘選到工作列", "タスク バーにこのプログラムを表示する", "이 프로그램을 작업 표시줄에 고정"],
        "jump.unpin" => ["Unpin this program from taskbar", "将此程序从任务栏解锁", "從工作列取消釘選此程式", "タスク バーからこのプログラムの表示を取り消す", "작업 표시줄에서 이 프로그램 제거"],
        "jump.close_window" => ["Close window", "关闭窗口", "關閉視窗", "ウィンドウを閉じる", "창 닫기"],
        "jump.close_all" => ["Close all windows", "关闭所有窗口", "關閉所有視窗", "すべてのウィンドウを閉じる", "모든 창 닫기"],
        "switcher.desktop" => ["Desktop", "桌面", "桌面", "デスクトップ", "바탕 화면"],
        "winp.title" => ["Project", "投影", "投影", "プロジェクターに接続", "프로젝트"],
        "winp.computer_only" => ["Computer only", "仅计算机", "僅電腦", "コンピューターのみ", "컴퓨터만"],
        "winp.duplicate" => ["Duplicate", "复制", "同步顯示", "複製", "복제"],
        "winp.extend" => ["Extend", "扩展", "延伸", "拡張", "확장"],
        "winp.projector_only" => ["Projector only", "仅投影仪", "僅投影機", "プロジェクターのみ", "프로젝터만"],
        "flyout.volume.title" => ["Speakers", "扬声器", "喇叭", "スピーカー", "스피커"],
        "flyout.volume.mixer" => ["Mixer", "合成器", "混音程式", "ミキサー", "믹서"],
        "flyout.volume.muted" => ["Muted", "已静音", "已靜音", "ミュート", "음소거됨"],
        "flyout.network.title" => ["Currently connected to:", "当前连接到:", "目前連線至:", "現在の接続先:", "현재 연결됨:"],
        "flyout.network.connected" => ["Internet access", "Internet 访问", "網際網路存取", "インターネット アクセス", "인터넷 액세스"],
        "flyout.network.disconnected" => ["Not connected", "未连接", "未連線", "未接続", "연결되지 않음"],
        "flyout.network.wired" => ["Local Area Connection", "本地连接 (以太网)", "區域連線 (乙太網路)", "ローカル エリア接続", "로컬 영역 연결"],
        "flyout.network.wifi" => ["Wireless Network Connection", "无线网络连接", "無線網路連線", "ワイヤレス ネットワーク接続", "무선 네트워크 연결"],
        "flyout.network.center" => ["Open Network and Sharing Center", "打开网络和共享中心", "開啟網路和共用中心", "ネットワークと共有センターを開く", "네트워크 및 공유 센터 열기"],
        "flyout.network.connect" => ["Connect", "连接", "連線", "接続", "연결"],
        "flyout.network.disconnect" => ["Disconnect", "断开连接", "中斷連線", "切断", "연결 끊기"],
        "flyout.network.password_placeholder" => [
            "Enter security key...",
            "输入网络安全密钥...",
            "輸入網路安全性金鑰...",
            "セキュリティ キーを入力...",
            "보안 키 입력...",
        ],
        "flyout.clock.change_settings" => ["Change date and time settings...", "更改日期和时间设置...", "變更日期和時間設定...", "日付と時刻の設定の変更...", "날짜 및 시간 설정 변경..."],
        "flyout.power.title" => ["Power & Action Center", "电源与操作中心", "電源與重要訊息中心", "電源とアクション センター", "전원 및 관리 센터"],
        "flyout.power.ac" => ["Plugged in (AC Power)", "已接通交流电源", "已接上交流電源", "電源に接続", "전원 연결됨"],
        "flyout.power.battery" => ["On battery", "使用电池", "使用電池", "バッテリー駆動", "배터리 사용 중"],
        "flyout.power.balanced" => ["Balanced (recommended)", "平衡 (推荐)", "平衡 (建議)", "バランス (推奨)", "균형 조정 (권장)"],
        "flyout.power.performance" => ["High performance", "高性能", "高效能", "高パフォーマンス", "고성능"],
        "flyout.power.saver" => ["Power saver", "节能", "省電", "省電力", "절전"],
        "flyout.power.notifications" => ["Recent notifications", "近期通知", "最近通知", "最近の通知", "최근 알림"],
        "flyout.power.no_notifications" => ["No new notifications", "没有新通知", "沒有新通知", "新しい通知はありません", "새 알림 없음"],
        "flyout.power.clear_all" => ["Clear all", "全部清除", "全部清除", "すべてクリア", "모두 지우기"],
        "flyout.power.open_center" => ["Open Action Center", "打开操作中心", "開啟重要訊息中心", "アクション センターを開く", "관리 센터 열기"],
        "flyout.tray.overflow_title" => ["Notification Area Icons", "通知区域图标 (SNI)", "通知區域圖示 (SNI)", "通知領域アイコン (SNI)", "알림 영역 아이콘 (SNI)"],
        "flyout.tray.empty" => ["No hidden tray icons", "无隐藏托盘图标", "沒有隱藏的系統匣圖示", "非表示のアイコンはありません", "숨겨진 아이콘 없음"],
        "lock.locked_title" => ["Session Locked", "会话已锁定", "工作階段已鎖定", "セッションはロックされています", "세션이 잠겼습니다"],
        "lock.locked_hint" => ["Waiting for ext-session-lock-v1 client...", "等待锁屏客户端 (ext-session-lock-v1)...", "正在等待鎖定畫面用戶端 (ext-session-lock-v1)...", "ロック画面クライアントを待機中...", "잠금 화면 클라이언트 대기 중..."],
        "sysmenu.restore" => ["Restore", "还原(R)", "還原(R)", "元のサイズに戻す(R)", "이전 크기로(R)"],
        "sysmenu.move" => ["Move", "移动(M)", "移動(M)", "移動(M)", "이동(M)"],
        "sysmenu.size" => ["Size", "大小(S)", "大小(S)", "サイズ変更(S)", "크기(S)"],
        "sysmenu.minimize" => ["Minimize", "最小化(N)", "最小化(N)", "最小化(N)", "최소화(N)"],
        "sysmenu.maximize" => ["Maximize", "最大化(X)", "最大化(X)", "最大化(X)", "최대화(X)"],
        "sysmenu.close" => ["Close", "关闭(C)", "關閉(C)", "閉じる(C)", "닫기(C)"],
        "start.jumplist.pinned" => ["Pinned", "已固定", "已釘選", "ピン留め済み", "고정됨"],
        "start.jumplist.recent" => ["Recent", "最近使用", "最近使用", "最近使ったもの", "최근 항목"],
        "start.jumplist.tasks" => ["Tasks", "任务", "工作", "タスク", "작업"],
        "start.jumplist.new_window" => ["Open new window", "打开新窗口", "開啟新視窗", "新しいウィンドウを開く", "새 창 열기"],
        "start.search.programs_group" => ["Programs", "程序", "程式", "プログラム", "프로그램"],
        "start.search.control_panel_group" => ["Control Panel", "控制面板", "控制台", "コントロール パネル", "제어판"],
        "start.search.files_group" => ["Files", "文件", "檔案", "ファイル", "파일"],
        "ctx.view_large" => ["Large icons", "大图标", "大圖示", "大アイコン", "큰 아이콘"],
        "ctx.view_medium" => ["Medium icons", "中等图标", "中圖示", "中アイコン", "보통 아이콘"],
        "ctx.view_small" => ["Small icons", "小图标", "小圖示", "小アイコン", "작은 아이콘"],
        "ctx.auto_arrange" => ["Auto arrange icons", "自动排列图标", "自動排列圖示", "アイコンの自動整列", "아이콘 자동 정렬"],
        "ctx.align_to_grid" => ["Align icons to grid", "将图标与网格对齐", "將圖示對齊格線", "アイコンを等間隔に整列", "아이콘을 그리드에 맞춤"],
        "ctx.sort_name" => ["Sort by Name", "按名称排序", "依名稱排序", "名前で並べ替え", "이름순 정렬"],
        "ctx.sort_type" => ["Sort by Type", "按项目类型排序", "依項目類型排序", "種類で並べ替え", "유형순 정렬"],
        "ctx.paste" => ["Paste", "粘贴(P)", "貼上(P)", "貼り付け(P)", "붙여넣기(P)"],
        "ctx.new_folder" => ["New Folder", "新建文件夹", "新增資料夾", "新しいフォルダー", "새 폴더"],
        "ctx.new_text_doc" => ["New Text Document", "新建文本文档", "新增文字文件", "新しいテキスト ドキュメント", "새 텍스트 문서"],
        "ctx.empty_recycle_bin" => ["Empty Recycle Bin", "清空回收站(B)", "清理資源回收筒(B)", "ごみ箱を空にする(B)", "휴지통 비우기(B)"],
        "ctx.gadgets" => ["Gadgets", "小工具", "小工具", "ガジェット", "가젯"],
        "ctx.icon.open" => ["Open", "打开(O)", "開啟(O)", "開く(O)", "열기(O)"],
        "ctx.icon.cut" => ["Cut", "剪切(T)", "剪下(T)", "切り取り(T)", "잘라내기(T)"],
        "ctx.icon.copy" => ["Copy", "复制(C)", "複製(C)", "コピー(C)", "복사(C)"],
        "ctx.icon.delete" => ["Delete", "删除(D)", "刪除(D)", "削除(D)", "삭제(D)"],
        "ctx.icon.rename" => ["Rename", "重命名(M)", "重新命名(M)", "名前の変更(M)", "이름 바꾸기(M)"],
        "ctx.icon.properties" => ["Properties", "属性(R)", "內容(R)", "プロパティ(R)", "속성(R)"],
        "desktop.new_folder_default" => ["New folder", "新建文件夹", "新增資料夾", "新しいフォルダー", "새 폴더"],
        "desktop.new_text_doc_default" => ["New Text Document.txt", "新建文本文档.txt", "新增文字文件.txt", "新しいテキスト ドキュメント.txt", "새 텍스트 문서.txt"],
        _ => ["", "", "", "", ""],
    };
    row[idx]
}

/// Weekday short labels (Sun..Sat) for the Win7 Calendar flyout.
pub fn weekdays_short(lang: Lang) -> [&'static str; 7] {
    match lang {
        Lang::En => ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"],
        Lang::ZhCn => ["日", "一", "二", "三", "四", "五", "六"],
        Lang::ZhTw => ["日", "一", "二", "三", "四", "五", "六"],
        Lang::Ja => ["日", "月", "火", "水", "木", "金", "土"],
        Lang::Ko => ["일", "월", "화", "수", "목", "금", "토"],
    }
}

/// Localized month/year header string for Win7 Calendar flyout.
pub fn format_year_month(lang: Lang, year: i32, month: u32) -> String {
    match lang {
        Lang::En => {
            const EN_MONTHS: [&str; 12] = [
                "January", "February", "March", "April", "May", "June",
                "July", "August", "September", "October", "November", "December",
            ];
            let m = EN_MONTHS.get(month.saturating_sub(1) as usize).copied().unwrap_or("January");
            format!("{m} {year}")
        }
        Lang::ZhCn | Lang::ZhTw | Lang::Ja => format!("{year}年{month}月"),
        Lang::Ko => format!("{year}년 {month}월"),
    }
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
            assert_eq!(weekdays_short(lang).len(), 7);
            assert!(!format_year_month(lang, 2026, 12).is_empty());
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
