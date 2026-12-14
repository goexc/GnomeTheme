import Cairo from 'cairo';
import Clutter from 'gi://Clutter';
import GObject from 'gi://GObject';
import St from 'gi://St';

import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

const ICON_SIZE = 18;

const I18N = {
    'zh-CN': {
        status_running: 'WGestures：运行中',
        status_paused: 'WGestures：已暂停',
        pause: '暂停手势',
        resume: '继续手势',
        open_settings: '打开设置',
        quick_start: '快速入门',
        quit: '退出',
    },
    en: {
        status_running: 'WGestures: Running',
        status_paused: 'WGestures: Paused',
        pause: 'Pause Gestures',
        resume: 'Resume Gestures',
        open_settings: 'Open Settings',
        quick_start: 'Quick Start',
        quit: 'Quit',
    },
};

function normalizeLang(lang) {
    if (typeof lang === 'string' && lang.toLowerCase().startsWith('zh'))
        return 'zh-CN';
    return 'en';
}

export const TrayIndicator = GObject.registerClass(
class TrayIndicator extends PanelMenu.Button {
    _init(onAction) {
        super._init(0.5, 'WGestures', false);

        this._onAction = onAction;
        this._paused = false;
        this._lang = 'zh-CN';
        this._signalConnections = [];

        this._iconArea = new St.DrawingArea({
            style_class: 'wgestures-tray-icon',
            width: ICON_SIZE,
            height: ICON_SIZE,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._repaintId = this._iconArea.connect('repaint', area => this._drawIcon(area));

        const box = new St.BoxLayout({
            style_class: 'panel-status-menu-box',
        });
        box.add_child(this._iconArea);
        this.add_child(box);

        this._buildMenu();
        this._refreshLabels();
    }

    _connectMenuItem(item, callback) {
        const id = item.connect('activate', callback);
        this._signalConnections.push({obj: item, id});
    }

    _buildMenu() {
        this._statusItem = new PopupMenu.PopupMenuItem('', {
            reactive: false,
            can_focus: false,
            style_class: 'wgestures-tray-status-item',
        });
        this.menu.addMenuItem(this._statusItem);

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        this._togglePauseItem = new PopupMenu.PopupMenuItem('');
        this._connectMenuItem(this._togglePauseItem, () => {
            this._onAction?.('toggle_pause');
        });
        this.menu.addMenuItem(this._togglePauseItem);

        this._settingsItem = new PopupMenu.PopupMenuItem('');
        this._connectMenuItem(this._settingsItem, () => {
            this._onAction?.('open_settings');
        });
        this.menu.addMenuItem(this._settingsItem);

        this._quickStartItem = new PopupMenu.PopupMenuItem('');
        this._connectMenuItem(this._quickStartItem, () => {
            this._onAction?.('quick_start');
        });
        this.menu.addMenuItem(this._quickStartItem);

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        this._quitItem = new PopupMenu.PopupMenuItem('');
        this._connectMenuItem(this._quitItem, () => {
            this._onAction?.('quit');
        });
        this.menu.addMenuItem(this._quitItem);
    }

    _refreshLabels() {
        const dict = I18N[this._lang] || I18N['zh-CN'];
        this._statusItem.label.text = this._paused ? dict.status_paused : dict.status_running;
        this._togglePauseItem.label.text = this._paused ? dict.resume : dict.pause;
        this._settingsItem.label.text = dict.open_settings;
        this._quickStartItem.label.text = dict.quick_start;
        this._quitItem.label.text = dict.quit;
    }

    setState(paused, visible, lang) {
        this._paused = Boolean(paused);
        this._lang = normalizeLang(lang);
        this.visible = Boolean(visible);
        this._refreshLabels();
        this._iconArea?.queue_repaint();
    }

    vfunc_event(event) {
        if (event.type() === Clutter.EventType.BUTTON_PRESS &&
            event.get_button() === Clutter.BUTTON_MIDDLE) {
            this._onAction?.('toggle_pause');
            return Clutter.EVENT_STOP;
        }
        return super.vfunc_event(event);
    }

    _drawIcon(area) {
        const cr = area.get_context();
        try {
            const [surfW, surfH] = area.get_surface_size();
            const scaleX = surfW / ICON_SIZE;
            const scaleY = surfH / ICON_SIZE;

            cr.save();
            cr.setOperator(Cairo.Operator.CLEAR);
            cr.paint();
            cr.setOperator(Cairo.Operator.OVER);
            cr.scale(scaleX, scaleY);

            cr.setLineCap(Cairo.LineCap.ROUND);
            cr.setLineJoin(Cairo.LineJoin.ROUND);

            // Stylized original gesture curve (clean-room vector path)
            const traceCurve = () => {
                cr.moveTo(3.2, 13.5);
                cr.curveTo(3.2, 5.0, 9.2, 13.0, 14.2, 4.2);
            };

            // Subtle white halo for contrast on dark or light panels
            traceCurve();
            if (this._paused)
                cr.setSourceRGBA(1.0, 1.0, 1.0, 0.25);
            else
                cr.setSourceRGBA(1.0, 1.0, 1.0, 0.88);
            cr.setLineWidth(4.2);
            cr.stroke();

            // Main gesture stroke (active cyan #27D9F8 vs paused monochrome grey)
            traceCurve();
            if (this._paused)
                cr.setSourceRGBA(0.62, 0.66, 0.72, 0.90);
            else
                cr.setSourceRGBA(39 / 255, 217 / 255, 248 / 255, 1.0);
            cr.setLineWidth(2.4);
            cr.stroke();

            // Endpoint accent dot (gesture direction tip)
            cr.arc(14.4, 4.0, 2.0, 0, Math.PI * 2);
            if (this._paused)
                cr.setSourceRGBA(0.68, 0.72, 0.78, 0.95);
            else
                cr.setSourceRGBA(31 / 255, 169 / 255, 224 / 255, 1.0);
            cr.fill();

            cr.arc(14.4, 4.0, 0.9, 0, Math.PI * 2);
            cr.setSourceRGBA(1.0, 1.0, 1.0, this._paused ? 0.55 : 0.95);
            cr.fill();

            // Paused badge (crisp dual bars in bottom-right corner)
            if (this._paused) {
                cr.setSourceRGBA(0.14, 0.16, 0.19, 0.92);
                cr.rectangle(10.5, 10.5, 6.8, 6.8);
                cr.fill();

                cr.setSourceRGBA(0.92, 0.94, 0.97, 0.95);
                cr.rectangle(11.8, 11.7, 1.5, 4.4);
                cr.rectangle(14.5, 11.7, 1.5, 4.4);
                cr.fill();
            }

            cr.restore();
        } catch (e) {
            console.error(`[wgestures-shell] TrayIndicator icon repaint error: ${e}`);
        } finally {
            cr.$dispose();
        }
    }

    destroy() {
        for (const {obj, id} of this._signalConnections) {
            try {
                obj.disconnect(id);
            } catch {
                // ignore
            }
        }
        this._signalConnections = [];

        if (this._iconArea && this._repaintId) {
            try {
                this._iconArea.disconnect(this._repaintId);
            } catch {
                // ignore
            }
            this._repaintId = 0;
        }
        this._iconArea = null;
        this._onAction = null;

        super.destroy();
    }
});
