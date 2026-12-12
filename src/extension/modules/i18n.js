// Aero7 Glass - Shared Localization Engine (prefs.js + GNOME Shell runtime)
// Supports: Auto (Follow System), English, 简体中文, 繁體中文（台灣）, 日本語, 한국어
// Pure GLib-only imports so both GTK4 Preferences and GNOME Shell modules share one source of truth.

import GLib from 'gi://GLib';

export const LANGUAGE_CODES = ['auto', 'en', 'zh-CN', 'zh-TW', 'ja', 'ko'];

export const NATIVE_LANGUAGE_NAMES = {
    'en': 'English',
    'zh-CN': '简体中文',
    'zh-TW': '繁體中文（台灣）',
    'ja': '日本語',
    'ko': '한국어',
};

const TRANSLATIONS = {
    'en': {
        'lang.auto': 'Follow System',

        // === Preferences Management Plugin ===
        'prefs.windowTitle': 'Aero7 Glass Settings',
        'prefs.pageTitle': 'Aero7 Glass',
        'prefs.langGroupTitle': 'Language Settings',
        'prefs.langGroupDesc': 'Independently switch the management plugin UI language and the Aero7 desktop theme UI language (changes take effect immediately).',
        'prefs.pluginLangTitle': 'Management Plugin Language',
        'prefs.pluginLangSub': 'Display language for this Aero7 Glass preferences window',
        'prefs.themeLangTitle': 'Theme Interface Language',
        'prefs.themeLangSub': 'Display language for Start Menu, Taskbar Jump Lists, Calendar, Glass Controls, and Flip 3D',

        'prefs.materialGroupTitle': 'Aero Glass Colorization & Shell Shader',
        'prefs.materialGroupDesc': 'Configure real-time Shell frosted blur, colorization tint, and GLSL diagonal reflections.',
        'prefs.presetTitle': 'Glass Colorization Preset',
        'prefs.presetSub': 'Applies simultaneously to Superbar, Start Menu, Previews, and Window Titlebars',
        'prefs.hexTitle': 'Custom Glass Hex (#RRGGBB)',
        'prefs.blurTitle': 'Shell Background Blur Radius',
        'prefs.opacityTitle': 'Shell Glass Tint Opacity',
        'prefs.streakTitle': 'Diagonal Specular Reflection Intensity',
        'prefs.heightTitle': 'Superbar Height (px)',

        'prefs.winGroupTitle': 'Window Titlebar Real-Time Frosted Blur & Parallax (Phase 2)',
        'prefs.winGroupDesc': 'Headerbar-scoped Mutter Gaussian blur with screen-space diagonal reflections when dragging windows.',
        'prefs.winToggleTitle': 'Enable Window Titlebar Real-Time Glass',
        'prefs.winToggleSub': 'Attach frosted blur & screen-space parallax reflection behind translucent headerbars',
        'prefs.modeTitle': 'Window Matching Mode',
        'prefs.modeSub': 'gtk-auto targets GTK/GNOME windows cleanly without third-party artifacts',
        'prefs.modeGtkAuto': 'GTK / GNOME Apps (Recommended)',
        'prefs.modeAll': 'All Normal Windows',
        'prefs.modeOff': 'Disabled',
        'prefs.winBlurTitle': 'Window Headerbar Blur Radius',
        'prefs.winOpTitle': 'Window Headerbar Glass Opacity',

        'prefs.fxGroupTitle': 'Dynamic Aero7 Desktop Effects',
        'prefs.fxFlip3dTitle': 'Flip 3D Cascading Switcher (Super+Tab)',
        'prefs.fxFlip3dSub': '3D Y-axis tilted live window flip cascade',
        'prefs.fxHotTrackTitle': 'Taskbar Hot-Track Color Glow',
        'prefs.fxHotTrackSub': 'Cursor-tracking radial glow tinted by each app icon',
        'prefs.fxPeekTitle': 'Aero Peek & Live Thumbnails',
        'prefs.fxPeekSub': 'Live Clutter.Clone previews on hover and Show Desktop wireframes',
        'prefs.fxShakeTitle': 'Aero Shake',
        'prefs.fxShakeSub': 'Shake a window horizontally to minimize/restore background windows',
        'prefs.fxSnapTitle': 'Aero Snap Glass Ripple',
        'prefs.fxSnapSub': 'Translucent glass tiling preview with ripple pulse',
        'prefs.fxAnimTitle': 'Subtle Aero Window Open Animation',
        'prefs.fxAnimSub': 'Smooth scale-fade entrance for new windows',
        'prefs.fxLockTitle': 'Crisp Glass Lock Screen',
        'prefs.fxLockSub': 'Soften lock screen blur and apply Aero glass styling',
        'prefs.fxSkipOvTitle': 'Skip Login Overview',
        'prefs.fxSkipOvSub': 'Boot straight onto the clean Aero7 desktop without Activities preview',
        'prefs.fxHideDashTitle': 'Hide Stock GNOME Dock',
        'prefs.fxHideDashSub': 'Hide the redundant GNOME Dash dock inside Overview',
        'prefs.fxSuperStartTitle': 'Windows (Super) Key Opens Start Menu',
        'prefs.fxSuperStartSub': 'Tap Super key to open/close Aero7 Start Menu instead of Activities',

        // === Color Presets ===
        'color.sky': 'Sky',
        'color.frost': 'Frost',
        'color.twilight': 'Twilight',
        'color.leaf': 'Leaf',
        'color.ruby': 'Ruby',
        'color.graphite': 'Graphite',

        // === Start Menu ===
        'start.allPrograms': '▸  All Programs',
        'start.back': '◂  Back',
        'start.searchHint': 'Search programs and files...',
        'start.noMatch': 'No matching programs found',
        'start.documents': 'Documents',
        'start.pictures': 'Pictures',
        'start.music': 'Music',
        'start.downloads': 'Downloads',
        'start.computer': 'Computer',
        'start.network': 'Network',
        'start.controlPanel': 'Control Panel',
        'start.commandPrompt': 'Command Prompt',
        'start.aeroSettings': 'Aero7 Settings',
        'start.shutdown': 'Shut down',
        'start.switchUser': 'Switch user',
        'start.lock': 'Lock',
        'start.logoff': 'Log off',
        'start.restart': 'Restart',
        'start.sleep': 'Sleep',
        'start.appFallback': 'Application',

        // === Taskbar Jump Lists & Tray Flyouts ===
        'taskbar.openWindows': 'Open Windows',
        'taskbar.openApp': 'Open {app}',
        'taskbar.pin': 'Pin to taskbar',
        'taskbar.unpin': 'Unpin from taskbar',
        'taskbar.closeWindow': 'Close window',
        'taskbar.closeAll': 'Close all windows',
        'taskbar.glassColorization': 'Aero Glass Colorization',
        'taskbar.winBlurStatus': 'Window Blur & Parallax: {state}',
        'taskbar.on': 'ON',
        'taskbar.off': 'OFF',
        'taskbar.systemSettings': 'System Settings',
        'taskbar.aeroPrefs': 'Aero Prefs',
        'taskbar.startTaskMgr': 'Start Task Manager',
        'taskbar.showDesktop': 'Show the desktop',

        // === Flip 3D ===
        'flip3d.windowFallback': 'Window',
        'flip3d.hint': 'Tab / Scroll to flip  •  Enter or Click to select  •  Esc to cancel',

        // === Calendar ===
        'cal.months': [
            'January', 'February', 'March', 'April', 'May', 'June',
            'July', 'August', 'September', 'October', 'November', 'December',
        ],
        'cal.dowShort': ['Su', 'Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa'],
        'cal.dowFull': ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'],

        // === Desktop Icons & Context Menu ===
        'prefs.deskGroupTitle': 'Draggable Desktop Icons (Windows 7 Grid)',
        'prefs.deskGroupDesc': 'Native Aero7 desktop icon canvas with free drag-and-drop positioning, grid snapping, marquee selection, and classic right-click menu.',
        'prefs.deskEnableTitle': 'Show Aero7 Desktop Icons',
        'prefs.deskEnableSub': 'Display draggable Windows 7 icons on the desktop wallpaper',
        'prefs.deskSizeTitle': 'Desktop Icon Size',
        'prefs.deskSizeSub': 'Switch between Small (32px), Medium (48px), and Large (64px) icons',
        'prefs.deskAlignTitle': 'Align Icons to Grid',
        'prefs.deskAlignSub': 'Snap dragged icons neatly to invisible Windows 7 grid slots',
        'prefs.deskAutoTitle': 'Auto Arrange Icons',
        'prefs.deskAutoSub': 'Automatically pack icons top-to-bottom down each column',
        'prefs.cursorGroupTitle': 'Mouse Pointer & Cursor Size',
        'prefs.cursorGroupDesc': 'Adjust system mouse cursor size in real time (synced with GNOME Interface settings) or restore the Aero7 Windows Default (Large) cursor theme.',
        'prefs.cursorSizeTitle': 'Cursor Size Preset',
        'prefs.cursorSizeSub': 'Matches Aero7 multi-resolution native XCursor bitmaps (takes effect immediately)',
        'prefs.cursorSize24': '24 px (Compact)',
        'prefs.cursorSize32': '32 px (Default · Windows Large 1:1)',
        'prefs.cursorSize48': '48 px (Medium-Large)',
        'prefs.cursorSize64': '64 px (Large)',
        'prefs.cursorSize96': '96 px (Extra Large)',
        'prefs.cursorSize128': '128 px (Ultra Large)',
        'prefs.cursorRestoreTitle': 'Restore Aero7 Default Cursors',
        'prefs.cursorRestoreSub': 'Current: {theme} ({size} px) — resets to Aero7-Cursors at 32 px',
        'prefs.cursorRestoreBtn': 'Restore Default',
        'prefs.cursorRestoredToast': 'Restored Aero7 default cursors (Aero7-Cursors · 32 px)',
        'desktop.computer': 'Computer',
        'desktop.home': 'User Files',
        'desktop.trash': 'Recycle Bin',
        'desktop.controlPanel': 'Control Panel',
        'desktop.view': 'View',
        'desktop.largeIcons': 'Large icons',
        'desktop.mediumIcons': 'Medium icons',
        'desktop.smallIcons': 'Small icons',
        'desktop.autoArrange': 'Auto arrange icons',
        'desktop.alignGrid': 'Align icons to grid',
        'desktop.showIcons': 'Show desktop icons',
        'desktop.sortBy': 'Sort by',
        'desktop.sortName': 'Name',
        'desktop.sortSize': 'Size',
        'desktop.sortType': 'Item type',
        'desktop.sortDate': 'Date modified',
        'desktop.refresh': 'Refresh',
        'desktop.new': 'New',
        'desktop.newFolder': 'Folder',
        'desktop.newTextDoc': 'Text Document',
        'desktop.newFolderDefault': 'New folder',
        'desktop.newTextDefault': 'New Text Document.txt',
        'desktop.gadgets': 'Gadgets',
        'desktop.personalize': 'Personalize',
        'desktop.aeroSettings': 'Aero7 Settings',
        'desktop.open': 'Open',
        'desktop.openLocation': 'Open folder in Explorer',
        'desktop.rename': 'Rename',
        'desktop.delete': 'Delete',
        'desktop.emptyTrash': 'Empty Recycle Bin',
        'desktop.properties': 'Properties',
        'desktop.renameTitle': 'Rename Item',
        'desktop.ok': 'OK',
        'desktop.cancel': 'Cancel',
    },

    'zh-CN': {
        'lang.auto': '跟随系统',

        // === Preferences Management Plugin ===
        'prefs.windowTitle': 'Aero7 Glass 主题管理',
        'prefs.pageTitle': 'Aero7 Glass',
        'prefs.langGroupTitle': '语言设置',
        'prefs.langGroupDesc': '可分别切换管理插件界面语言与 Aero7 桌面主题界面语言，修改后立即生效。',
        'prefs.pluginLangTitle': '插件界面语言',
        'prefs.pluginLangSub': '切换当前 Aero7 Glass 管理设置窗口的显示语言',
        'prefs.themeLangTitle': '主题界面语言',
        'prefs.themeLangSub': '切换开始菜单、任务栏跳转列表、日历时钟、玻璃控制面板与 Flip 3D 的显示语言',

        'prefs.materialGroupTitle': 'Aero 玻璃着色与 Shell 着色器',
        'prefs.materialGroupDesc': '配置实时 Shell 毛玻璃模糊、窗口玻璃着色以及 GLSL 斜纹反光效果。',
        'prefs.presetTitle': '玻璃色彩预设',
        'prefs.presetSub': '同步应用于任务栏、开始菜单、窗口缩略图与窗口标题栏',
        'prefs.hexTitle': '自定义玻璃十六进制色值 (#RRGGBB)',
        'prefs.blurTitle': 'Shell 背景模糊半径',
        'prefs.opacityTitle': 'Shell 玻璃着色不透明度',
        'prefs.streakTitle': '斜向高光反光强度',
        'prefs.heightTitle': '任务栏高度 (px)',

        'prefs.winGroupTitle': '窗口标题栏实时毛玻璃与视差反光（第二阶段）',
        'prefs.winGroupDesc': '在窗口标题栏区域启用 Mutter 实时高斯模糊，拖动窗口时呈现屏幕空间斜纹视差反光。',
        'prefs.winToggleTitle': '启用窗口标题栏实时毛玻璃',
        'prefs.winToggleSub': '在半透明窗口标题栏后方叠加实时模糊与屏幕空间视差反光',
        'prefs.modeTitle': '窗口匹配模式',
        'prefs.modeSub': 'gtk-auto 精准作用于 GTK/GNOME 窗口，避免第三方非标准窗口出现异常',
        'prefs.modeGtkAuto': 'GTK / GNOME 应用（推荐）',
        'prefs.modeAll': '所有普通窗口',
        'prefs.modeOff': '已禁用',
        'prefs.winBlurTitle': '窗口标题栏模糊半径',
        'prefs.winOpTitle': '窗口标题栏玻璃不透明度',

        'prefs.fxGroupTitle': 'Aero7 动态桌面特效',
        'prefs.fxFlip3dTitle': 'Flip 3D 立体层叠切换器 (Super+Tab)',
        'prefs.fxFlip3dSub': 'Y 轴倾斜 3D 实时窗口层叠翻转切换',
        'prefs.fxHotTrackTitle': '任务栏光标追踪色彩光晕',
        'prefs.fxHotTrackSub': '鼠标悬停任务栏按钮时按应用图标主色呈现跟随光晕',
        'prefs.fxPeekTitle': 'Aero Peek 实时缩略图与透视桌面',
        'prefs.fxPeekSub': '悬停任务栏显示实时窗口预览，悬停“显示桌面”呈现玻璃线框',
        'prefs.fxShakeTitle': 'Aero Shake 晃动最小化',
        'prefs.fxShakeSub': '水平快速晃动当前窗口以最小化或还原其他后台窗口',
        'prefs.fxSnapTitle': 'Aero Snap 贴边分屏水波纹',
        'prefs.fxSnapSub': '窗口拖动至屏幕边缘时显示半透明玻璃分屏预览',
        'prefs.fxAnimTitle': 'Aero 窗口打开柔滑动画',
        'prefs.fxAnimSub': '新打开窗口呈现柔和的缩放淡入效果',
        'prefs.fxLockTitle': '清透玻璃锁屏样式',
        'prefs.fxLockSub': '柔和锁屏模糊并应用 Aero7 玻璃视觉风格',
        'prefs.fxSkipOvTitle': '登录后直接进入桌面',
        'prefs.fxSkipOvSub': '跳过 GNOME 登录后的多窗口概览，直接显示 Windows 7 桌面',
        'prefs.fxHideDashTitle': '隐藏原生 GNOME Dock',
        'prefs.fxHideDashSub': '在概览界面中隐藏多余的原生 GNOME Dash 工具栏',
        'prefs.fxSuperStartTitle': 'Windows (Super) 键打开开始菜单',
        'prefs.fxSuperStartSub': '轻按 Windows 键打开或关闭左下角 Aero7 开始菜单，而非进入概览',

        // === Color Presets ===
        'color.sky': '天空蓝',
        'color.frost': '冰霜白',
        'color.twilight': '暮光紫',
        'color.leaf': '绿叶青',
        'color.ruby': '宝石红',
        'color.graphite': '石墨灰',

        // === Start Menu ===
        'start.allPrograms': '▸  所有程序',
        'start.back': '◂  返回',
        'start.searchHint': '搜索程序和文件...',
        'start.noMatch': '未找到匹配的程序',
        'start.documents': '文档',
        'start.pictures': '图片',
        'start.music': '音乐',
        'start.downloads': '下载',
        'start.computer': '计算机',
        'start.network': '网络',
        'start.controlPanel': '控制面板',
        'start.commandPrompt': '命令提示符',
        'start.aeroSettings': 'Aero7 主题设置',
        'start.shutdown': '关机',
        'start.switchUser': '切换用户',
        'start.lock': '锁定',
        'start.logoff': '注销',
        'start.restart': '重新启动',
        'start.sleep': '睡眠',
        'start.appFallback': '应用程序',

        // === Taskbar Jump Lists & Tray Flyouts ===
        'taskbar.openWindows': '已打开窗口',
        'taskbar.openApp': '打开 {app}',
        'taskbar.pin': '将此程序锁定到任务栏',
        'taskbar.unpin': '将此程序从任务栏解锁',
        'taskbar.closeWindow': '关闭窗口',
        'taskbar.closeAll': '关闭所有窗口',
        'taskbar.glassColorization': 'Aero 玻璃窗口颜色',
        'taskbar.winBlurStatus': '窗口模糊与视差反光：{state}',
        'taskbar.on': '开启',
        'taskbar.off': '关闭',
        'taskbar.systemSettings': '系统设置',
        'taskbar.aeroPrefs': '主题设置',
        'taskbar.startTaskMgr': '启动任务管理器',
        'taskbar.showDesktop': '显示桌面',

        // === Flip 3D ===
        'flip3d.windowFallback': '窗口',
        'flip3d.hint': 'Tab / 滚轮切换  •  Enter 或单击选择  •  Esc 取消',

        // === Calendar ===
        'cal.months': ['1月', '2月', '3月', '4月', '5月', '6月', '7月', '8月', '9月', '10月', '11月', '12月'],
        'cal.dowShort': ['日', '一', '二', '三', '四', '五', '六'],
        'cal.dowFull': ['星期日', '星期一', '星期二', '星期三', '星期四', '星期五', '星期六'],

        // === Desktop Icons & Context Menu ===
        'prefs.deskGroupTitle': '可拖动桌面图标（Windows 7 网格）',
        'prefs.deskGroupDesc': '原生 Aero7 桌面图标画布，支持自由拖动定位、网格对齐、框选多选与经典右键菜单。',
        'prefs.deskEnableTitle': '显示 Aero7 桌面图标',
        'prefs.deskEnableSub': '在桌面上显示可自由拖动排列的 Windows 7 风格图标',
        'prefs.deskSizeTitle': '桌面图标尺寸',
        'prefs.deskSizeSub': '在小图标 (32px)、中等图标 (48px) 与大图标 (64px) 之间切换',
        'prefs.deskAlignTitle': '将图标与网格对齐',
        'prefs.deskAlignSub': '拖动图标释放后自动吸附到整齐的隐形网格槽位',
        'prefs.deskAutoTitle': '自动排列图标',
        'prefs.deskAutoSub': '开启后按列从上到下紧凑自动排列，关闭则可拖放到桌面任意位置',
        'prefs.cursorGroupTitle': '鼠标指针与尺寸',
        'prefs.cursorGroupDesc': '实时调节系统鼠标指针尺寸（与 GNOME 系统设置双向同步），或一键恢复 Aero7 Windows 默认(大) 指针主题。',
        'prefs.cursorSizeTitle': '鼠标指针尺寸',
        'prefs.cursorSizeSub': '匹配 Aero7 多分辨率原生 XCursor 位图档位，选择后立即生效',
        'prefs.cursorSize24': '24 px（紧凑）',
        'prefs.cursorSize32': '32 px（默认 · Windows 大号 1:1）',
        'prefs.cursorSize48': '48 px（中大）',
        'prefs.cursorSize64': '64 px（大）',
        'prefs.cursorSize96': '96 px（特大）',
        'prefs.cursorSize128': '128 px（超大）',
        'prefs.cursorRestoreTitle': '一键恢复 Aero7 默认指针',
        'prefs.cursorRestoreSub': '当前：{theme}（{size} px）— 点击恢复为 Aero7-Cursors · 32 px',
        'prefs.cursorRestoreBtn': '恢复默认指针',
        'prefs.cursorRestoredToast': '已恢复 Aero7 默认指针（Aero7-Cursors · 32 px）',
        'desktop.computer': '计算机',
        'desktop.home': '主文件夹',
        'desktop.trash': '回收站',
        'desktop.controlPanel': '控制面板',
        'desktop.view': '查看',
        'desktop.largeIcons': '大图标',
        'desktop.mediumIcons': '中等图标',
        'desktop.smallIcons': '小图标',
        'desktop.autoArrange': '自动排列图标',
        'desktop.alignGrid': '将图标与网格对齐',
        'desktop.showIcons': '显示桌面图标',
        'desktop.sortBy': '排序方式',
        'desktop.sortName': '名称',
        'desktop.sortSize': '大小',
        'desktop.sortType': '项目类型',
        'desktop.sortDate': '修改日期',
        'desktop.refresh': '刷新',
        'desktop.new': '新建',
        'desktop.newFolder': '文件夹',
        'desktop.newTextDoc': '文本文档',
        'desktop.newFolderDefault': '新建文件夹',
        'desktop.newTextDefault': '新建文本文档.txt',
        'desktop.gadgets': '小工具',
        'desktop.personalize': '个性化',
        'desktop.aeroSettings': 'Aero7 主题设置',
        'desktop.open': '打开',
        'desktop.openLocation': '在资源管理器中打开',
        'desktop.rename': '重命名',
        'desktop.delete': '删除',
        'desktop.emptyTrash': '清空回收站',
        'desktop.properties': '属性',
        'desktop.renameTitle': '重命名项目',
        'desktop.ok': '确定',
        'desktop.cancel': '取消',
    },

    'zh-TW': {
        'lang.auto': '跟隨系統',

        // === Preferences Management Plugin ===
        'prefs.windowTitle': 'Aero7 Glass 主題管理',
        'prefs.pageTitle': 'Aero7 Glass',
        'prefs.langGroupTitle': '語言設定',
        'prefs.langGroupDesc': '可分別切換管理外掛程式介面語言與 Aero7 桌面主題介面語言，變更後立即生效。',
        'prefs.pluginLangTitle': '外掛程式介面語言',
        'prefs.pluginLangSub': '切換目前 Aero7 Glass 管理設定視窗的顯示語言',
        'prefs.themeLangTitle': '主題介面語言',
        'prefs.themeLangSub': '切換開始功能表、工作列跳躍清單、行事曆時鐘、玻璃控制面板與 Flip 3D 的顯示語言',

        'prefs.materialGroupTitle': 'Aero 玻璃色彩與 Shell 著色器',
        'prefs.materialGroupDesc': '設定即時 Shell 毛玻璃模糊、視窗玻璃色彩以及 GLSL 斜紋反光效果。',
        'prefs.presetTitle': '玻璃色彩預設',
        'prefs.presetSub': '同步套用至工作列、開始功能表、視窗預覽與視窗標題列',
        'prefs.hexTitle': '自訂玻璃十六進位色碼 (#RRGGBB)',
        'prefs.blurTitle': 'Shell 背景模糊半徑',
        'prefs.opacityTitle': 'Shell 玻璃色彩不透明度',
        'prefs.streakTitle': '斜向高光反光強度',
        'prefs.heightTitle': '工作列高度 (px)',

        'prefs.winGroupTitle': '視窗標題列即時毛玻璃與視差反光（第二階段）',
        'prefs.winGroupDesc': '於視窗標題列區域啟用 Mutter 即時高斯模糊，拖曳視窗時呈現螢幕空間斜紋視差反光。',
        'prefs.winToggleTitle': '啟用視窗標題列即時毛玻璃',
        'prefs.winToggleSub': '於半透明視窗標題列後方疊加即時模糊與螢幕空間視差反光',
        'prefs.modeTitle': '視窗比對模式',
        'prefs.modeSub': 'gtk-auto 精準套用於 GTK/GNOME 視窗，避免第三方非標準視窗顯示異常',
        'prefs.modeGtkAuto': 'GTK / GNOME 應用程式（建議）',
        'prefs.modeAll': '所有一般視窗',
        'prefs.modeOff': '已停用',
        'prefs.winBlurTitle': '視窗標題列模糊半徑',
        'prefs.winOpTitle': '視窗標題列玻璃不透明度',

        'prefs.fxGroupTitle': 'Aero7 動態桌面特效',
        'prefs.fxFlip3dTitle': 'Flip 3D 立體層疊切換器 (Super+Tab)',
        'prefs.fxFlip3dSub': 'Y 軸傾斜 3D 即時視窗層疊翻轉切換',
        'prefs.fxHotTrackTitle': '工作列游標追蹤色彩光暈',
        'prefs.fxHotTrackSub': '滑鼠移至工作列按鈕時依應用程式圖示主色呈現追蹤光暈',
        'prefs.fxPeekTitle': 'Aero Peek 即時縮圖與透視桌面',
        'prefs.fxPeekSub': '懸停工作列顯示即時視窗預覽，懸停「顯示桌面」呈現玻璃線框',
        'prefs.fxShakeTitle': 'Aero Shake 搖動最小化',
        'prefs.fxShakeSub': '水平快速搖動目前視窗以最小化或還原其他背景視窗',
        'prefs.fxSnapTitle': 'Aero Snap 貼齊視窗水波紋',
        'prefs.fxSnapSub': '拖曳視窗至螢幕邊緣時顯示半透明玻璃貼齊預覽',
        'prefs.fxAnimTitle': 'Aero 視窗開啟柔滑動畫',
        'prefs.fxAnimSub': '新開啟的視窗呈現柔和的縮放淡入動畫',
        'prefs.fxLockTitle': '清透玻璃鎖定畫面樣式',
        'prefs.fxLockSub': '柔和鎖定畫面模糊並套用 Aero7 玻璃視覺風格',
        'prefs.fxSkipOvTitle': '登入後直接進入桌面',
        'prefs.fxSkipOvSub': '略過 GNOME 登入後的活動概覽，直接進入 Windows 7 桌面',
        'prefs.fxHideDashTitle': '隱藏原生 GNOME Dock',
        'prefs.fxHideDashSub': '在概覽畫面中隱藏多餘的原生 GNOME Dash 工具列',
        'prefs.fxSuperStartTitle': 'Windows (Super) 鍵開啟開始功能表',
        'prefs.fxSuperStartSub': '輕按 Windows 鍵開啟或關閉左下角 Aero7 開始功能表，而非開啟概覽',

        // === Color Presets ===
        'color.sky': '天空藍',
        'color.frost': '冰霜白',
        'color.twilight': '暮光紫',
        'color.leaf': '綠葉青',
        'color.ruby': '寶石紅',
        'color.graphite': '石墨灰',

        // === Start Menu ===
        'start.allPrograms': '▸  所有程式',
        'start.back': '◂  返回',
        'start.searchHint': '搜尋程式及檔案...',
        'start.noMatch': '找不到相符的程式',
        'start.documents': '文件',
        'start.pictures': '圖片',
        'start.music': '音樂',
        'start.downloads': '下載',
        'start.computer': '電腦',
        'start.network': '網路',
        'start.controlPanel': '控制台',
        'start.commandPrompt': '命令提示字元',
        'start.aeroSettings': 'Aero7 主題設定',
        'start.shutdown': '關機',
        'start.switchUser': '切換使用者',
        'start.lock': '鎖定',
        'start.logoff': '登出',
        'start.restart': '重新啟動',
        'start.sleep': '睡眠',
        'start.appFallback': '應用程式',

        // === Taskbar Jump Lists & Tray Flyouts ===
        'taskbar.openWindows': '已開啟的視窗',
        'taskbar.openApp': '開啟 {app}',
        'taskbar.pin': '將此程式釘選到工作列',
        'taskbar.unpin': '從工作列取消釘選',
        'taskbar.closeWindow': '關閉視窗',
        'taskbar.closeAll': '關閉所有視窗',
        'taskbar.glassColorization': 'Aero 玻璃視窗色彩',
        'taskbar.winBlurStatus': '視窗模糊與視差反光：{state}',
        'taskbar.on': '開啟',
        'taskbar.off': '關閉',
        'taskbar.systemSettings': '系統設定',
        'taskbar.aeroPrefs': '主題設定',
        'taskbar.startTaskMgr': '啟動工作管理員',
        'taskbar.showDesktop': '顯示桌面',

        // === Flip 3D ===
        'flip3d.windowFallback': '視窗',
        'flip3d.hint': 'Tab / 滾輪切換  •  Enter 或按一下選取  •  Esc 取消',

        // === Calendar ===
        'cal.months': ['1月', '2月', '3月', '4月', '5月', '6月', '7月', '8月', '9月', '10月', '11月', '12月'],
        'cal.dowShort': ['日', '一', '二', '三', '四', '五', '六'],
        'cal.dowFull': ['星期日', '星期一', '星期二', '星期三', '星期四', '星期五', '星期六'],

        // === Desktop Icons & Context Menu ===
        'prefs.deskGroupTitle': '可拖曳桌面圖示（Windows 7 格線）',
        'prefs.deskGroupDesc': '原生 Aero7 桌面圖示畫布，支援自由拖曳定位、對齊格線、框選多選與經典右鍵功能表。',
        'prefs.deskEnableTitle': '顯示 Aero7 桌面圖示',
        'prefs.deskEnableSub': '在桌面上顯示可自由拖曳排列的 Windows 7 風格圖示',
        'prefs.deskSizeTitle': '桌面圖示大小',
        'prefs.deskSizeSub': '在小圖示 (32px)、中等圖示 (48px) 與大圖示 (64px) 之間切換',
        'prefs.deskAlignTitle': '將圖示對齊格線',
        'prefs.deskAlignSub': '拖曳圖示放開後自動吸附至整齊的隱形格線位置',
        'prefs.deskAutoTitle': '自動排列圖示',
        'prefs.deskAutoSub': '開啟後由上而下自動緊密排列，關閉則可拖曳至桌面任意位置',
        'prefs.cursorGroupTitle': '滑鼠游標與尺寸',
        'prefs.cursorGroupDesc': '即時調整系統滑鼠游標尺寸（與 GNOME 系統設定雙向同步），或一鍵還原 Aero7 Windows 預設(大) 游標主題。',
        'prefs.cursorSizeTitle': '滑鼠游標尺寸',
        'prefs.cursorSizeSub': '對應 Aero7 多解析度原生 XCursor 點陣檔位，切換後立即生效',
        'prefs.cursorSize24': '24 px（精巧）',
        'prefs.cursorSize32': '32 px（預設 · Windows 大型 1:1）',
        'prefs.cursorSize48': '48 px（中大）',
        'prefs.cursorSize64': '64 px（大）',
        'prefs.cursorSize96': '96 px（特大）',
        'prefs.cursorSize128': '128 px（超大）',
        'prefs.cursorRestoreTitle': '一鍵還原 Aero7 預設游標',
        'prefs.cursorRestoreSub': '目前：{theme}（{size} px）— 點擊還原為 Aero7-Cursors · 32 px',
        'prefs.cursorRestoreBtn': '還原預設游標',
        'prefs.cursorRestoredToast': '已還原 Aero7 預設游標（Aero7-Cursors · 32 px）',
        'desktop.computer': '電腦',
        'desktop.home': '主資料夾',
        'desktop.trash': '資源回收筒',
        'desktop.controlPanel': '控制台',
        'desktop.view': '檢視',
        'desktop.largeIcons': '大圖示',
        'desktop.mediumIcons': '中等圖示',
        'desktop.smallIcons': '小圖示',
        'desktop.autoArrange': '自動排列圖示',
        'desktop.alignGrid': '將圖示對齊格線',
        'desktop.showIcons': '顯示桌面圖示',
        'desktop.sortBy': '排序方式',
        'desktop.sortName': '名稱',
        'desktop.sortSize': '大小',
        'desktop.sortType': '項目類型',
        'desktop.sortDate': '修改日期',
        'desktop.refresh': '重新整理',
        'desktop.new': '新增',
        'desktop.newFolder': '資料夾',
        'desktop.newTextDoc': '文字文件',
        'desktop.newFolderDefault': '新增資料夾',
        'desktop.newTextDefault': '新增文字文件.txt',
        'desktop.gadgets': '小工具',
        'desktop.personalize': '個人化',
        'desktop.aeroSettings': 'Aero7 主題設定',
        'desktop.open': '開啟',
        'desktop.openLocation': '在檔案總管中開啟',
        'desktop.rename': '重新命名',
        'desktop.delete': '刪除',
        'desktop.emptyTrash': '清理資源回收筒',
        'desktop.properties': '內容',
        'desktop.renameTitle': '重新命名項目',
        'desktop.ok': '確定',
        'desktop.cancel': '取消',
    },

    'ja': {
        'lang.auto': 'システム言語',

        // === Preferences Management Plugin ===
        'prefs.windowTitle': 'Aero7 Glass 設定',
        'prefs.pageTitle': 'Aero7 Glass',
        'prefs.langGroupTitle': '言語設定',
        'prefs.langGroupDesc': '管理プラグインの表示言語と Aero7 デスクトップテーマの表示言語を個別に切り替えられます（即時反映）。',
        'prefs.pluginLangTitle': '管理プラグインの言語',
        'prefs.pluginLangSub': 'この Aero7 Glass 設定ウィンドウの表示言語を切り替えます',
        'prefs.themeLangTitle': 'テーマ UI の言語',
        'prefs.themeLangSub': 'スタート メニュー、ジャンプ リスト、カレンダー時計、ガラス設定パネル、Flip 3D の言語を切り替えます',

        'prefs.materialGroupTitle': 'Aero ガラスの色と Shell シェーダー',
        'prefs.materialGroupDesc': 'リアルタイムのすりガラスぼかし、カラーティント、GLSL 斜め反射光を設定します。',
        'prefs.presetTitle': 'ガラス カラー プリセット',
        'prefs.presetSub': 'タスク バー、スタート メニュー、サムネイル、ウィンドウ タイトル バーに一括適用します',
        'prefs.hexTitle': 'カスタム ガラス色 (#RRGGBB)',
        'prefs.blurTitle': 'Shell 背景ぼかし半径',
        'prefs.opacityTitle': 'Shell ガラス着色不透明度',
        'prefs.streakTitle': '斜めスペキュラー反射の強度',
        'prefs.heightTitle': 'タスク バーの高さ (px)',

        'prefs.winGroupTitle': 'ウィンドウ タイトル バーのリアルタイムぼかしと視差反射（第2段階）',
        'prefs.winGroupDesc': 'タイトル バー領域に Mutter ガウスぼかしと画面空間の斜め視差反射を適用します。',
        'prefs.winToggleTitle': 'タイトル バーのリアルタイム ガラスを有効にする',
        'prefs.winToggleSub': '半透明ヘッダー バーの背面にリアルタイムぼかしと視差反射を重ねます',
        'prefs.modeTitle': 'ウィンドウ適用モード',
        'prefs.modeSub': 'gtk-auto は GTK/GNOME ウィンドウのみを対象とし、他アプリの表示崩れを防ぎます',
        'prefs.modeGtkAuto': 'GTK / GNOME アプリ（推奨）',
        'prefs.modeAll': 'すべての通常ウィンドウ',
        'prefs.modeOff': '無効',
        'prefs.winBlurTitle': 'タイトル バーぼかし半径',
        'prefs.winOpTitle': 'タイトル バー ガラス不透明度',

        'prefs.fxGroupTitle': 'Aero7 ダイナミック デスクトップ効果',
        'prefs.fxFlip3dTitle': 'Flip 3D ウィンドウ切り替え (Super+Tab)',
        'prefs.fxFlip3dSub': 'Y 軸に傾いた 3D カスケード ライブ ウィンドウ切り替え',
        'prefs.fxHotTrackTitle': 'タスク バー ホットトラック発光',
        'prefs.fxHotTrackSub': 'カーソル位置に追従してアイコン主色の放射グローを表示します',
        'prefs.fxPeekTitle': 'Aero Peek とライブ サムネイル',
        'prefs.fxPeekSub': 'ホバー時のライブ プレビューと「デスクトップの表示」ガラス ワイヤーフレーム',
        'prefs.fxShakeTitle': 'Aero Shake',
        'prefs.fxShakeSub': 'ウィンドウを左右に振って背面ウィンドウを最小化・復元します',
        'prefs.fxSnapTitle': 'Aero Snap ガラス波紋プレビュー',
        'prefs.fxSnapSub': '画面端にドラッグした際の半透明ガラス タイル表示プレビュー',
        'prefs.fxAnimTitle': 'ウィンドウ表示のなめらかな Aero アニメーション',
        'prefs.fxAnimSub': '新規ウィンドウ表示時の滑らかなズーム フェード効果',
        'prefs.fxLockTitle': 'クリア ガラス ロック画面',
        'prefs.fxLockSub': 'ロック画面のぼかしを整え Aero7 ガラス スタイルを適用します',
        'prefs.fxSkipOvTitle': 'ログイン直後にデスクトップを表示',
        'prefs.fxSkipOvSub': 'ログイン時のアクティビティ概要を省略し Windows 7 デスクトップを直接表示します',
        'prefs.fxHideDashTitle': '標準 GNOME Dock を非表示にする',
        'prefs.fxHideDashSub': 'アクティビティ概要内の重複した GNOME Dash を非表示にします',
        'prefs.fxSuperStartTitle': 'Windows (Super) キーでスタート メニューを開く',
        'prefs.fxSuperStartSub': 'Super キー押下で概要ではなく左下の Aero7 スタート メニューを開閉します',

        // === Color Presets ===
        'color.sky': 'スカイ',
        'color.frost': 'フロスト',
        'color.twilight': 'トワイライト',
        'color.leaf': 'リーフ',
        'color.ruby': 'ルビー',
        'color.graphite': 'グラファイト',

        // === Start Menu ===
        'start.allPrograms': '▸  すべてのプログラム',
        'start.back': '◂  戻る',
        'start.searchHint': 'プログラムとファイルの検索...',
        'start.noMatch': '一致するプログラムが見つかりません',
        'start.documents': 'ドキュメント',
        'start.pictures': 'ピクチャ',
        'start.music': 'ミュージック',
        'start.downloads': 'ダウンロード',
        'start.computer': 'コンピューター',
        'start.network': 'ネットワーク',
        'start.controlPanel': 'コントロール パネル',
        'start.commandPrompt': 'コマンド プロンプト',
        'start.aeroSettings': 'Aero7 設定',
        'start.shutdown': 'シャットダウン',
        'start.switchUser': 'ユーザーの切り替え',
        'start.lock': 'ロック',
        'start.logoff': 'ログオフ',
        'start.restart': '再起動',
        'start.sleep': 'スリープ',
        'start.appFallback': 'アプリケーション',

        // === Taskbar Jump Lists & Tray Flyouts ===
        'taskbar.openWindows': '開いているウィンドウ',
        'taskbar.openApp': '{app} を開く',
        'taskbar.pin': 'タスク バーにピン留めする',
        'taskbar.unpin': 'タスク バーからピン留めを外す',
        'taskbar.closeWindow': 'ウィンドウを閉じる',
        'taskbar.closeAll': 'すべてのウィンドウを閉じる',
        'taskbar.glassColorization': 'Aero ガラスのウィンドウの色',
        'taskbar.winBlurStatus': 'ウィンドウぼかし・視差反射：{state}',
        'taskbar.on': 'オン',
        'taskbar.off': 'オフ',
        'taskbar.systemSettings': 'システム設定',
        'taskbar.aeroPrefs': 'Aero 設定',
        'taskbar.startTaskMgr': 'タスク マネージャーの起動',
        'taskbar.showDesktop': 'デスクトップの表示',

        // === Flip 3D ===
        'flip3d.windowFallback': 'ウィンドウ',
        'flip3d.hint': 'Tab / スクロールで切替  •  Enter またはクリックで選択  •  Esc でキャンセル',

        // === Calendar ===
        'cal.months': ['1月', '2月', '3月', '4月', '5月', '6月', '7月', '8月', '9月', '10月', '11月', '12月'],
        'cal.dowShort': ['日', '月', '火', '水', '木', '金', '土'],
        'cal.dowFull': ['日曜日', '月曜日', '火曜日', '水曜日', '木曜日', '金曜日', '土曜日'],

        // === Desktop Icons & Context Menu ===
        'prefs.deskGroupTitle': 'ドラッグ可能なデスクトップ アイコン (Windows 7)',
        'prefs.deskGroupDesc': '自由なドラッグ配置、等間隔グリッド整列、範囲選択、右クリック メニューを備えた Aero7 デスクトップ アイコン。',
        'prefs.deskEnableTitle': 'Aero7 デスクトップ アイコンを表示',
        'prefs.deskEnableSub': '壁紙上にドラッグ移動可能な Windows 7 スタイルのアイコンを表示します',
        'prefs.deskSizeTitle': 'デスクトップ アイコン サイズ',
        'prefs.deskSizeSub': '小 (32px) / 中 (48px) / 大 (64px) のアイコン サイズを切り替えます',
        'prefs.deskAlignTitle': 'アイコンを等間隔に整列',
        'prefs.deskAlignSub': 'ドラッグ後に見えないグリッド枠へ自動的にスナップします',
        'prefs.deskAutoTitle': 'アイコンの自動整列',
        'prefs.deskAutoSub': 'オンにすると列ごとに自動で詰め、オフにすると自由に配置できます',
        'prefs.cursorGroupTitle': 'マウス ポインターとサイズ',
        'prefs.cursorGroupDesc': 'システムのカーソル サイズをリアルタイムに変更（GNOME 設定と双方向同期）または Aero7 Windows 既定(大) カーソルへ復元します。',
        'prefs.cursorSizeTitle': 'カーソル サイズ プリセット',
        'prefs.cursorSizeSub': 'Aero7 マルチ解像度ネイティブ XCursor に対応し、選択後すぐに反映されます',
        'prefs.cursorSize24': '24 px（コンパクト）',
        'prefs.cursorSize32': '32 px（既定 · Windows 大 1:1）',
        'prefs.cursorSize48': '48 px（中大）',
        'prefs.cursorSize64': '64 px（大）',
        'prefs.cursorSize96': '96 px（特大）',
        'prefs.cursorSize128': '128 px（最大）',
        'prefs.cursorRestoreTitle': 'Aero7 既定カーソルに戻す',
        'prefs.cursorRestoreSub': '現在：{theme}（{size} px）— Aero7-Cursors · 32 px に戻します',
        'prefs.cursorRestoreBtn': '既定に戻す',
        'prefs.cursorRestoredToast': 'Aero7 既定カーソル（Aero7-Cursors · 32 px）に戻しました',
        'desktop.computer': 'コンピューター',
        'desktop.home': 'ホーム',
        'desktop.trash': 'ごみ箱',
        'desktop.controlPanel': 'コントロール パネル',
        'desktop.view': '表示',
        'desktop.largeIcons': '大アイコン',
        'desktop.mediumIcons': '中アイコン',
        'desktop.smallIcons': '小アイコン',
        'desktop.autoArrange': 'アイコンの自動整列',
        'desktop.alignGrid': 'アイコンを等間隔に整列',
        'desktop.showIcons': 'デスクトップ アイコンの表示',
        'desktop.sortBy': '並べ替え',
        'desktop.sortName': '名前',
        'desktop.sortSize': 'サイズ',
        'desktop.sortType': '項目の種類',
        'desktop.sortDate': '更新日時',
        'desktop.refresh': '最新の情報に更新',
        'desktop.new': '新規作成',
        'desktop.newFolder': 'フォルダー',
        'desktop.newTextDoc': 'テキスト ドキュメント',
        'desktop.newFolderDefault': '新しいフォルダー',
        'desktop.newTextDefault': '新しいテキスト ドキュメント.txt',
        'desktop.gadgets': 'ガジェット',
        'desktop.personalize': '個人設定',
        'desktop.aeroSettings': 'Aero7 設定',
        'desktop.open': '開く',
        'desktop.openLocation': 'エクスプローラーで開く',
        'desktop.rename': '名前の変更',
        'desktop.delete': '削除',
        'desktop.emptyTrash': 'ごみ箱を空にする',
        'desktop.properties': 'プロパティ',
        'desktop.renameTitle': '名前の変更',
        'desktop.ok': 'OK',
        'desktop.cancel': 'キャンセル',
    },

    'ko': {
        'lang.auto': '시스템 언어',

        // === Preferences Management Plugin ===
        'prefs.windowTitle': 'Aero7 Glass 설정',
        'prefs.pageTitle': 'Aero7 Glass',
        'prefs.langGroupTitle': '언어 설정',
        'prefs.langGroupDesc': '관리 플러그인 UI 언어와 Aero7 바탕 화면 테마 UI 언어를 각각 독립적으로 전환할 수 있습니다(즉시 적용).',
        'prefs.pluginLangTitle': '관리 플러그인 언어',
        'prefs.pluginLangSub': '현재 Aero7 Glass 설정 창의 표시 언어를 전환합니다',
        'prefs.themeLangTitle': '테마 인터페이스 언어',
        'prefs.themeLangSub': '시작 메뉴, 작업 표시줄 점프 목록, 달력 시계, 유리 제어 패널 및 Flip 3D 언어를 전환합니다',

        'prefs.materialGroupTitle': 'Aero 유리 색 및 Shell 셰이더',
        'prefs.materialGroupDesc': '실시간 Shell 반투명 흐림, 유리 색조 및 GLSL 사선 반사광을 구성합니다.',
        'prefs.presetTitle': '유리 색상 프리셋',
        'prefs.presetSub': '작업 표시줄, 시작 메뉴, 미리 보기 및 창 제목 표시줄에 동시 적용됩니다',
        'prefs.hexTitle': '사용자 지정 유리 색상 코드 (#RRGGBB)',
        'prefs.blurTitle': 'Shell 배경 흐림 반경',
        'prefs.opacityTitle': 'Shell 유리 색조 불투명도',
        'prefs.streakTitle': '사선 광택 반사 강도',
        'prefs.heightTitle': '작업 표시줄 높이 (px)',

        'prefs.winGroupTitle': '창 제목 표시줄 실시간 흐림 및 시차 반사 (2단계)',
        'prefs.winGroupDesc': '제목 표시줄 영역에 Mutter 가우시안 흐림과 창 이동 시 화면 공간 사선 시차 반사를 적용합니다.',
        'prefs.winToggleTitle': '창 제목 표시줄 실시간 유리 효과 사용',
        'prefs.winToggleSub': '반투명 헤더바 뒤에 실시간 흐림 및 화면 공간 시차 반사를 합성합니다',
        'prefs.modeTitle': '창 적용 모드',
        'prefs.modeSub': 'gtk-auto는 GTK/GNOME 창에만 깔끔하게 적용되어 외부 앱의 표시 오류를 방지합니다',
        'prefs.modeGtkAuto': 'GTK / GNOME 앱 (권장)',
        'prefs.modeAll': '모든 일반 창',
        'prefs.modeOff': '사용 안 함',
        'prefs.winBlurTitle': '창 제목 표시줄 흐림 반경',
        'prefs.winOpTitle': '창 제목 표시줄 유리 불투명도',

        'prefs.fxGroupTitle': 'Aero7 동적 바탕 화면 효과',
        'prefs.fxFlip3dTitle': 'Flip 3D 계단식 창 전환기 (Super+Tab)',
        'prefs.fxFlip3dSub': 'Y축으로 기울어진 3D 실시간 창 계단식 전환 효과',
        'prefs.fxHotTrackTitle': '작업 표시줄 핫트랙 색상 광선',
        'prefs.fxHotTrackSub': '마우스 커서를 따라 앱 아이콘 대표 색상의 방사형 광선을 표시합니다',
        'prefs.fxPeekTitle': 'Aero Peek 및 실시간 썸네일',
        'prefs.fxPeekSub': '마우스를 올리면 실시간 미리 보기를 표시하고 바탕 화면 보기 시 유리 와이어프레임을 표시합니다',
        'prefs.fxShakeTitle': 'Aero Shake 흔들어 최소화',
        'prefs.fxShakeSub': '창을 좌우로 흔들어 다른 배경 창을 최소화하거나 복원합니다',
        'prefs.fxSnapTitle': 'Aero Snap 유리 물결 미리 보기',
        'prefs.fxSnapSub': '창을 화면 가장자리로 끌 때 반투명 유리 분할 미리 보기를 표시합니다',
        'prefs.fxAnimTitle': '부드러운 Aero 창 열기 애니메이션',
        'prefs.fxAnimSub': '새 창이 열릴 때 부드러운 확대/페이드 전환을 적용합니다',
        'prefs.fxLockTitle': '선명한 유리 잠금 화면',
        'prefs.fxLockSub': '잠금 화면 흐림을 정돈하고 Aero7 유리 스타일을 적용합니다',
        'prefs.fxSkipOvTitle': '로그인 시 바로 바탕 화면으로 이동',
        'prefs.fxSkipOvSub': '로그인 직후 활동 개요를 건너뛰고 Windows 7 바탕 화면을 바로 표시합니다',
        'prefs.fxHideDashTitle': '기본 GNOME Dock 숨기기',
        'prefs.fxHideDashSub': '개요 화면에서 중복되는 기본 GNOME Dash 도크를 숨깁니다',
        'prefs.fxSuperStartTitle': 'Windows (Super) 키로 시작 메뉴 열기',
        'prefs.fxSuperStartSub': 'Super 키를 누르면 활동 개요 대신 왼쪽 하단 Aero7 시작 메뉴를 열거나 닫습니다',

        // === Color Presets ===
        'color.sky': '하늘',
        'color.frost': '서리',
        'color.twilight': '황혼',
        'color.leaf': '나뭇잎',
        'color.ruby': '루비',
        'color.graphite': '흑연',

        // === Start Menu ===
        'start.allPrograms': '▸  모든 프로그램',
        'start.back': '◂  뒤로',
        'start.searchHint': '프로그램 및 파일 검색...',
        'start.noMatch': '일치하는 프로그램을 찾을 수 없습니다',
        'start.documents': '문서',
        'start.pictures': '사진',
        'start.music': '음악',
        'start.downloads': '다운로드',
        'start.computer': '컴퓨터',
        'start.network': '네트워크',
        'start.controlPanel': '제어판',
        'start.commandPrompt': '명령 프롬프트',
        'start.aeroSettings': 'Aero7 설정',
        'start.shutdown': '시스템 종료',
        'start.switchUser': '사용자 전환',
        'start.lock': '잠금',
        'start.logoff': '로그오프',
        'start.restart': '다시 시작',
        'start.sleep': '절전',
        'start.appFallback': '응용 프로그램',

        // === Taskbar Jump Lists & Tray Flyouts ===
        'taskbar.openWindows': '열린 창',
        'taskbar.openApp': '{app} 열기',
        'taskbar.pin': '작업 표시줄에 고정',
        'taskbar.unpin': '작업 표시줄에서 고정 제거',
        'taskbar.closeWindow': '창 닫기',
        'taskbar.closeAll': '모든 창 닫기',
        'taskbar.glassColorization': 'Aero 유리 창 색',
        'taskbar.winBlurStatus': '창 흐림 및 시차 반사: {state}',
        'taskbar.on': '켜짐',
        'taskbar.off': '꺼짐',
        'taskbar.systemSettings': '시스템 설정',
        'taskbar.aeroPrefs': 'Aero 설정',
        'taskbar.startTaskMgr': '작업 관리자 시작',
        'taskbar.showDesktop': '바탕 화면 보기',

        // === Flip 3D ===
        'flip3d.windowFallback': '창',
        'flip3d.hint': 'Tab / 스크롤로 전환  •  Enter 또는 클릭으로 선택  •  Esc 취소',

        // === Calendar ===
        'cal.months': ['1월', '2월', '3월', '4월', '5월', '6월', '7월', '8월', '9월', '10월', '11월', '12월'],
        'cal.dowShort': ['일', '월', '화', '수', '목', '금', '토'],
        'cal.dowFull': ['일요일', '월요일', '화요일', '수요일', '목요일', '금요일', '토요일'],

        // === Desktop Icons & Context Menu ===
        'prefs.deskGroupTitle': '드래그 가능한 바탕 화면 아이콘 (Windows 7)',
        'prefs.deskGroupDesc': '자유로운 드래그 배치, 그리드 맞춤, 영역 선택 및 클래식 우클릭 메뉴를 지원하는 네이티브 Aero7 바탕 화면 아이콘.',
        'prefs.deskEnableTitle': 'Aero7 바탕 화면 아이콘 표시',
        'prefs.deskEnableSub': '바탕 화면에 자유롭게 드래그할 수 있는 Windows 7 스타일 아이콘을 표시합니다',
        'prefs.deskSizeTitle': '바탕 화면 아이콘 크기',
        'prefs.deskSizeSub': '작은 아이콘 (32px), 보통 아이콘 (48px), 큰 아이콘 (64px) 전환',
        'prefs.deskAlignTitle': '아이콘을 그리드에 맞춤',
        'prefs.deskAlignSub': '드래그 후 보이지 않는 Windows 7 격자 슬롯에 깔끔하게 맞춥니다',
        'prefs.deskAutoTitle': '아이콘 자동 정렬',
        'prefs.deskAutoSub': '켜면 열 단위로 자동 정렬되고, 끄면 바탕 화면 어디에나 자유롭게 배치할 수 있습니다',
        'prefs.cursorGroupTitle': '마우스 포인터 및 커서 크기',
        'prefs.cursorGroupDesc': '시스템 마우스 커서 크기를 실시간으로 조정(GNOME 설정과 양방향 동기화)하거나 Aero7 Windows 기본(크게) 커서 테마로 복원합니다.',
        'prefs.cursorSizeTitle': '커서 크기 프리셋',
        'prefs.cursorSizeSub': 'Aero7 다중 해상도 네이티브 XCursor에 맞춰 즉시 적용됩니다',
        'prefs.cursorSize24': '24 px (작게)',
        'prefs.cursorSize32': '32 px (기본 · Windows 크게 1:1)',
        'prefs.cursorSize48': '48 px (중간 크게)',
        'prefs.cursorSize64': '64 px (크게)',
        'prefs.cursorSize96': '96 px (아주 크게)',
        'prefs.cursorSize128': '128 px (최대)',
        'prefs.cursorRestoreTitle': 'Aero7 기본 커서 복원',
        'prefs.cursorRestoreSub': '현재: {theme} ({size} px) — Aero7-Cursors · 32 px로 복원',
        'prefs.cursorRestoreBtn': '기본값 복원',
        'prefs.cursorRestoredToast': 'Aero7 기본 커서(Aero7-Cursors · 32 px)로 복원했습니다',
        'desktop.computer': '컴퓨터',
        'desktop.home': '홈 폴더',
        'desktop.trash': '휴지통',
        'desktop.controlPanel': '제어판',
        'desktop.view': '보기',
        'desktop.largeIcons': '큰 아이콘',
        'desktop.mediumIcons': '보통 아이콘',
        'desktop.smallIcons': '작은 아이콘',
        'desktop.autoArrange': '아이콘 자동 정렬',
        'desktop.alignGrid': '아이콘을 그리드에 맞춤',
        'desktop.showIcons': '바탕 화면 아이콘 표시',
        'desktop.sortBy': '정렬 기준',
        'desktop.sortName': '이름',
        'desktop.sortSize': '크기',
        'desktop.sortType': '항목 유형',
        'desktop.sortDate': '수정한 날짜',
        'desktop.refresh': '새로 고침',
        'desktop.new': '새로 만들기',
        'desktop.newFolder': '폴더',
        'desktop.newTextDoc': '텍스트 문서',
        'desktop.newFolderDefault': '새 폴더',
        'desktop.newTextDefault': '새 텍스트 문서.txt',
        'desktop.gadgets': '가젯',
        'desktop.personalize': '개인 설정',
        'desktop.aeroSettings': 'Aero7 설정',
        'desktop.open': '열기',
        'desktop.openLocation': '탐색기에서 열기',
        'desktop.rename': '이름 바꾸기',
        'desktop.delete': '삭제',
        'desktop.emptyTrash': '휴지통 비우기',
        'desktop.properties': '속성',
        'desktop.renameTitle': '이름 바꾸기',
        'desktop.ok': '확인',
        'desktop.cancel': '취소',
    },
};

