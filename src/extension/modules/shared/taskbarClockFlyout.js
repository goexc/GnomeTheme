// Aero7 Glass - Live Cairo Analog Clock + Interactive Monthly Calendar Flyout
// Extracted from taskbar.js (Wave 12 Phase 2) onto shared glassFlyoutBase.js primitives.

import Cairo from 'gi://cairo';
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import { getMonitorMetrics } from '../displayMetrics.js';
import {
    formatCalendarHeader,
    getThemeLang,
    getWeekdayFullName,
    getWeekdayShortNames,
    t,
} from '../i18n.js';
import {
    connectMonitorsChangedAutoClose,
    connectStageEscapeDismiss,
    createFlyoutGlassBackdrop,
    createFlyoutOverlay,
    positionFlyoutPopup,
    resolveFlyoutMonitor,
    updateFlyoutGlassBackdrop,
} from './glassFlyoutBase.js';
import { launchAeroApp } from './processUtils.js';

export class AeroClockFlyout {
    constructor(settings, callbacks = {}) {
        this._settings = settings;
        this._onBeforeOpen = typeof callbacks.onBeforeOpen === 'function' ? callbacks.onBeforeOpen : null;
        this._onOpenChanged = typeof callbacks.onOpenChanged === 'function' ? callbacks.onOpenChanged : null;

        this._isOpen = false;
        this._destroyed = false;
        this._monitorIndex = -1;
        this._lastLang = getThemeLang(settings);

        this._overlay = null;
        this._root = null;
        this._glassBackdrop = null;
        this._analogCanvas = null;
        this._digitalLabel = null;
        this._weekdayLabel = null;
        this._calYear = 0;
        this._calMonth = 0;
        this._calDecadeStart = 2020;
        this._calViewMode = 'month'; // 'month' | 'year' | 'decade'
        this._calColW = 196;
        this._calGridHost = null;
        this._calTitleBtn = null;
        this._calTitleLabel = null;
        this._changeDateTimeBtn = null;
        this._disconnectEscape = null;

        this._disconnectMonitorsChanged = connectMonitorsChangedAutoClose(() => {
            if (this._isOpen)
                this.close();
        });
    }

    get isOpen() {
        return this._isOpen;
    }

    toggle(targetMonitor = null) {
        const monitor = resolveFlyoutMonitor(null, targetMonitor);
        if (!monitor)
            return;
        if (this._isOpen && this._monitorIndex === monitor.index) {
            this.close();
            return;
        }
        this.open(monitor);
    }

