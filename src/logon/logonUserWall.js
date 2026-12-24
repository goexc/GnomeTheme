// Aero7 Glass - LogonUI Switch User Horizontal Tile Wall & Other User Credentials Form
// Renders the Win7 GDM horizontal centered pillow-frame tile wall, Switch User glass capsule,
// and simultaneous Username + Password "Other User" form.

import Clutter from 'gi://Clutter';
import Gdm from 'gi://Gdm';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as Layout from 'resource:///org/gnome/shell/ui/layout.js';
import * as SystemActions from 'resource:///org/gnome/shell/misc/systemActions.js';

import { _logOnce, _resolveUserFaceUri } from './logonConstants.js';
import {
    buildFramedAvatarWidget,
    buildGlassCapsuleButton,
} from './logonSprites.js';

// === USER IDENTITY HEADER & RESOLUTION ===

export function resolveUserDisplayName(engine, user) {
    let displayName = '';
    try {
        displayName = user?.get_real_name?.() || user?.get_user_name?.() || '';
    } catch (err) {
        _logOnce('user-display-name', err, 'Failed to read user display name');
    }
    if (displayName === 'Unknown')
        displayName = '';
    if (!displayName && engine._mode === 'unlock-dialog') {
        const real = GLib.get_real_name();
        displayName = (real && real !== 'Unknown') ? real : (GLib.get_user_name() || 'User');
    }
    if (!displayName)
        displayName = engine._t('otherUser');
    return displayName;
}

export function resolveActiveUser(dialog, authPrompt) {
    let user = null;
    try {
        user = dialog?._user || authPrompt?._user || authPrompt?._userWell?.get_child?.()?._user || null;
    } catch (err) {
        _logOnce('resolve-active-user', err, 'Failed to inspect active user');
    }
    return user;
}

export function buildWin7IdentityHeader(engine, dialog, authPrompt, m) {
    const box = new St.BoxLayout({
        style_class: 'aero7-lock-identity-box',
        orientation: Clutter.Orientation.VERTICAL,
        x_align: Clutter.ActorAlign.CENTER,
        clip_to_allocation: false,
        style: `margin-top: ${m.avatarTopOffset}px; margin-bottom: ${Math.round(12 * (m.density / 1.25))}px; spacing: 0px;`,
    });

    const isOther = engine._mode === 'gdm' && engine._gdmOtherUserMode;
    const user = isOther ? null : resolveActiveUser(dialog, authPrompt);
    const faceUri = isOther ? '' : (_resolveUserFaceUri(user, engine._mode === 'gdm') || '');
    const userName = isOther ? '__other__' : (user?.get_user_name?.() || '');
    engine._renderedIdentityKey = `${isOther}|${userName}|${faceUri}|${m.avatarCanvas}`;

    const avatarWrap = buildFramedAvatarWidget(engine, user, {
        size: m.avatarCanvas,
        visSize: m.avatarVisSize,
        frameOffX: m.avatarFrameOffX,
        frameOffY: m.avatarFrameOffY,
        cutoutX: m.avatarCutoutX,
        cutoutY: m.avatarCutoutY,
        cutoutSize: m.avatarCutoutSize,
        effectiveScale: m.effectiveScale,
        variant: 'large',
        state: 'normal',
        empty: isOther,
    });
    engine._win7AvatarWrap = avatarWrap;
    box.add_child(avatarWrap);

    const nameMarginTop = Math.max(4, Math.round(8 * (m.density / 1.25)));
    const userLabel = new St.Label({
        style_class: 'aero7-lock-username',
        text: isOther ? engine._t('otherUser') : resolveUserDisplayName(engine, user),
        x_align: Clutter.ActorAlign.CENTER,
        style: [
            `font-size: ${m.usernameFont}px;`,
            'font-weight: 400;',
            'color: #FFFFFF;',
            `margin-top: ${nameMarginTop}px;`,
            'text-shadow: 0 1px 4px rgba(0, 20, 48, 0.48);',
        ].join(' '),
    });
    engine._win7UsernameLabel = userLabel;
    box.add_child(userLabel);

    const statusLabel = new St.Label({
        style_class: 'aero7-lock-status',
        text: engine._t('locked'),
        x_align: Clutter.ActorAlign.CENTER,
        visible: engine._mode === 'unlock-dialog',
        style: [
            `font-size: ${m.statusFont}px;`,
            'font-weight: 400;',
            'color: rgba(246, 250, 255, 0.96);',
            'margin-top: 2px;',
            'text-shadow: 0 1px 3px rgba(0, 20, 48, 0.46);',
        ].join(' '),
    });
    engine._win7StatusLabel = statusLabel;
    box.add_child(statusLabel);

    return engine._trackInjected(box);
}