export function detectSystemLanguage() {
    let names = [];
    try {
        names = GLib.get_language_names() || [];
    } catch (_e) {
        names = [];
    }
    for (const raw of names) {
        if (!raw)
            continue;
        const norm = raw.toLowerCase().replace(/_/g, '-');
        if (norm.startsWith('zh-tw') || norm.startsWith('zh-hk') || norm.startsWith('zh-mo') || norm.includes('hant'))
            return 'zh-TW';
        if (norm === 'zh' || norm.startsWith('zh-cn') || norm.startsWith('zh-sg') || norm.includes('hans'))
            return 'zh-CN';
        if (norm === 'ja' || norm.startsWith('ja-'))
            return 'ja';
        if (norm === 'ko' || norm.startsWith('ko-'))
            return 'ko';
        if (norm === 'en' || norm.startsWith('en-'))
            return 'en';
    }
    return 'en';
}

export function resolveLanguage(code) {
    if (!code || code === 'auto')
        return detectSystemLanguage();
    if (Object.prototype.hasOwnProperty.call(TRANSLATIONS, code))
        return code;
    return 'en';
}

export function getPluginLang(settings) {
    try {
        return resolveLanguage(settings.get_string('plugin-language'));
    } catch (_e) {
        return detectSystemLanguage();
    }
}