    open(targetMonitor = null) {
        if (this._destroyed)
            return;
        const monitor = resolveFlyoutMonitor(null, targetMonitor);
        if (!monitor)
            return;

        this._onBeforeOpen?.();
        this.close();

        const metrics = getMonitorMetrics(monitor, this._settings);
        const barH = metrics.taskbarHeight;
        const popW = Math.min(monitor.width - 16, metrics.flyouts?.clockWidth || metrics.toStage(Math.round(330 * metrics.density)));
        const basePopH = metrics.flyouts?.clockHeight || metrics.toStage(Math.round(216 * metrics.density));
        const footerExtraH = metrics.toStage(Math.round(34 * metrics.density));
        const popH = Math.min(monitor.height - barH - 16, basePopH + footerExtraH);
        const calColW = Math.max(156, Math.round(popW * 0.54));
        const analogColW = Math.max(116, Math.round(popW * 0.40));
        const analogSize = Math.max(88, Math.min(Math.round(basePopH * 0.54), Math.round(analogColW * 0.84)));

        this._isOpen = true;
        this._monitorIndex = monitor.index;
        this._lastLang = getThemeLang(this._settings);
        this._calColW = calColW;

        this._overlay = createFlyoutOverlay(monitor, this._settings, () => this.close());
        Main.uiGroup.add_child(this._overlay);
        this._disconnectEscape = connectStageEscapeDismiss(() => this.close());

        const now = GLib.DateTime.new_now_local();
        this._calYear = now.get_year();
        this._calMonth = now.get_month();
        this._calDecadeStart = Math.floor(this._calYear / 10) * 10;
        this._calViewMode = 'month';

        const root = new St.Widget({
            style_class: 'aero7-quick-popup-root',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
        });
        const glass = createFlyoutGlassBackdrop(this._settings, {
            opacityBoost: 0.08,
            maxOpacity: 0.78,
            brightness: 0.94,
            glossSplit: 0.28,
            rimStrength: 0.86,
            radius: 7.0,
        });
        this._glassBackdrop = glass;
        root.add_child(glass.actor);

        const shellFrame = new St.BoxLayout({
            style_class: 'aero7-clock-flyout-frame',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        const cardBody = new St.BoxLayout({
            style_class: 'aero7-vol-flyout-body',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        const innerWhite = new St.BoxLayout({
            style_class: 'aero7-clock-flyout-frame',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
            y_expand: true,
        });

        // LEFT: Interactive Monthly / Year / Decade Calendar
        const calCol = new St.BoxLayout({
            style_class: 'aero7-cal-col',
            orientation: Clutter.Orientation.VERTICAL,
            width: calColW,
        });

        const calNav = new St.BoxLayout({
            style_class: 'aero7-cal-nav',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });
        const prevBtn = new St.Button({ style_class: 'aero7-cal-nav-btn', label: '◂' });
        prevBtn.connect('clicked', () => this._stepCalendar(-1));

        this._calTitleLabel = new St.Label({
            style_class: 'aero7-cal-title',
            x_expand: true,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._calTitleBtn = new St.Button({
            style_class: 'aero7-flyout-link-btn',
            x_expand: true,
            x_align: Clutter.ActorAlign.FILL,
            y_align: Clutter.ActorAlign.CENTER,
            child: this._calTitleLabel,
        });
        this._calTitleBtn.connect('clicked', () => this._zoomOutCalendar());

        const nextBtn = new St.Button({ style_class: 'aero7-cal-nav-btn', label: '▸' });
        nextBtn.connect('clicked', () => this._stepCalendar(1));

        calNav.add_child(prevBtn);
        calNav.add_child(this._calTitleBtn);
        calNav.add_child(nextBtn);
        calCol.add_child(calNav);

        this._calGridHost = new St.BoxLayout({
            style_class: 'aero7-cal-grid',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });
        calCol.add_child(this._calGridHost);
        this._renderCalendarGrid();
        innerWhite.add_child(calCol);

        // RIGHT: Live Cairo Glass Analog Clock + Digital Time
        const analogCol = new St.BoxLayout({
            style_class: 'aero7-analog-col',
            orientation: Clutter.Orientation.VERTICAL,
            width: analogColW,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });

        this._analogCanvas = new St.DrawingArea({
            width: analogSize,
            height: analogSize,
            x_align: Clutter.ActorAlign.CENTER,
        });
        this._analogCanvas.connect('repaint', (area) => this._paintAnalogClock(area));
        analogCol.add_child(this._analogCanvas);

        this._digitalLabel = new St.Label({
            style_class: 'aero7-analog-digital',
            text: now.format('%H:%M:%S'),
            x_align: Clutter.ActorAlign.CENTER,
        });
        analogCol.add_child(this._digitalLabel);

        this._weekdayLabel = new St.Label({
            style_class: 'aero7-analog-weekday',
            text: getWeekdayFullName(this._lastLang, now.get_day_of_week()),
            x_align: Clutter.ActorAlign.CENTER,
        });
        analogCol.add_child(this._weekdayLabel);

        innerWhite.add_child(analogCol);
        cardBody.add_child(innerWhite);

        // BOTTOM: Authentic Win7 "Change date and time settings..." footer link
        const footer = new St.BoxLayout({
            style_class: 'aero7-flyout-footer',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });
        this._changeDateTimeBtn = new St.Button({
            style_class: 'aero7-flyout-link-btn',
            label: t(this._lastLang, 'clock.changeDateTime'),
            x_expand: true,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._changeDateTimeBtn.connect('clicked', () => {
            this.close();
            if (!launchAeroApp('aero7-control-panel', null, null, ['--dialog=timedate'])) {
                launchAeroApp(null, 'org.aero7.ControlPanel.desktop', 'gnome-control-center datetime');
            }
        });
        footer.add_child(this._changeDateTimeBtn);
        cardBody.add_child(footer);

        shellFrame.add_child(cardBody);
        root.add_child(shellFrame);

        this._root = root;
        Main.uiGroup.add_child(root);

        positionFlyoutPopup(root, glass, {
            monitor,
            settings: this._settings,
            width: popW,
            height: popH,
            centerOnAnchor: false,
            edgeMargin: 8,
            bottomGap: 6,
            rightFallbackPad: 8,
        });

        this._onOpenChanged?.(true);
    }

    updateTick(now, lang) {
        if (!this._isOpen || this._destroyed)
            return;
        if (this._digitalLabel)
            this._digitalLabel.text = now.format('%H:%M:%S');
        if (this._weekdayLabel)
            this._weekdayLabel.text = getWeekdayFullName(lang, now.get_day_of_week());
        if (this._analogCanvas)
            this._analogCanvas.queue_repaint();
    }

    updateSettings() {
        const curLang = getThemeLang(this._settings);
        const langChanged = curLang !== this._lastLang;
        this._lastLang = curLang;

        if (!this._isOpen)
            return;

        updateFlyoutGlassBackdrop(this._glassBackdrop, this._settings, {
            opacityBoost: 0.08,
            maxOpacity: 0.78,
        });
        if (langChanged) {
            this._renderCalendarGrid();
            const now = GLib.DateTime.new_now_local();
            if (this._weekdayLabel)
                this._weekdayLabel.text = getWeekdayFullName(curLang, now.get_day_of_week());
            if (this._changeDateTimeBtn)
                this._changeDateTimeBtn.label = t(curLang, 'clock.changeDateTime');
        }
    }

    _stepCalendar(delta) {
        if (this._calViewMode === 'month') {
            this._calMonth += delta;
            if (this._calMonth < 1) {
                this._calMonth = 12;
                this._calYear = Math.max(1900, this._calYear - 1);
            } else if (this._calMonth > 12) {
                this._calMonth = 1;
                this._calYear = Math.min(2999, this._calYear + 1);
            }
        } else if (this._calViewMode === 'year') {
            this._calYear = Math.max(1900, Math.min(2999, this._calYear + delta));
        } else {
            this._calDecadeStart = Math.max(1900, Math.min(2990, this._calDecadeStart + delta * 10));
        }
        this._renderCalendarGrid();
    }

    _zoomOutCalendar() {
        if (this._calViewMode === 'month') {
            this._calViewMode = 'year';
            this._renderCalendarGrid();
        } else if (this._calViewMode === 'year') {
            this._calDecadeStart = Math.floor(this._calYear / 10) * 10;
            this._calViewMode = 'decade';
            this._renderCalendarGrid();
        }
    }

    _renderCalendarGrid() {
        if (!this._calGridHost || !this._calTitleLabel)
            return;
        this._calGridHost.destroy_all_children();

        const lang = getThemeLang(this._settings);
        const today = GLib.DateTime.new_now_local();

        if (this._calViewMode === 'year') {
            this._renderYearGrid(lang, today);
            return;
        }
        if (this._calViewMode === 'decade') {
            this._renderDecadeGrid(today);
            return;
        }
        this._renderMonthGrid(lang, today);
    }

    _renderMonthGrid(lang, today) {
        this._calTitleLabel.text = formatCalendarHeader(lang, this._calYear, this._calMonth);

        const cellW = Math.max(22, Math.floor((this._calColW - 2) / 7));
        const daysHdr = new St.BoxLayout({ orientation: Clutter.Orientation.HORIZONTAL });
        for (const d of getWeekdayShortNames(lang)) {
            daysHdr.add_child(new St.Label({
                style_class: 'aero7-cal-dow',
                text: d,
                width: cellW,
                x_align: Clutter.ActorAlign.CENTER,
            }));
        }
        this._calGridHost.add_child(daysHdr);

        const firstDt = GLib.DateTime.new_local(this._calYear, this._calMonth, 1, 0, 0, 0);
        const startDow = firstDt.get_day_of_week() % 7; // 0 = Sun
        const daysInMonth = GLib.Date.get_days_in_month(this._calMonth, this._calYear);
        const prevMonth = this._calMonth === 1 ? 12 : this._calMonth - 1;
        const prevYear = this._calMonth === 1 ? this._calYear - 1 : this._calYear;
        const daysInPrev = GLib.Date.get_days_in_month(prevMonth, prevYear);

        const isCurrentMonth = today.get_year() === this._calYear && today.get_month() === this._calMonth;
        const todayDay = today.get_day_of_month();

        let day = 1;
        let nextDay = 1;
        for (let r = 0; r < 6; r++) {
            const row = new St.BoxLayout({ orientation: Clutter.Orientation.HORIZONTAL });
            for (let c = 0; c < 7; c++) {
                if (r === 0 && c < startDow) {
                    const prevNum = daysInPrev - startDow + 1 + c;
                    row.add_child(new St.Label({
                        style_class: 'aero7-cal-day other-month',
                        text: String(prevNum),
                        width: cellW,
                        x_align: Clutter.ActorAlign.CENTER,
                    }));
                } else if (day > daysInMonth) {
                    row.add_child(new St.Label({
                        style_class: 'aero7-cal-day other-month',
                        text: String(nextDay++),
                        width: cellW,
                        x_align: Clutter.ActorAlign.CENTER,
                    }));
                } else {
                    const isToday = isCurrentMonth && day === todayDay;
                    row.add_child(new St.Label({
                        style_class: isToday ? 'aero7-cal-day today' : 'aero7-cal-day',
                        text: String(day),
                        width: cellW,
                        x_align: Clutter.ActorAlign.CENTER,
                    }));
                    day += 1;
                }
            }
            this._calGridHost.add_child(row);
        }
    }

    _renderYearGrid(lang, today) {
        if (lang === 'zh-CN' || lang === 'zh-TW' || lang === 'ja')
            this._calTitleLabel.text = `${this._calYear}年`;
        else if (lang === 'ko')
            this._calTitleLabel.text = `${this._calYear}년`;
        else
            this._calTitleLabel.text = String(this._calYear);

        const rawMonths = t(lang, 'cal.months');
        const months = Array.isArray(rawMonths) && rawMonths.length === 12
            ? rawMonths
            : ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
        const tileW = Math.max(38, Math.floor((this._calColW - 4) / 4));
        const tileH = 38;
        const curY = today.get_year();
        const curM = today.get_month();

        for (let r = 0; r < 3; r++) {
            const row = new St.BoxLayout({ orientation: Clutter.Orientation.HORIZONTAL });
            for (let c = 0; c < 4; c++) {
                const mNum = r * 4 + c + 1;
                const fullName = String(months[mNum - 1] || mNum);
                const shortLabel = lang === 'en' && fullName.length > 3 ? fullName.slice(0, 3) : fullName;
                const isNow = this._calYear === curY && mNum === curM;
                const btn = new St.Button({
                    style_class: isNow ? 'aero7-cal-day today' : 'aero7-flyout-link-btn aero7-cal-day',
                    label: shortLabel,
                    width: tileW,
                    height: tileH,
                    x_align: Clutter.ActorAlign.CENTER,
                    y_align: Clutter.ActorAlign.CENTER,
                });
                btn.connect('clicked', () => {
                    this._calMonth = mNum;
                    this._calViewMode = 'month';
                    this._renderCalendarGrid();
                });
                row.add_child(btn);
            }
            this._calGridHost.add_child(row);
        }
    }

    _renderDecadeGrid(today) {
        const start = this._calDecadeStart;
        this._calTitleLabel.text = `${start} - ${start + 9}`;

        const tileW = Math.max(38, Math.floor((this._calColW - 4) / 4));
        const tileH = 38;
        const curY = today.get_year();

        for (let r = 0; r < 3; r++) {
            const row = new St.BoxLayout({ orientation: Clutter.Orientation.HORIZONTAL });
            for (let c = 0; c < 4; c++) {
                const idx = r * 4 + c;
                const yr = start - 1 + idx;
                const isOuter = idx === 0 || idx === 11;
                const isNow = yr === curY;
                let styleClass = 'aero7-flyout-link-btn aero7-cal-day';
                if (isNow)
                    styleClass = 'aero7-cal-day today';
                else if (isOuter)
                    styleClass = 'aero7-flyout-link-btn aero7-cal-day other-month';

                const btn = new St.Button({
                    style_class: styleClass,
                    label: String(yr),
                    width: tileW,
                    height: tileH,
                    x_align: Clutter.ActorAlign.CENTER,
                    y_align: Clutter.ActorAlign.CENTER,
                });
                btn.connect('clicked', () => {
                    this._calYear = yr;
                    this._calDecadeStart = Math.floor(yr / 10) * 10;
                    this._calViewMode = 'year';
                    this._renderCalendarGrid();
                });
                row.add_child(btn);
            }
            this._calGridHost.add_child(row);
        }
    }

    _paintAnalogClock(area) {
        const cr = area.get_context();
        const [w, h] = area.get_surface_size();
        const cx = w / 2;
        const cy = h / 2;
        const r = Math.min(w, h) / 2 - 4;

        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        // Subtle outer drop shadow ring
        cr.arc(cx, cy + 1.5, r + 1.2, 0, 2 * Math.PI);
        cr.setSourceRGBA(0.08, 0.22, 0.38, 0.18);
        cr.fill();

        // Outer metallic brushed silver-cyan bezel
        const bezel = new Cairo.LinearGradient(0, 0, 0, h);
        bezel.addColorStopRGB(0.0, 0.90, 0.95, 0.99);
        bezel.addColorStopRGB(0.45, 0.56, 0.69, 0.80);
        bezel.addColorStopRGB(0.55, 0.44, 0.58, 0.72);
        bezel.addColorStopRGB(1.0, 0.82, 0.90, 0.96);
        cr.arc(cx, cy, r, 0, 2 * Math.PI);
        cr.setSource(bezel);
        cr.fill();

        // Crisp dark hairline rim around outer bezel
        cr.arc(cx, cy, r, 0, 2 * Math.PI);
        cr.setSourceRGBA(0.32, 0.45, 0.58, 0.65);
        cr.setLineWidth(1.0);
        cr.stroke();

        // Inner recessed chrome ring + crisp porcelain-glass clock face
        const face = new Cairo.RadialGradient(cx, cy - r * 0.25, r * 0.08, cx, cy, r * 0.92);
        face.addColorStopRGB(0.0, 1.0, 1.0, 1.0);
        face.addColorStopRGB(0.72, 0.95, 0.98, 1.0);
        face.addColorStopRGB(1.0, 0.84, 0.91, 0.97);
        cr.arc(cx, cy, r - 4.5, 0, 2 * Math.PI);
        cr.setSource(face);
        cr.fill();

        // Diagonal curved top glass sheen
        cr.save();
        cr.arc(cx, cy, r - 5, 0, 2 * Math.PI);
        cr.clip();
        cr.moveTo(cx - r, cy - r);
        cr.lineTo(cx + r, cy - r);
        cr.lineTo(cx + r, cy - r * 0.05);
        cr.curveTo(cx + r * 0.25, cy - r * 0.22, cx - r * 0.25, cy + r * 0.14, cx - r, cy + r * 0.08);
        cr.closePath();
        const sheen = new Cairo.LinearGradient(0, cy - r, 0, cy + r * 0.1);
        sheen.addColorStopRGBA(0.0, 1, 1, 1, 0.72);
        sheen.addColorStopRGBA(1.0, 1, 1, 1, 0.06);
        cr.setSource(sheen);
        cr.fill();
        cr.restore();

        // 60 precision minute ticks + 12 bold hour ticks
        for (let i = 0; i < 60; i++) {
            const ang = (i * Math.PI) / 30;
            const isQuarter = (i % 15 === 0);
            const isHour = (i % 5 === 0);
            const inner = isQuarter ? r - 14.5 : (isHour ? r - 11.5 : r - 8.5);
            const outer = r - 6.0;
            cr.moveTo(cx + Math.cos(ang) * inner, cy + Math.sin(ang) * inner);
            cr.lineTo(cx + Math.cos(ang) * outer, cy + Math.sin(ang) * outer);
            if (isQuarter) {
                cr.setSourceRGBA(0.14, 0.30, 0.48, 0.94);
                cr.setLineWidth(2.1);
            } else if (isHour) {
                cr.setSourceRGBA(0.22, 0.40, 0.58, 0.78);
                cr.setLineWidth(1.4);
            } else {
                cr.setSourceRGBA(0.42, 0.56, 0.70, 0.42);
                cr.setLineWidth(0.75);
            }
            cr.stroke();
        }

        const now = GLib.DateTime.new_now_local();
        const sec = now.get_second();
        const min = now.get_minute() + sec / 60.0;
        const hr = (now.get_hour() % 12) + min / 60.0;

        const drawHand = (angle, len, width, rgb) => {
            cr.moveTo(cx, cy);
            cr.lineTo(cx + Math.cos(angle) * len, cy + Math.sin(angle) * len);
            cr.setSourceRGB(rgb[0], rgb[1], rgb[2]);
            cr.setLineWidth(width);
            cr.setLineCap(Cairo.LineCap.ROUND);
            cr.stroke();
        };

        drawHand((hr * Math.PI) / 6 - Math.PI / 2, r * 0.50, 3.0, [0.10, 0.22, 0.36]);
        drawHand((min * Math.PI) / 30 - Math.PI / 2, r * 0.70, 2.0, [0.12, 0.28, 0.44]);
        drawHand((sec * Math.PI) / 30 - Math.PI / 2, r * 0.76, 1.1, [0.12, 0.58, 0.90]);

        // Glass center cap jewel
        cr.arc(cx, cy, 3.4, 0, 2 * Math.PI);
        cr.setSourceRGB(0.18, 0.58, 0.92);
        cr.fill();
        cr.arc(cx, cy, 1.5, 0, 2 * Math.PI);
        cr.setSourceRGB(0.95, 0.99, 1.0);
        cr.fill();

        cr.$dispose();
    }

    close() {
        const wasOpen = this._isOpen;
        this._isOpen = false;
        this._monitorIndex = -1;
        this._analogCanvas = null;
        this._digitalLabel = null;
        this._weekdayLabel = null;
        this._calGridHost = null;
        this._calTitleBtn = null;
        this._calTitleLabel = null;
        this._changeDateTimeBtn = null;
        this._calViewMode = 'month';
        this._glassBackdrop = null;

        if (this._disconnectEscape) {
            this._disconnectEscape();
            this._disconnectEscape = null;
        }
        if (this._root) {
            this._root.destroy();
            this._root = null;
        }
        if (this._overlay) {
            this._overlay.destroy();
            this._overlay = null;
        }

        if (wasOpen && !this._destroyed)
            this._onOpenChanged?.(false);
    }

    destroy() {
        this._destroyed = true;
        if (this._disconnectMonitorsChanged) {
            this._disconnectMonitorsChanged();
            this._disconnectMonitorsChanged = null;
        }
        this.close();
    }
}