export function refreshWin7IdentityHeader(engine, dialog, authPrompt, m) {
    if (!engine._win7IdentityBox || engine._win7IdentityBox.is_finalized?.())
        return;
    const isOther = engine._mode === 'gdm' && engine._gdmOtherUserMode;
    const user = isOther ? null : resolveActiveUser(dialog, authPrompt);
    if (engine._win7UsernameLabel && !engine._win7UsernameLabel.is_finalized?.())
        engine._win7UsernameLabel.set_text(isOther ? engine._t('otherUser') : resolveUserDisplayName(engine, user));

    const faceUri = isOther ? '' : (_resolveUserFaceUri(user, engine._mode === 'gdm') || '');
    const userName = isOther ? '__other__' : (user?.get_user_name?.() || '');
    const nextKey = `${isOther}|${userName}|${faceUri}|${m.avatarCanvas}`;
    if (nextKey === engine._renderedIdentityKey && engine._win7AvatarWrap && !engine._win7AvatarWrap.is_finalized?.())
        return;
    engine._renderedIdentityKey = nextKey;

    if (engine._win7AvatarWrap && !engine._win7AvatarWrap.is_finalized?.()) {
        const nextAvatar = buildFramedAvatarWidget(engine, user, {
            size: m.avatarCanvas,
            visSize: m.avatarVisSize,
            frameOffX: m.avatarFrameOffX,
            frameOffY: m.avatarFrameOffY,
            cutoutX: m.avatarCutoutX,
            cutoutY: m.avatarCutoutY,
            cutoutSize: m.avatarCutoutSize,
            effectiveScale: m.effectiveScale,
            variant: 'large',
            state: 'normal',
            empty: isOther,
        });
        try {
            engine._win7IdentityBox.replace_child(engine._win7AvatarWrap, nextAvatar);
            engine._win7AvatarWrap.destroy();
            engine._win7AvatarWrap = nextAvatar;
        } catch (err) {
            _logOnce('replace-avatar', err, 'Failed to swap identity avatar');
            nextAvatar.destroy();
        }
    }
}

// === SWITCH USER CAPSULE & OTHER USER 2-FIELD FORM ===

export function invokeSwitchUser(engine, dialog) {
    engine._closeActivePopup();
    if (engine._mode === 'gdm') {
        engine._userChoseSwitch = true;
        engine._enteringOtherUserMode = false;
        engine._gdmOtherUserMode = false;
        engine._pendingOtherUserPassword = null;
        engine._userSelectedGdmSessionId = null;
        if (engine._otherUserPassEntry && !engine._otherUserPassEntry.is_finalized?.())
            engine._otherUserPassEntry.text = '';
        engine._syncCapsLockBalloon?.(dialog?._authPrompt);
        try {
            if (dialog?._authPrompt && typeof dialog._authPrompt.cancel === 'function')
                dialog._authPrompt.cancel();
            if (typeof dialog?._showUserList === 'function' && !dialog._userSelectionBox?.visible)
                dialog._showUserList();
        } catch (err) {
            _logOnce('gdm-back-to-users', err, 'Failed to return to GDM user wall');
        }
        engine._scheduleIdle(() => engine._applyIfActive(false));
        return;
    }

    // In unlock-dialog mode, allow UnlockDialog._otherUserClicked() to run its
    // destroy -> Gdm.goto_login_session_sync() handoff cleanly without clock-bypass fighting it
    engine._switchingUser = true;
    engine._scheduleTimeout(2000, () => {
        engine._switchingUser = false;
    });
    try {
        if (typeof dialog?._otherUserClicked === 'function') {
            dialog._otherUserClicked();
            return;
        }
        if (typeof Gdm?.goto_login_session_sync === 'function') {
            Gdm.goto_login_session_sync(null);
            return;
        }
        const sysActions = SystemActions.getDefault();
        sysActions?.forceUpdate?.();
        sysActions?.activateSwitchUser?.();
    } catch (err) {
        engine._switchingUser = false;
        _logOnce('switch-user', err, 'Switch User action failed');
    }
}