export function getThemeLang(settings) {
    try {
        return resolveLanguage(settings.get_string('theme-language'));
    } catch (_e) {
        return detectSystemLanguage();
    }
}

export function t(lang, key, vars = null) {
    const dict = TRANSLATIONS[lang] || TRANSLATIONS.en;
    let val = dict[key];
    if (val === undefined)
        val = TRANSLATIONS.en[key];
    if (val === undefined)
        return key;
    if (typeof val === 'string' && vars) {
        for (const [k, v] of Object.entries(vars))
            val = val.replaceAll(`{${k}}`, String(v));
    }
    return val;
}

export function getLanguageLabels(uiLang) {
    return [
        t(uiLang, 'lang.auto'),
        NATIVE_LANGUAGE_NAMES['en'],
        NATIVE_LANGUAGE_NAMES['zh-CN'],
        NATIVE_LANGUAGE_NAMES['zh-TW'],
        NATIVE_LANGUAGE_NAMES['ja'],
        NATIVE_LANGUAGE_NAMES['ko'],
    ];
}

export function formatCalendarHeader(lang, year, month) {
    if (lang === 'zh-CN' || lang === 'zh-TW' || lang === 'ja')
        return `${year}年${month}月`;
    if (lang === 'ko')
        return `${year}년 ${month}월`;
    const months = t('en', 'cal.months');
    return `${months[month - 1]} ${year}`;
}

export function formatTaskbarDate(lang, dt) {
    if (lang === 'ko')
        return dt.format('%Y-%m-%d');
    if (lang === 'en')
        return dt.format('%-m/%-d/%Y');
    return dt.format('%Y/%-m/%-d');
}

export function getWeekdayShortNames(lang) {
    return t(lang, 'cal.dowShort');
}

export function getWeekdayFullName(lang, glibDayOfWeek) {
    const names = t(lang, 'cal.dowFull');
    // GLib.DateTime.get_day_of_week() returns 1=Mon..7=Sun -> % 7 maps 7(Sun)->0, 1(Mon)->1..6(Sat)->6
    return names[glibDayOfWeek % 7] || '';
}