export function buildSwitchUserCapsule(engine, dialog, m, styles) {
    const row = new St.BoxLayout({
        style_class: 'aero7-lock-switch-user-row',
        orientation: Clutter.Orientation.HORIZONTAL,
        x_align: Clutter.ActorAlign.CENTER,
        style: `margin-top: ${m.switchGapTop}px;`,
    });

    const btn = buildGlassCapsuleButton(engine, {
        text: engine._t('switchUser'),
        minW: m.switchMinW,
        height: m.switchHeight,
        fontSize: m.switchFont,
        styleClass: 'aero7-lock-switch-user-btn',
        styles,
        onClick: () => invokeSwitchUser(engine, dialog),
    });
    row.add_child(btn);
    return engine._trackInjected(row);
}

export function buildOtherUserForm(engine, dialog, authPrompt, m) {
    const box = new St.BoxLayout({
        style_class: 'aero7-logon-other-user-form',
        orientation: Clutter.Orientation.VERTICAL,
        x_align: Clutter.ActorAlign.CENTER,
        visible: false,
        style: `spacing: ${Math.round(8 * (m.density / 1.25))}px;`,
    });

    const nameEntry = new St.Entry({
        style_class: 'aero7-lock-password-entry aero7-logon-other-username-entry',
        hint_text: engine._t('usernameHint'),
        can_focus: true,
        x_expand: true,
        y_expand: true,
    });
    const nameFrame = engine._wrapWin7EditFrame(nameEntry, m);

    const passRow = new St.BoxLayout({
        style_class: 'aero7-lock-entry-row',
        orientation: Clutter.Orientation.HORIZONTAL,
        x_align: Clutter.ActorAlign.CENTER,
        y_align: Clutter.ActorAlign.CENTER,
        style: 'spacing: 0px;',
    });

    const leftSpacer = new St.Widget({
        style_class: 'aero7-logon-entry-spacer',
        width: m.submitW + m.submitGap,
        height: 1,
        reactive: false,
    });

    const passEntry = new St.PasswordEntry({
        style_class: 'aero7-lock-password-entry aero7-logon-other-password-entry',
        hint_text: engine._t('passwordHint'),
        can_focus: true,
        show_peek_icon: false,
        x_expand: true,
        y_expand: true,
    });
    engine._hidePasswordPeekIcon(passEntry);
    const passFrame = engine._wrapWin7EditFrame(passEntry, m);

    const submitBtn = engine._buildSubmitButton(authPrompt, m, () => {
        submitOtherUserForm(engine, dialog, authPrompt);
    });

    const onOtherFormKeyPress = (_actor, event) => {
        if (!engine._activePopupKind && event.get_key_symbol() === Clutter.KEY_Escape && !dialog?._disableUserList) {
            invokeSwitchUser(engine, dialog);
            return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_PROPAGATE;
    };
    box.connect('key-press-event', onOtherFormKeyPress);
    nameEntry.connect('key-press-event', onOtherFormKeyPress);
    passEntry.connect('key-press-event', onOtherFormKeyPress);
    nameEntry.clutter_text?.connect('key-press-event', onOtherFormKeyPress);
    passEntry.clutter_text?.connect('key-press-event', onOtherFormKeyPress);

    nameEntry.clutter_text?.connect('activate', () => {
        if (!passEntry.is_finalized?.()) {
            if (passEntry.text && passEntry.text.length > 0)
                submitOtherUserForm(engine, dialog, authPrompt);
            else
                passEntry.grab_key_focus?.();
        }
    });
    passEntry.clutter_text?.connect('activate', () => {
        submitOtherUserForm(engine, dialog, authPrompt);
    });

    passRow.add_child(leftSpacer);
    passRow.add_child(passFrame);
    passRow.add_child(submitBtn);

    box.add_child(nameFrame);
    box.add_child(passRow);

    engine._otherUserNameEntry = nameEntry;
    engine._otherUserPassEntry = passEntry;
    engine._otherUserSubmitBtn = submitBtn;
    return engine._trackInjected(box);
}

export function submitOtherUserForm(engine, dialog, authPrompt) {
    if (!authPrompt || authPrompt.is_finalized?.())
        return;
    // Re-entrancy guard: ignore duplicate Enter/click while already handing off credentials,
    // otherwise the second call would read the cleared password field and overwrite it with ''.
    if (engine._authUiState && engine._authUiState !== 'input')
        return;
    const username = String(engine._otherUserNameEntry?.text || '').trim();
    if (!username) {
        engine._otherUserNameEntry?.grab_key_focus?.();
        return;
    }
    const password = String(engine._otherUserPassEntry?.text || '');
    if (engine._otherUserPassEntry && !engine._otherUserPassEntry.is_finalized?.())
        engine._otherUserPassEntry.text = '';

    // Defensive guard: if PAM is already actively prompting for a secret password,
    // NEVER switch to _textEntry and send `username` as the PAM password!
    if (authPrompt._queryingService && authPrompt._entry === authPrompt._passwordEntry) {
        const activeUser = String(dialog?._userName || '').trim();
        if (!activeUser || activeUser === username) {
            engine._pendingOtherUserPassword = null;
            engine._setAuthUiState(authPrompt, 'loading');
            engine._reapplySelectedGdmSession?.(dialog);
            try {
                authPrompt._passwordEntry.reactive = true;
                authPrompt._passwordEntry.text = password;
                if (typeof authPrompt._activateNext === 'function')
                    authPrompt._activateNext();
                else
                    authPrompt._passwordEntry.clutter_text?.emit?.('activate');
            } catch (err) {
                engine._setAuthUiState(authPrompt, 'input');
                _logOnce('other-user-direct-pw-submit', err, 'Failed to submit direct Other User password');
            }
            return;
        }
        // User edited the username to a different account while PAM was prompting the previous one:
        // cleanly reset and start a fresh username prompt before submitting the new credentials.
        engine._enteringOtherUserMode = true;
        try {
            authPrompt.reset?.();
            engine._gdmOtherUserMode = true;
            if (dialog && typeof dialog._hideUserListAskForUsernameAndBeginVerification === 'function')
                dialog._hideUserListAskForUsernameAndBeginVerification();
        } catch (err) {
            _logOnce('other-user-switch-reset', err, 'Failed to reset stale PAM prompt for changed username');
        } finally {
            engine._enteringOtherUserMode = false;
        }
    }

    engine._pendingOtherUserPassword = password;
    engine._setAuthUiState(authPrompt, 'loading');

    try {
        if (authPrompt._entry && authPrompt._entry !== authPrompt._textEntry && typeof authPrompt.updateEntry === 'function')
            authPrompt.updateEntry(false);
        const targetEntry = authPrompt._textEntry || authPrompt._entry;
        if (targetEntry && !targetEntry.is_finalized?.()) {
            targetEntry.reactive = true;
            targetEntry.text = username;
        }
        if (typeof authPrompt._activateNext === 'function')
            authPrompt._activateNext();
        else
            targetEntry?.clutter_text?.emit?.('activate');
    } catch (err) {
        engine._pendingOtherUserPassword = null;
        engine._setAuthUiState(authPrompt, 'input');
        _logOnce('other-user-submit', err, 'Failed to submit Other User credentials');
    }
}

// === GDM HORIZONTAL CENTERED PILLOW USER TILE WALL ===

export function getGdmUsers(dialog) {
    const users = [];
    try {
        const itemsMap = dialog?._userList?._items;
        if (itemsMap && typeof itemsMap.values === 'function') {
            for (const item of itemsMap.values()) {
                if (item?.user)
                    users.push({ user: item.user, stockItem: item });
            }
        }
    } catch (err) {
        _logOnce('gdm-read-items', err, 'Failed to read GDM UserList items');
    }
    if (users.length === 0 && dialog?._userManager) {
        try {
            const listed = dialog._userManager.list_users?.() || [];
            for (const u of listed) {
                if (u && u.is_loaded && !u.is_system_account?.() && !u.locked) {
                    const stockItem = dialog._userList?.getItemFromUserName?.(u.get_user_name()) || null;
                    users.push({ user: u, stockItem });
                }
            }
        } catch (err) {
            _logOnce('gdm-list-users', err, 'Failed to enumerate AccountsService users');
        }
    }
    return users;
}

export function destroyGdmUserWall(engine) {
    engine._disconnectList(engine._userWallSignals);
    engine._gdmTileButtons = [];
    if (engine._gdmUserWall) {
        engine._injectedActors.delete(engine._gdmUserWall);
        try {
            if (!engine._gdmUserWall.is_finalized?.())
                engine._gdmUserWall.destroy();
        } catch (err) {
            _logOnce('destroy-user-wall', err, 'Failed to destroy GDM user tile wall');
        }
        engine._gdmUserWall = null;
    }
}

export function activateGdmUserTile(engine, dialog, user, stockItem) {
    engine._closeActivePopup();
    engine._gdmOtherUserMode = false;
    engine._pendingOtherUserPassword = null;
    engine._userSelectedGdmSessionId = null;
    const targetItem = stockItem || dialog?._userList?.getItemFromUserName?.(user?.get_user_name?.()) || null;
    if (!targetItem)
        return;

    if (engine._gdmUserWall && !engine._gdmUserWall.is_finalized?.()) {
        engine._gdmUserWall.ease({
            opacity: 0,
            duration: 160,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
            onComplete: () => {
                if (engine._gdmUserWall && !engine._gdmUserWall.is_finalized?.())
                    engine._gdmUserWall.visible = false;
            },
        });
    }

    try {
        if (typeof dialog._onUserListActivated === 'function')
            dialog._onUserListActivated(targetItem);
        else
            targetItem.emit?.('activate');
    } catch (err) {
        engine._tripCircuitBreaker(err, 'gdm-activate-user');
    }
}

export function activateGdmOtherUserTile(engine, dialog) {
    engine._closeActivePopup();
    engine._enteringOtherUserMode = true;
    engine._gdmOtherUserMode = true;
    engine._pendingOtherUserPassword = null;
    engine._userSelectedGdmSessionId = null;
    engine._renderedIdentityKey = '';
    if (engine._otherUserNameEntry && !engine._otherUserNameEntry.is_finalized?.())
        engine._otherUserNameEntry.text = '';
    if (engine._otherUserPassEntry && !engine._otherUserPassEntry.is_finalized?.())
        engine._otherUserPassEntry.text = '';
    if (engine._gdmUserWall && !engine._gdmUserWall.is_finalized?.())
        engine._gdmUserWall.visible = false;
    try {
        if (typeof dialog._hideUserListAskForUsernameAndBeginVerification === 'function')
            dialog._hideUserListAskForUsernameAndBeginVerification();
        else
            dialog._notListedButton?.emit?.('clicked');
    } catch (err) {
        engine._tripCircuitBreaker(err, 'gdm-other-user');
    } finally {
        engine._enteringOtherUserMode = false;
    }
    engine._scheduleIdle(() => engine._applyIfActive(false));
}

export function buildGdmUserWall(engine, dialog, m, _styles) {
    destroyGdmUserWall(engine);
    const parent = engine._resolveOverlayParent(dialog);
    if (!parent || parent.is_finalized?.())
        return null;

    const users = getGdmUsers(dialog);
    // Win7 Switch User wall: horizontal row of local account tile(s) + "Other User" empty-avatar tile
    const tileSpecs = [
        ...users.map((entry) => ({ kind: 'user', user: entry.user, stockItem: entry.stockItem })),
        { kind: 'other', user: null, stockItem: null },
    ];

    const wallOverlay = new St.Widget({
        style_class: 'aero7-gdm-user-wall-overlay',
        layout_manager: new Clutter.BinLayout(),
        reactive: false,
        width: m.monitor.width,
        height: m.monitor.height,
        visible: false,
    });
    try {
        wallOverlay.add_constraint(new Layout.MonitorConstraint({ primary: true }));
    } catch (err) {
        _logOnce('wall-constraint', err, 'Fallback monitor positioning for GDM user wall');
        wallOverlay.set_position(m.monitor.x, m.monitor.y);
        wallOverlay.set_size(m.monitor.width, m.monitor.height);
    }

    const inner = new St.BoxLayout({
        style_class: 'aero7-gdm-user-wall',
        orientation: Clutter.Orientation.VERTICAL,
        x_align: Clutter.ActorAlign.CENTER,
        y_align: Clutter.ActorAlign.CENTER,
        style: `spacing: ${Math.round(28 * (m.density / 1.25))}px; margin-bottom: ${Math.round(m.monitor.height * 0.10)}px;`,
    });

    const tileButtons = [];
    const maxPerRow = 5;
    for (let offset = 0; offset < tileSpecs.length; offset += maxPerRow) {
        const slice = tileSpecs.slice(offset, offset + maxPerRow);
        const row = new St.BoxLayout({
            style_class: 'aero7-gdm-user-row',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_align: Clutter.ActorAlign.CENTER,
            clip_to_allocation: false,
            style: `spacing: ${m.tileSpacing}px;`,
        });

        for (const spec of slice) {
            const isOtherTile = spec.kind === 'other';
            const tileBox = new St.BoxLayout({
                orientation: Clutter.Orientation.VERTICAL,
                x_align: Clutter.ActorAlign.CENTER,
                clip_to_allocation: false,
                style: `spacing: ${Math.round(10 * (m.density / 1.25))}px;`,
            });

            const avatarWrap = buildFramedAvatarWidget(engine, spec.user, {
                size: m.tileCanvas,
                visSize: m.tileVisSize,
                frameOffX: m.tileFrameOffX,
                frameOffY: m.tileFrameOffY,
                cutoutX: m.tileCutoutX,
                cutoutY: m.tileCutoutY,
                cutoutSize: m.tileCutoutSize,
                effectiveScale: m.effectiveScale,
                variant: 'tile',
                state: 'normal',
                empty: isOtherTile,
            });
            tileBox.add_child(avatarWrap);

            const nameLabel = new St.Label({
                style_class: 'aero7-gdm-tile-username',
                text: isOtherTile ? engine._t('otherUser') : engine._resolveUserDisplayName(spec.user),
                x_align: Clutter.ActorAlign.CENTER,
                style: [
                    `font-size: ${m.tileLabelFont}px;`,
                    `max-width: ${Math.round(136 * (m.density / 1.25))}px;`,
                    'font-weight: 400;',
                    'color: #FFFFFF;',
                    'text-shadow: 0 2px 6px rgba(0, 8, 22, 0.94);',
                ].join(' '),
            });
            nameLabel.clutter_text?.set_ellipsize?.(Pango.EllipsizeMode.END);
            tileBox.add_child(nameLabel);

            const tilePadV = Math.max(6, Math.round(10 * m.density));
            const tilePadH = Math.max(8, Math.round(13 * m.density));
            const tileBtn = new St.Button({
                style_class: isOtherTile ? 'aero7-gdm-user-tile aero7-gdm-other-user-tile' : 'aero7-gdm-user-tile',
                reactive: true,
                can_focus: true,
                track_hover: true,
                clip_to_allocation: false,
                child: tileBox,
                style: `padding: ${tilePadV}px ${tilePadH}px; border: none; background-color: transparent; background-gradient-direction: none;`,
            });

            const state = { pressed: false };
            const syncTile = () => {
                if (tileBtn.is_finalized?.())
                    return;
                const st = state.pressed
                    ? 'active'
                    : (tileBtn.hover ? 'hover' : (tileBtn.has_key_focus?.() ? 'selected' : 'normal'));
                avatarWrap._setFrameState?.(st);
            };

            const onActivate = () => {
                if (isOtherTile)
                    activateGdmOtherUserTile(engine, dialog);
                else
                    activateGdmUserTile(engine, dialog, spec.user, spec.stockItem);
            };

            tileBtn.connect('notify::hover', () => syncTile());
            tileBtn.connect('key-focus-in', () => syncTile());
            tileBtn.connect('key-focus-out', () => syncTile());
            tileBtn.connect('button-press-event', () => {
                state.pressed = true;
                syncTile();
                return Clutter.EVENT_PROPAGATE;
            });
            tileBtn.connect('button-release-event', () => {
                state.pressed = false;
                syncTile();
                return Clutter.EVENT_PROPAGATE;
            });
            tileBtn.connect('leave-event', () => {
                state.pressed = false;
                syncTile();
                return Clutter.EVENT_PROPAGATE;
            });
            tileBtn.connect('notify::mapped', () => {
                if (!tileBtn.mapped)
                    state.pressed = false;
                else
                    syncTile();
            });
            tileBtn.connect('clicked', () => {
                state.pressed = false;
                syncTile();
                onActivate();
            });
            tileBtn.connect('key-press-event', (_btn, event) => {
                const sym = event.get_key_symbol();
                const idx = tileButtons.indexOf(tileBtn);
                if (sym === Clutter.KEY_Right && idx >= 0 && idx + 1 < tileButtons.length) {
                    tileButtons[idx + 1].grab_key_focus();
                    return Clutter.EVENT_STOP;
                }
                if (sym === Clutter.KEY_Left && idx > 0) {
                    tileButtons[idx - 1].grab_key_focus();
                    return Clutter.EVENT_STOP;
                }
                if (sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter || sym === Clutter.KEY_space) {
                    onActivate();
                    return Clutter.EVENT_STOP;
                }
                return Clutter.EVENT_PROPAGATE;
            });

            tileButtons.push(tileBtn);
            row.add_child(tileBtn);
        }
        inner.add_child(row);
    }

    wallOverlay.add_child(inner);
    parent.add_child(wallOverlay);
    engine._gdmUserWall = engine._trackInjected(wallOverlay);
    engine._gdmTileButtons = tileButtons;
    return wallOverlay;
}

export function syncGdmUserWallVisibility(engine, dialog, m, styles, forceRebuild = false) {
    if (engine._mode !== 'gdm' || !dialog || dialog.is_finalized?.())
        return;

    const wantWall = Boolean(
        dialog._userSelectionBox?.visible &&
        !dialog._authPrompt?.visible &&
        !dialog._disableUserList
    );

    if (wantWall) {
        const users = getGdmUsers(dialog);
        if (users.length === 0) {
            if (engine._gdmUserWall && !engine._gdmUserWall.is_finalized?.())
                engine._gdmUserWall.visible = false;
            // Keep stock GDM list/button visible while AccountsService finishes loading
            if (dialog._userList)
                engine._unhideStockActor(dialog._userList);
            if (dialog._notListedButton)
                engine._unhideStockActor(dialog._notListedButton);
            return;
        }

        if (users.length === 1 && !engine._userChoseSwitch && !engine._autoSelectedSingleUser &&
            !users[0].user?.is_logged_in?.()) {
            engine._autoSelectedSingleUser = true;
            if (dialog._userList)
                engine._hideStockActor(dialog._userList);
            if (dialog._notListedButton)
                engine._hideStockActor(dialog._notListedButton);
            engine._scheduleIdle(() => {
                if (engine._enabled && !engine._circuitTripped && engine._activeDialog === dialog && !engine._userChoseSwitch)
                    activateGdmUserTile(engine, dialog, users[0].user, users[0].stockItem);
            });
            return;
        }

        const expectedTileCount = users.length + 1;
        if (forceRebuild || !engine._gdmUserWall || engine._gdmUserWall.is_finalized?.() || engine._gdmTileButtons.length !== expectedTileCount)
            buildGdmUserWall(engine, dialog, m, styles);

        if (engine._gdmUserWall && !engine._gdmUserWall.is_finalized?.()) {
            if (dialog._userList)
                engine._hideStockActor(dialog._userList);
            if (dialog._notListedButton)
                engine._hideStockActor(dialog._notListedButton);

            engine._gdmUserWall.remove_all_transitions();
            engine._gdmUserWall.visible = true;
            engine._gdmUserWall.opacity = 255;
            if (engine._bottomChrome && !engine._bottomChrome.is_finalized?.() &&
                engine._bottomChrome.get_parent?.() === engine._gdmUserWall.get_parent?.())
                engine._bottomChrome.get_parent().set_child_above_sibling(engine._bottomChrome, engine._gdmUserWall);
            if (engine._topLeftChrome && !engine._topLeftChrome.is_finalized?.() &&
                engine._topLeftChrome.get_parent?.() === engine._gdmUserWall.get_parent?.())
                engine._topLeftChrome.get_parent().set_child_above_sibling(engine._topLeftChrome, engine._gdmUserWall);

            engine._scheduleIdle(() => {
                if (engine._gdmUserWall?.visible && engine._gdmTileButtons.length > 0) {
                    const first = engine._gdmTileButtons[0];
                    if (first && !first.is_finalized?.())
                        first.grab_key_focus?.();
                }
            });
            return;
        }
    }

    if (engine._gdmUserWall && !engine._gdmUserWall.is_finalized?.())
        engine._gdmUserWall.visible = false;
    if (dialog._userList)
        engine._unhideStockActor(dialog._userList);
    if (dialog._notListedButton)
        engine._unhideStockActor(dialog._notListedButton);
}
