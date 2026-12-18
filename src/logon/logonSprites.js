// Aero7 Glass - LogonUI Sprite Surface Cache, 9-Slice Renderer & Win7 Cairo Drawing Helpers
// Preserves cross-lock PNG Cairo surface cache and provides 1:1 open-source Win7 authui.dll painters.

import Cairo from 'gi://cairo';
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import St from 'gi://St';

import * as Layout from 'resource:///org/gnome/shell/ui/layout.js';

import {
    _clamp,
    _escapeCssUri,
    _getAllMonitors,
    _logOnce,
    _resolveUserFaceUri,
    resolveLogonSpritePath,
    resolveLogonSpriteUri,
    resolveLogonWallpaperUri,
} from './logonConstants.js';

// === SAFE DEFERRED ST.DRAWINGAREA REPAINT (GNOME 49 COGL_BUFFER_UNMAP GUARD) ===

/**
 * Coalesced, idle-deferred St.DrawingArea repaint helper.
 *
 * In GNOME Shell 49 (libst-17), `st_drawing_area_queue_repaint()` maps a CoglPixelBuffer
 * and emits `repaint` synchronously. Invoking it directly inside Clutter focus/layout/style
 * signals (`key-focus-in`, `notify::allocation`, `style-changed`, or right after `set_style()`)
 * or re-entrantly while a CoglBuffer is mapped can unref `priv->content` mid-repaint and
 * segfault in `cogl_buffer_unmap()`. Deferring & coalescing onto `GLib.idle_add` guarantees
 * layout and focus settlement before mapping the buffer and prevents all re-entrancy crashes.
 */
export function safeQueueRepaint(area, engine = null, beforeRepaint = null) {
    if (!area || area.is_finalized?.())
        return;
    if (engine && (engine._destroyed || engine._circuitTripped))
        return;

    if (typeof beforeRepaint === 'function')
        area._aero7BeforeRepaint = beforeRepaint;

    if (area._aero7RepaintIdleId)
        return;

    if (!area._aero7RepaintDestroyWired) {
        area._aero7RepaintDestroyWired = true;
        try {
            area.connect('destroy', () => {
                const pending = area._aero7RepaintIdleId;
                if (pending) {
                    area._aero7RepaintIdleId = 0;
                    engine?._timers?.delete?.(pending);
                    try {
                        GLib.Source.remove(pending);
                    } catch {
                        // ignore already-removed source
                    }
                }
                area._aero7BeforeRepaint = null;
            });
        } catch {
            // ignore
        }
    }

    const id = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
        area._aero7RepaintIdleId = 0;
        engine?._timers?.delete?.(id);
        if (area.is_finalized?.() || !area.mapped || !area.visible)
            return GLib.SOURCE_REMOVE;
        if (engine && (engine._destroyed || engine._circuitTripped || !engine._enabled))
            return GLib.SOURCE_REMOVE;
        if (area._aero7InRepaint)
            return GLib.SOURCE_REMOVE;

        const pre = area._aero7BeforeRepaint;
        area._aero7BeforeRepaint = null;
        if (typeof pre === 'function') {
            try {
                pre();
            } catch {
                // ignore pre-repaint measurement failure
            }
        }
        if (area.is_finalized?.() || !area.mapped || !area.visible)
            return GLib.SOURCE_REMOVE;

        area._aero7InRepaint = true;
        try {
            area.queue_repaint();
        } catch {
            // ignore disposed actor
        } finally {
            area._aero7InRepaint = false;
        }
        return GLib.SOURCE_REMOVE;
    });
    area._aero7RepaintIdleId = id;
    engine?._timers?.add?.(id);
}

// === CAIRO PATH HELPERS (1:1 WIN7 AUTHUI.DLL PILLOW SQUIRCLE GEOMETRY) ===

export function _roundedRectPath(cr, x, y, w, h, rTL, rTR, rBR, rBL) {
    const maxR = Math.min(w, h) * 0.5;
    const tl = Math.min(rTL, maxR);
    const tr = Math.min(rTR, maxR);
    const br = Math.min(rBR, maxR);
    const bl = Math.min(rBL, maxR);
    cr.newSubPath();
    cr.moveTo(x + tl, y);
    cr.lineTo(x + w - tr, y);
    if (tr > 0)
        cr.arc(x + w - tr, y + tr, tr, -Math.PI / 2, 0);
    cr.lineTo(x + w, y + h - br);
    if (br > 0)
        cr.arc(x + w - br, y + h - br, br, 0, Math.PI / 2);
    cr.lineTo(x + bl, y + h);
    if (bl > 0)
        cr.arc(x + bl, y + h - bl, bl, Math.PI / 2, Math.PI);
    cr.lineTo(x, y + tl);
    if (tl > 0)
        cr.arc(x + tl, y + tl, tl, Math.PI, (3 * Math.PI) / 2);
    cr.closePath();
}

/**
 * Draw authentic Windows 7 authui.dll outward-bowed pillow squircle path:
 * four gently convex Bezier edges meeting smooth rounded corners.
 */
export function _pillowSquirclePath(cr, x, y, w, h, r, bulge) {
    const rad = Math.min(r, Math.min(w, h) * 0.28);
    const b = Math.max(0, bulge);
    const k = rad * 0.55228475; // cubic Bezier quarter-circle handle

    cr.newSubPath();
    // Top edge (bowed slightly upward)
    cr.moveTo(x + rad, y);
    cr.curveTo(
        x + w * 0.36, y - b,
        x + w * 0.64, y - b,
        x + w - rad, y
    );
    // Top-right corner
    cr.curveTo(
        x + w - rad + k, y,
        x + w, y + rad - k,
        x + w, y + rad
    );
    // Right edge (bowed slightly right)
    cr.curveTo(
        x + w + b, y + h * 0.36,
        x + w + b, y + h * 0.64,
        x + w, y + h - rad
    );
    // Bottom-right corner
    cr.curveTo(
        x + w, y + h - rad + k,
        x + w - rad + k, y + h,
        x + w - rad, y + h
    );
    // Bottom edge (bowed slightly downward)
    cr.curveTo(
        x + w * 0.64, y + h + b,
        x + w * 0.36, y + h + b,
        x + rad, y + h
    );
    // Bottom-left corner
    cr.curveTo(
        x + rad - k, y + h,
        x, y + h - rad + k,
        x, y + h - rad
    );
    // Left edge (bowed slightly left)
    cr.curveTo(
        x - b, y + h * 0.64,
        x - b, y + h * 0.36,
        x, y + rad
    );
    // Top-left corner
    cr.curveTo(
        x, y + rad - k,
        x + rad - k, y,
        x + rad, y
    );
    cr.closePath();
}

// === SPRITE URI & CROSS-LOCK CAIRO SURFACE CACHE ===

export function getSpriteUri(engine, filename) {
    if (!filename)
        return null;
    if (engine._spriteCache.has(filename))
        return engine._spriteCache.get(filename);
    const uri = resolveLogonSpriteUri(filename, engine._extensionPath);
    engine._spriteCache.set(filename, uri);
    return uri;
}

export function loadPngSurface(engine, filename) {
    if (!filename || !filename.endsWith('.png'))
        return null;
    if (engine._pngSurfaceCache.has(filename))
        return engine._pngSurfaceCache.get(filename);
    let surface = null;
    try {
        const path = resolveLogonSpritePath(filename, engine._extensionPath);
        if (path && typeof Cairo?.ImageSurface?.createFromPNG === 'function')
            surface = Cairo.ImageSurface.createFromPNG(path);
    } catch (err) {
        _logOnce(`png-load:${filename}`, err, `Failed to load PNG surface ${filename}`);
        surface = null;
    }
    engine._pngSurfaceCache.set(filename, surface);
    return surface;
}

export function drawNineSliceSurface(cr, surface, dstW, dstH, { left = 5, right = 5, top = 5, bottom = 5, scaleSlices = true } = {}) {
    if (!surface || dstW < 4 || dstH < 4)
        return false;
    const sw = surface.getWidth?.() || 0;
    const sh = surface.getHeight?.() || 0;
    if (sw < 4 || sh < 4)
        return false;

    const sl = _clamp(Math.round(left), 1, Math.max(1, Math.floor((sw - 2) / 2)));
    const sr = _clamp(Math.round(right), 1, Math.max(1, sw - sl - 1));
    const st = _clamp(Math.round(top), 1, Math.max(1, Math.floor((sh - 2) / 2)));
    const sb = _clamp(Math.round(bottom), 1, Math.max(1, sh - st - 1));
    const scw = Math.max(1, sw - sl - sr);
    const sch = Math.max(1, sh - st - sb);

    // Preserve crisp 1:1 edge pixels when scaleSlices=false (e.g. 9x9 Win7 RestrictedEdit #11000-#11003),
    // or preserve vertical aspect ratio smoothly on taller button/menu plates.
    const vScale = scaleSlices ? _clamp(dstH / sh, 0.85, 1.45) : 1.0;
    const dl = Math.min(Math.round(sl * vScale), Math.floor(dstW * 0.4));
    const dr = Math.min(Math.round(sr * vScale), Math.floor(dstW * 0.4));
    const dt = Math.min(Math.round(st * vScale), Math.floor(dstH * 0.4));
    const db = Math.min(Math.round(sb * vScale), Math.floor(dstH * 0.4));
    const dcw = Math.max(0, dstW - dl - dr);
    const dch = Math.max(0, dstH - dt - db);

    const blit = (sx, sy, sW, sH, dx, dy, dW, dH) => {
        if (sW <= 0 || sH <= 0 || dW <= 0 || dH <= 0)
            return;
        cr.save();
        cr.rectangle(dx, dy, dW, dH);
        cr.clip();
        cr.translate(dx, dy);
        cr.scale(dW / sW, dH / sH);
        cr.setSourceSurface(surface, -sx, -sy);
        if (!scaleSlices) {
            try {
                const pat = cr.getSource?.();
                if (pat) {
                    if (Cairo.Filter?.NEAREST !== undefined)
                        pat.setFilter?.(Cairo.Filter.NEAREST);
                    if (Cairo.Extend?.PAD !== undefined)
                        pat.setExtend?.(Cairo.Extend.PAD);
                }
            } catch {
                // Fallback to default Cairo filter if binding omits setFilter/setExtend
            }
        }
        cr.paint();
        cr.restore();
    };

    // Top row
    blit(0, 0, sl, st, 0, 0, dl, dt);
    blit(sl, 0, scw, st, dl, 0, dcw, dt);
    blit(sl + scw, 0, sr, st, dl + dcw, 0, dr, dt);
    // Middle row
    blit(0, st, sl, sch, 0, dt, dl, dch);
    blit(sl, st, scw, sch, dl, dt, dcw, dch);
    blit(sl + scw, st, sr, sch, dl + dcw, dt, dr, dch);
    // Bottom row
    blit(0, st + sch, sl, sb, 0, dt + dch, dl, db);
    blit(sl, st + sch, scw, sb, dl, dt + dch, dcw, db);
    blit(sl + scw, st + sch, sr, sb, dl + dcw, dt + dch, dr, db);
    return true;
}

export function drawCenteredSurface(cr, surface, dstW, dstH, targetW, targetH, shiftX = 0, shiftY = 0) {
    if (!surface)
        return false;
    const sw = surface.getWidth?.() || 0;
    const sh = surface.getHeight?.() || 0;
    if (sw <= 0 || sh <= 0)
        return false;
    const tw = targetW || sw;
    const th = targetH || sh;
    const dx = Math.round((dstW - tw) * 0.5 + shiftX);
    const dy = Math.round((dstH - th) * 0.5 + shiftY);
    cr.save();
    cr.translate(dx, dy);
    cr.scale(tw / sw, th / sh);
    cr.setSourceSurface(surface, 0, 0);
    cr.paint();
    cr.restore();
    return true;
}

// === 1:1 OPEN-SOURCE CAIRO FALLBACK PAINTERS ===

/**
 * 1:1 Cairo fallback for Win7 authui.dll pillow-squircle crystal avatar frame
 * (#12238 238x238 large frame OR #12233/#12235/#12237 100x100 user tile frame).
 */
export function paintPillowAvatarFrame(area, { variant = 'large', state = 'normal' } = {}) {
    const [w, h] = area.get_surface_size();
    if (w < 24 || h < 24)
        return;
    const cr = area.get_context();
    cr.setOperator(Cairo.Operator.CLEAR);
    cr.paint();
    cr.setOperator(Cairo.Operator.OVER);

    const isTile = variant === 'tile';
    // Match frozen authui.dll canvas proportions exactly:
    // Large 238x238: outer [27..212] (186x186), cutout [41..197] (157x157)
    // Tile  100x100: outer [14..86]  (73x73),   cutout [21..78]  (58x58)
    const ox = w * (isTile ? 0.14 : 27 / 238);
    const oy = h * (isTile ? 0.13 : 28 / 238);
    const ow = w * (isTile ? 0.73 : 186 / 238);
    const oh = h * (isTile ? 0.73 : 186 / 238);

    const cx = w * (isTile ? 0.21 : 41 / 238);
    const cy = h * (isTile ? 0.20 : 41 / 238);
    const cw = w * (isTile ? 0.58 : 157 / 238);
    const ch = h * (isTile ? 0.58 : 157 / 238);

    const outerR = Math.max(8, ow * 0.115);
    const innerR = Math.max(3, cw * 0.032);
    const bulge = ow * 0.018;

    // 1. Wide soft outer drop shadow (or cyan hover aura / silver active ring for GDM tiles)
    if (isTile && state === 'hover') {
        for (let i = 5; i >= 1; i--) {
            const pad = i * (w * 0.017);
            _pillowSquirclePath(cr, ox - pad, oy - pad, ow + pad * 2, oh + pad * 2, outerR + pad * 0.55, bulge);
            cr.setSourceRGBA(0.28, 0.86, 1.0, (6 - i) * 0.09);
            cr.fill();
        }
    } else {
        const shadowSteps = isTile ? 4 : 6;
        for (let i = shadowSteps; i >= 1; i--) {
            const pad = i * (w * 0.013);
            const dy = i * (w * 0.008);
            _pillowSquirclePath(cr, ox - pad, oy - pad * 0.6 + dy, ow + pad * 2, oh + pad * 2, outerR + pad * 0.5, bulge);
            cr.setSourceRGBA(0.0, 0.04, 0.12, 0.075);
            cr.fill();
        }
    }

    // 2. Subtle curved top specular reflection over upper third of portrait window
    cr.save();
    _roundedRectPath(cr, cx, cy, cw, ch, innerR, innerR, innerR, innerR);
    cr.clip();
    cr.newSubPath();
    cr.moveTo(cx, cy);
    cr.lineTo(cx + cw, cy);
    cr.lineTo(cx + cw, cy + ch * 0.30);
    cr.curveTo(
        cx + cw * 0.66, cy + ch * 0.42,
        cx + cw * 0.30, cy + ch * 0.22,
        cx, cy + ch * 0.38
    );
    cr.closePath();
    const portraitSheen = new Cairo.LinearGradient(cx, cy, cx, cy + ch * 0.44);
    portraitSheen.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, 0.28);
    portraitSheen.addColorStopRGBA(0.68, 0.88, 0.96, 1.0, 0.08);
    portraitSheen.addColorStopRGBA(1.0, 1.0, 1.0, 1.0, 0.0);
    cr.setSource(portraitSheen);
    cr.fill();

    // Recessed inner groove framing portrait
    _roundedRectPath(cr, cx + 0.5, cy + 0.5, cw - 1, ch - 1, innerR, innerR, innerR, innerR);
    cr.setSourceRGBA(0.04, 0.14, 0.28, 0.72);
    cr.setLineWidth(1.2);
    cr.stroke();
    cr.restore();

    // 3. Pillow-squircle crystal glass bezel (EVEN_ODD cutout, sharp y≈49% horizon split)
    cr.save();
    cr.setFillRule(Cairo.FillRule.EVEN_ODD);
    _pillowSquirclePath(cr, ox, oy, ow, oh, outerR, bulge);
    _roundedRectPath(cr, cx, cy, cw, ch, innerR, innerR, innerR, innerR);

    const bezelGrad = new Cairo.LinearGradient(0, oy, 0, oy + oh);
    if (isTile && state === 'hover') {
        bezelGrad.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, 0.96);
        bezelGrad.addColorStopRGBA(0.47, 0.86, 0.97, 1.0, 0.82);
        bezelGrad.addColorStopRGBA(0.50, 0.46, 0.82, 0.98, 0.78);
        bezelGrad.addColorStopRGBA(0.88, 0.42, 0.86, 1.0, 0.88);
        bezelGrad.addColorStopRGBA(1.0, 0.56, 0.94, 1.0, 0.96);
    } else if (isTile && state === 'active') {
        bezelGrad.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, 0.96);
        bezelGrad.addColorStopRGBA(0.48, 0.88, 0.94, 0.99, 0.84);
        bezelGrad.addColorStopRGBA(0.50, 0.62, 0.78, 0.92, 0.76);
        bezelGrad.addColorStopRGBA(1.0, 0.76, 0.92, 1.0, 0.92);
    } else {
        bezelGrad.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, 0.92);
        bezelGrad.addColorStopRGBA(0.47, 0.90, 0.96, 1.0, 0.74);
        bezelGrad.addColorStopRGBA(0.495, 0.54, 0.72, 0.86, 0.64);
        bezelGrad.addColorStopRGBA(0.84, 0.62, 0.84, 0.96, 0.76);
        bezelGrad.addColorStopRGBA(1.0, 0.68, 0.92, 1.0, 0.88);
    }
    cr.setSource(bezelGrad);
    cr.fill();
    cr.restore();

    // 4. Signature Win7 #47DCFF aqua-cyan caustic edge along bottom & lower corners
    cr.save();
    _pillowSquirclePath(cr, ox + 1.5, oy + 1.5, ow - 3, oh - 3, Math.max(4, outerR - 1), bulge);
    const cyanCaustic = new Cairo.LinearGradient(0, oy + oh * 0.52, 0, oy + oh);
    cyanCaustic.addColorStopRGBA(0.0, 0.278, 0.863, 1.0, 0.0);
    cyanCaustic.addColorStopRGBA(0.72, 0.278, 0.863, 1.0, 0.48);
    cyanCaustic.addColorStopRGBA(1.0, 0.278, 0.863, 1.0, 0.90);
    cr.setSource(cyanCaustic);
    cr.setLineWidth(isTile ? 1.8 : 2.6);
    cr.stroke();
    cr.restore();

    // 5. Outer 1px dark rim + crisp bright silver-white inner bevel (double ring on active tile)
    _pillowSquirclePath(cr, ox, oy, ow, oh, outerR, bulge);
    cr.setSourceRGBA(
        isTile && state === 'hover' ? 0.42 : 0.04,
        isTile && state === 'hover' ? 0.92 : 0.14,
        isTile && state === 'hover' ? 1.0 : 0.28,
        0.84
    );
    cr.setLineWidth(1.0);
    cr.stroke();

    _pillowSquirclePath(cr, ox + 1.4, oy + 1.4, ow - 2.8, oh - 2.8, Math.max(4, outerR - 1.2), bulge);
    cr.setSourceRGBA(1.0, 1.0, 1.0, 0.94);
    cr.setLineWidth(isTile ? 1.3 : 1.8);
    cr.stroke();

    if (isTile && state === 'active') {
        _pillowSquirclePath(cr, ox - 2.0, oy - 2.0, ow + 4.0, oh + 4.0, outerR + 1.5, bulge);
        cr.setSourceRGBA(1.0, 1.0, 1.0, 0.85);
        cr.setLineWidth(1.4);
        cr.stroke();
    }

    // Inner portrait rim highlight
    _roundedRectPath(cr, cx - 0.5, cy - 0.5, cw + 1, ch + 1, innerR + 0.5, innerR + 0.5, innerR + 0.5, innerR + 0.5);
    cr.setSourceRGBA(0.16, 0.34, 0.52, 0.56);
    cr.setLineWidth(1.0);
    cr.stroke();

    cr.$dispose();
}

export function paintFallbackAvatarSilhouette(area) {
    const [w, h] = area.get_surface_size();
    if (w < 16 || h < 16)
        return;
    const cr = area.get_context();
    const bg = new Cairo.LinearGradient(0, 0, 0, h);
    bg.addColorStopRGBA(0.0, 0.62, 0.84, 0.98, 1.0);
    bg.addColorStopRGBA(0.55, 0.22, 0.56, 0.86, 1.0);
    bg.addColorStopRGBA(1.0, 0.11, 0.35, 0.65, 1.0);
    cr.setSource(bg);
    cr.rectangle(0, 0, w, h);
    cr.fill();

    const cx = w * 0.5;
    cr.setSourceRGBA(0.95, 0.98, 1.0, 0.94);
    cr.arc(cx, h * 0.37, Math.min(w, h) * 0.18, 0, Math.PI * 2);
    cr.fill();

    cr.save();
    cr.translate(cx, h * 0.92);
    cr.scale(1.0, 0.68);
    cr.arc(0, 0, Math.min(w, h) * 0.36, Math.PI, Math.PI * 2);
    cr.closePath();
    cr.fill();
    cr.restore();

    cr.$dispose();
}

/**
 * 1:1 Cairo / BYOA 9-slice renderer for Win7 authui.dll UIFILE #12400 <RestrictedEdit>
 * (#11003 normal, #11002 hover, #11001 key-focus, #11000 disabled — borderthickness=4).
 */
export function paintWin7EditBox(engine, area, state) {
    const [w, h] = area.get_surface_size();
    if (w < 12 || h < 12)
        return;
    const cr = area.get_context();
    cr.setOperator(Cairo.Operator.CLEAR);
    cr.paint();
    cr.setOperator(Cairo.Operator.OVER);

    const spName = state.disabled
        ? 'edit-disabled.png'
        : (state.hover
            ? (state.focus ? 'edit-focus.png' : 'edit-hover.png')
            : 'edit-normal.png');
    const surf = engine._loadPngSurface(spName) || engine._loadPngSurface('edit-normal.png');
    if (surf) {
        engine._drawNineSliceSurface(cr, surf, w, h, {
            left: 4,
            right: 4,
            top: 4,
            bottom: 4,
            scaleSlices: false,
        });
        cr.$dispose();
        return;
    }

    // Layer 1: Outer 1px translucent glass halo ring
    _roundedRectPath(cr, 0.5, 0.5, w - 1, h - 1, 2.5, 2.5, 2.5, 2.5);
    if (state.hover && !state.focus && !state.disabled)
        cr.setSourceRGBA(179 / 255, 229 / 255, 245 / 255, 0.70);
    else
        cr.setSourceRGBA(1.0, 1.0, 1.0, 0.50);
    cr.setLineWidth(1.0);
    cr.stroke();

    // Layer 2: Pure #FFFFFF interior fill (or 50% frosted white when disabled)
    _roundedRectPath(cr, 1.5, 1.5, w - 3, h - 3, 1.5, 1.5, 1.5, 1.5);
    cr.setSourceRGBA(1.0, 1.0, 1.0, state.disabled ? 0.50 : 1.0);
    cr.fillPreserve();

    // Layer 3: Crisp 1px structural border (#666666 normal/typing, #3C7FB1 hover, #2C628B hover+focus)
    if (state.hover && state.focus && !state.disabled)
        cr.setSourceRGBA(44 / 255, 98 / 255, 139 / 255, 1.0);
    else if (state.hover && !state.disabled)
        cr.setSourceRGBA(60 / 255, 127 / 255, 177 / 255, 1.0);
    else
        cr.setSourceRGBA(102 / 255, 102 / 255, 102 / 255, 1.0);
    cr.setLineWidth(1.0);
    cr.stroke();
    cr.$dispose();
}

/**
 * Renders Win7 yellow warning triangle (`imageres.dll` #84 via BYOA or crisp 1:1 OSS Cairo).
 */
export function paintWarningGlyph(engine, area) {
    const [w, h] = area.get_surface_size();
    if (w < 10 || h < 10)
        return;
    const cr = area.get_context();
    cr.setOperator(Cairo.Operator.CLEAR);
    cr.paint();
    cr.setOperator(Cairo.Operator.OVER);

    const surf = engine._loadPngSurface('glyph-warning.png');
    if (surf) {
        engine._drawCenteredSurface(cr, surf, w, h, w, h, 0, 0);
        cr.$dispose();
        return;
    }

    const cx = w * 0.5;
    const topY = h * 0.09;
    const botY = h * 0.90;
    const leftX = w * 0.09;
    const rightX = w * 0.91;

    cr.newSubPath();
    cr.moveTo(cx, topY);
    cr.lineTo(rightX, botY);
    cr.lineTo(leftX, botY);
    cr.closePath();

    const grad = new Cairo.LinearGradient(0, topY, 0, botY);
    grad.addColorStopRGBA(0.0, 1.0, 0.95, 0.54, 1.0);
    grad.addColorStopRGBA(0.5, 1.0, 0.83, 0.15, 1.0);
    grad.addColorStopRGBA(1.0, 0.90, 0.60, 0.0, 1.0);
    cr.setSource(grad);
    cr.fillPreserve();

    cr.setSourceRGBA(0.58, 0.38, 0.0, 0.95);
    cr.setLineWidth(Math.max(1.0, w * 0.055));
    cr.setLineJoin(Cairo.LineJoin.ROUND);
    cr.stroke();

    const barW = Math.max(1.6, w * 0.11);
    cr.setSourceRGBA(0.14, 0.12, 0.08, 0.96);
    cr.rectangle(cx - barW * 0.5, h * 0.35, barW, h * 0.30);
    cr.fill();
    cr.arc(cx, h * 0.76, barW * 0.60, 0, Math.PI * 2);
    cr.fill();
    cr.$dispose();
}

export function paintSubmitArrowButton(area, state, drawBackground = true) {
    const [w, h] = area.get_surface_size();
    if (w < 14 || h < 14)
        return;
    const cr = area.get_context();
    cr.setOperator(Cairo.Operator.CLEAR);
    cr.paint();
    cr.setOperator(Cairo.Operator.OVER);

    const hover = state.hover && !state.disabled;
    const active = state.active && !state.disabled;
    const alphaScale = state.disabled ? 0.52 : 1.0;
    const cx = w * 0.5;
    const cy = h * 0.5;
    const rad = Math.min(w, h) * 0.44;

    if (drawBackground) {
        cr.arc(cx, cy + 1.0, rad + 0.8, 0, Math.PI * 2);
        cr.setSourceRGBA(0.0, 0.06, 0.16, 0.32 * alphaScale);
        cr.fill();

        cr.save();
        cr.arc(cx, cy, rad, 0, Math.PI * 2);
        cr.clip();

        const bodyGrad = new Cairo.LinearGradient(0, cy - rad, 0, cy + rad);
        if (active) {
            bodyGrad.addColorStopRGBA(0.0, 0.24, 0.54, 0.80, 0.92 * alphaScale);
            bodyGrad.addColorStopRGBA(0.48, 0.10, 0.36, 0.66, 0.94 * alphaScale);
            bodyGrad.addColorStopRGBA(0.52, 0.05, 0.26, 0.54, 0.96 * alphaScale);
            bodyGrad.addColorStopRGBA(1.0, 0.16, 0.56, 0.86, 0.94 * alphaScale);
        } else if (hover) {
            bodyGrad.addColorStopRGBA(0.0, 0.76, 0.94, 1.0, 0.94 * alphaScale);
            bodyGrad.addColorStopRGBA(0.48, 0.32, 0.74, 0.98, 0.92 * alphaScale);
            bodyGrad.addColorStopRGBA(0.52, 0.12, 0.52, 0.90, 0.94 * alphaScale);
            bodyGrad.addColorStopRGBA(1.0, 0.38, 0.88, 1.0, 0.96 * alphaScale);
        } else {
            bodyGrad.addColorStopRGBA(0.0, 0.68, 0.86, 0.98, 0.84 * alphaScale);
            bodyGrad.addColorStopRGBA(0.48, 0.28, 0.60, 0.88, 0.82 * alphaScale);
            bodyGrad.addColorStopRGBA(0.52, 0.10, 0.42, 0.76, 0.86 * alphaScale);
            bodyGrad.addColorStopRGBA(1.0, 0.28, 0.72, 0.96, 0.88 * alphaScale);
        }
        cr.setSource(bodyGrad);
        cr.rectangle(cx - rad, cy - rad, rad * 2, rad * 2);
        cr.fill();

        const gloss = new Cairo.RadialGradient(cx, cy - rad * 0.52, rad * 0.08, cx, cy - rad * 0.35, rad * 0.92);
        gloss.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, (hover ? 0.68 : 0.52) * alphaScale);
        gloss.addColorStopRGBA(0.65, 1.0, 1.0, 1.0, 0.10 * alphaScale);
        gloss.addColorStopRGBA(1.0, 1.0, 1.0, 1.0, 0.0);
        cr.setSource(gloss);
        cr.arc(cx, cy - rad * 0.25, rad * 0.82, Math.PI, Math.PI * 2);
        cr.fill();
        cr.restore();

        cr.arc(cx, cy, rad, 0, Math.PI * 2);
        if (hover)
            cr.setSourceRGBA(0.52, 0.94, 1.0, 0.95);
        else
            cr.setSourceRGBA(0.06, 0.22, 0.42, 0.84 * alphaScale);
        cr.setLineWidth(1.1);
        cr.stroke();

        cr.arc(cx, cy, rad - 1.1, 0, Math.PI * 2);
        cr.setSourceRGBA(1.0, 1.0, 1.0, (hover ? 0.86 : 0.64) * alphaScale);
        cr.setLineWidth(1.0);
        cr.stroke();
    }

    // Crisp Win7 white right arrow (`→`)
    const shift = active ? 0.6 : 0.0;
    const ax = cx + shift;
    const ay = cy + shift;
    const s = rad * 0.56;

    const drawArrowPath = (ox, oy) => {
        const x0 = ax - s * 0.92 + ox;
        const xMid = ax + s * 0.04 + ox;
        const xTip = ax + s * 0.98 + ox;
        const stemH = s * 0.36;
        const headH = s * 0.92;
        cr.newSubPath();
        cr.moveTo(x0, ay - stemH + oy);
        cr.lineTo(xMid, ay - stemH + oy);
        cr.lineTo(xMid, ay - headH + oy);
        cr.lineTo(xTip, ay + oy);
        cr.lineTo(xMid, ay + headH + oy);
        cr.lineTo(xMid, ay + stemH + oy);
        cr.lineTo(x0, ay + stemH + oy);
        cr.closePath();
    };

    drawArrowPath(0, 1.0);
    cr.setSourceRGBA(0.02, 0.14, 0.32, 0.56 * alphaScale);
    cr.fill();

    drawArrowPath(0, 0);
    cr.setSourceRGBA(1.0, 1.0, 1.0, 0.98 * alphaScale);
    cr.fill();

    cr.$dispose();
}

export function paintWin7SpinnerRing(engine, area) {
    const [w, h] = area.get_surface_size();
    if (w < 12 || h < 12)
        return;
    const cr = area.get_context();
    cr.setOperator(Cairo.Operator.CLEAR);
    cr.paint();
    cr.setOperator(Cairo.Operator.OVER);

    const cx = w * 0.5;
    const cy = h * 0.5;
    const rad = Math.min(w, h) * 0.38;
    const strokeW = Math.max(2.6, Math.min(w, h) * 0.13);

    cr.arc(cx, cy, rad, 0, Math.PI * 2);
    cr.setSourceRGBA(0.68, 0.92, 1.0, 0.24);
    cr.setLineWidth(strokeW);
    cr.stroke();

    const steps = 20;
    const arcSpan = Math.PI * 1.58;
    cr.setLineCap(Cairo.LineCap.ROUND);
    for (let i = 0; i < steps; i++) {
        const t0 = i / steps;
        const t1 = (i + 1) / steps;
        const a0 = engine._spinnerPhase - arcSpan * (1 - t0);
        const a1 = engine._spinnerPhase - arcSpan * (1 - t1);
        const alpha = 0.08 + Math.pow(t1, 1.65) * 0.92;
        const r = 0.12 + t1 * 0.72;
        const g = 0.74 + t1 * 0.24;
        const b = 0.98 + t1 * 0.02;
        cr.arc(cx, cy, rad, a0, a1);
        cr.setSourceRGBA(r, g, b, alpha);
        cr.setLineWidth(strokeW);
        cr.stroke();
    }

    const headX = cx + Math.cos(engine._spinnerPhase) * rad;
    const headY = cy + Math.sin(engine._spinnerPhase) * rad;
    cr.arc(headX, headY, strokeW * 0.58, 0, Math.PI * 2);
    cr.setSourceRGBA(1.0, 1.0, 1.0, 0.96);
    cr.fill();

    cr.$dispose();
}

export function paintEaseOfAccessButton(area, state, drawBackground = true, drawGlyph = true) {
    const [w, h] = area.get_surface_size();
    if (w < 16 || h < 14)
        return;
    const cr = area.get_context();
    cr.setOperator(Cairo.Operator.CLEAR);
    cr.paint();
    cr.setOperator(Cairo.Operator.OVER);

    const r = 3.5;
    const active = state.active || state.menuOpen;
    const hover = state.hover || state.menuOpen;

    if (drawBackground) {
        cr.save();
        _roundedRectPath(cr, 1, 1, w - 2, h - 2, r, r, r, r);
        cr.clip();

        const topGrad = new Cairo.LinearGradient(0, 1, 0, h * 0.50);
        if (active) {
            topGrad.addColorStopRGBA(0.0, 0.56, 0.84, 0.98, 0.74);
            topGrad.addColorStopRGBA(1.0, 0.24, 0.58, 0.88, 0.66);
        } else if (hover) {
            topGrad.addColorStopRGBA(0.0, 0.82, 0.95, 1.0, 0.78);
            topGrad.addColorStopRGBA(1.0, 0.44, 0.78, 0.96, 0.64);
        } else {
            topGrad.addColorStopRGBA(0.0, 0.84, 0.92, 0.99, 0.58);
            topGrad.addColorStopRGBA(1.0, 0.52, 0.68, 0.86, 0.44);
        }
        cr.setSource(topGrad);
        cr.rectangle(1, 1, w - 2, h * 0.50);
        cr.fill();

        const botGrad = new Cairo.LinearGradient(0, h * 0.50, 0, h - 1);
        if (active) {
            botGrad.addColorStopRGBA(0.0, 0.08, 0.32, 0.62, 0.80);
            botGrad.addColorStopRGBA(1.0, 0.20, 0.62, 0.90, 0.76);
        } else if (hover) {
            botGrad.addColorStopRGBA(0.0, 0.14, 0.48, 0.84, 0.74);
            botGrad.addColorStopRGBA(1.0, 0.36, 0.82, 0.98, 0.80);
        } else {
            botGrad.addColorStopRGBA(0.0, 0.16, 0.32, 0.56, 0.56);
            botGrad.addColorStopRGBA(1.0, 0.40, 0.72, 0.92, 0.64);
        }
        cr.setSource(botGrad);
        cr.rectangle(1, h * 0.50, w - 2, h * 0.50);
        cr.fill();
        cr.restore();

        _roundedRectPath(cr, 0.5, 0.5, w - 1, h - 1, r, r, r, r);
        cr.setSourceRGBA(hover ? 0.52 : 0.06, hover ? 0.94 : 0.18, hover ? 1.0 : 0.36, hover ? 0.95 : 0.78);
        cr.setLineWidth(1.0);
        cr.stroke();

        _roundedRectPath(cr, 1.5, 1.5, w - 3, h - 3, r - 1, r - 1, r - 1, r - 1);
        cr.setSourceRGBA(1.0, 1.0, 1.0, hover ? 0.92 : 0.76);
        cr.setLineWidth(1.0);
        cr.stroke();
    }

    if (drawGlyph) {
        const cx = w * 0.5;
        const cy = h * 0.5;
        const rad = Math.min(w, h) * 0.33;

        cr.arc(cx, cy, rad, 0, Math.PI * 2);
        cr.setSourceRGBA(0.08, 0.38, 0.78, 0.90);
        cr.fill();

        cr.setSourceRGBA(1.0, 1.0, 1.0, 0.96);
        cr.setLineWidth(1.5);
        cr.arc(cx, cy, rad, 0, Math.PI * 2);
        cr.stroke();

        cr.setLineWidth(1.9);
        cr.arc(cx, cy, rad * 0.56, Math.PI * 0.08, Math.PI * 0.62);
        cr.stroke();
        cr.arc(cx, cy, rad * 0.56, Math.PI * 0.78, Math.PI * 1.32);
        cr.stroke();
        cr.arc(cx, cy, rad * 0.56, Math.PI * 1.48, Math.PI * 1.92);
        cr.stroke();

        cr.arc(cx, cy, 1.7, 0, Math.PI * 2);
        cr.fill();
    }

    cr.$dispose();
}

export function paintPowerSplitSegment(area, isArrowCap, state, drawBackground = true, drawGlyph = true) {
    const [w, h] = area.get_surface_size();
    if (w < 12 || h < 14)
        return;
    const cr = area.get_context();
    cr.setOperator(Cairo.Operator.CLEAR);
    cr.paint();
    cr.setOperator(Cairo.Operator.OVER);

    const r = 3.5;
    const rTL = isArrowCap ? 0 : r;
    const rBL = isArrowCap ? 0 : r;
    const rTR = isArrowCap ? r : 0;
    const rBR = isArrowCap ? r : 0;

    const hover = state.hover || state.menuOpen;
    const active = state.active || state.menuOpen;

    if (drawBackground) {
        cr.save();
        _roundedRectPath(cr, isArrowCap ? 0 : 1, 1, w - 1, h - 2, rTL, rTR, rBR, rBL);
        cr.clip();

        const topGrad = new Cairo.LinearGradient(0, 1, 0, h * 0.50);
        if (active) {
            topGrad.addColorStopRGBA(0.0, 0.84, 0.42, 0.38, 0.95);
            topGrad.addColorStopRGBA(1.0, 0.60, 0.20, 0.16, 0.95);
        } else if (hover) {
            topGrad.addColorStopRGBA(0.0, 1.0, 0.78, 0.74, 0.97);
            topGrad.addColorStopRGBA(1.0, 0.88, 0.36, 0.32, 0.96);
        } else {
            topGrad.addColorStopRGBA(0.0, 0.94, 0.74, 0.72, 0.90);
            topGrad.addColorStopRGBA(1.0, 0.74, 0.44, 0.42, 0.86);
        }
        cr.setSource(topGrad);
        cr.rectangle(0, 1, w, h * 0.50);
        cr.fill();

        const botGrad = new Cairo.LinearGradient(0, h * 0.50, 0, h - 1);
        if (active) {
            botGrad.addColorStopRGBA(0.0, 0.42, 0.06, 0.05, 0.96);
            botGrad.addColorStopRGBA(1.0, 0.64, 0.16, 0.12, 0.96);
        } else if (hover) {
            botGrad.addColorStopRGBA(0.0, 0.76, 0.10, 0.08, 0.96);
            botGrad.addColorStopRGBA(1.0, 0.96, 0.36, 0.24, 0.96);
        } else {
            botGrad.addColorStopRGBA(0.0, 0.46, 0.09, 0.08, 0.93);
            botGrad.addColorStopRGBA(1.0, 0.76, 0.22, 0.19, 0.92);
        }
        cr.setSource(botGrad);
        cr.rectangle(0, h * 0.50, w, h * 0.50);
        cr.fill();
        cr.restore();

        _roundedRectPath(cr, 0.5, 0.5, w - 1, h - 1, rTL, rTR, rBR, rBL);
        cr.setSourceRGBA(hover ? 1.0 : 0.26, hover ? 0.74 : 0.05, hover ? 0.70 : 0.04, hover ? 0.95 : 0.82);
        cr.setLineWidth(1.0);
        cr.stroke();

        _roundedRectPath(
            cr,
            isArrowCap ? 1.0 : 1.5,
            1.5,
            w - 2.5,
            h - 3,
            Math.max(0, rTL - 1),
            Math.max(0, rTR - 1),
            Math.max(0, rBR - 1),
            Math.max(0, rBL - 1)
        );
        cr.setSourceRGBA(1.0, 0.90, 0.88, hover ? 0.92 : 0.76);
        cr.setLineWidth(1.0);
        cr.stroke();

        if (isArrowCap) {
            cr.setSourceRGBA(1.0, 0.86, 0.84, 0.48);
            cr.setLineWidth(1.0);
            cr.moveTo(0.5, 2.0);
            cr.lineTo(0.5, h - 2.0);
            cr.stroke();
        } else {
            cr.setSourceRGBA(0.22, 0.02, 0.02, 0.65);
            cr.setLineWidth(1.0);
            cr.moveTo(w - 0.5, 2.0);
            cr.lineTo(w - 0.5, h - 2.0);
            cr.stroke();
        }
    }

    if (drawGlyph) {
        const cx = w * 0.5;
        const cy = h * 0.5;
        if (!isArrowCap) {
            const pr = Math.min(w, h) * 0.24;
            cr.setLineCap(Cairo.LineCap.ROUND);
            cr.setLineWidth(2.1);
            cr.setSourceRGBA(0.18, 0.02, 0.02, 0.65);
            cr.arc(cx, cy + 1.2, pr, -Math.PI * 0.26, Math.PI * 1.26);
            cr.stroke();
            cr.moveTo(cx, cy - pr * 1.15 + 1.2);
            cr.lineTo(cx, cy - pr * 0.10 + 1.2);
            cr.stroke();

            cr.setSourceRGBA(1.0, 1.0, 1.0, 0.98);
            cr.arc(cx, cy + 0.4, pr, -Math.PI * 0.26, Math.PI * 1.26);
            cr.stroke();
            cr.moveTo(cx, cy - pr * 1.15 + 0.4);
            cr.lineTo(cx, cy - pr * 0.10 + 0.4);
            cr.stroke();
        } else {
            const tw = Math.min(w, h) * 0.17;
            const th = tw * 0.78;
            cr.newSubPath();
            cr.moveTo(cx, cy - th + 0.8);
            cr.lineTo(cx + tw, cy + th + 0.8);
            cr.lineTo(cx - tw, cy + th + 0.8);
            cr.closePath();
            cr.setSourceRGBA(0.18, 0.02, 0.02, 0.60);
            cr.fill();

            cr.newSubPath();
            cr.moveTo(cx, cy - th);
            cr.lineTo(cx + tw, cy + th);
            cr.lineTo(cx - tw, cy + th);
            cr.closePath();
            cr.setSourceRGBA(1.0, 1.0, 1.0, 0.98);
            cr.fill();
        }
    }

    cr.$dispose();
}

export function paintBrandFallbackEmblem(area) {
    const [w, h] = area.get_surface_size();
    if (w < 16 || h < 16)
        return;
    const cr = area.get_context();
    cr.setOperator(Cairo.Operator.CLEAR);
    cr.paint();
    cr.setOperator(Cairo.Operator.OVER);

    const gap = Math.max(2, w * 0.08);
    const pw = (w - gap * 3) * 0.5;
    const ph = (h - gap * 3) * 0.5;
    const panes = [
        { x: gap, y: gap + 1.0, c1: [0.96, 0.36, 0.20, 0.92], c2: [0.80, 0.18, 0.10, 0.92] },
        { x: gap * 2 + pw, y: gap + 2.2, c1: [0.56, 0.84, 0.24, 0.92], c2: [0.34, 0.66, 0.12, 0.92] },
        { x: gap - 0.8, y: gap * 2 + ph + 1.0, c1: [0.22, 0.68, 0.96, 0.92], c2: [0.10, 0.44, 0.80, 0.92] },
        { x: gap * 2 + pw - 0.8, y: gap * 2 + ph + 2.2, c1: [1.0, 0.84, 0.20, 0.92], c2: [0.92, 0.62, 0.08, 0.92] },
    ];

    for (const p of panes) {
        cr.save();
        _roundedRectPath(cr, p.x, p.y, pw, ph, 2.2, 2.2, 2.2, 2.2);
        const grad = new Cairo.LinearGradient(p.x, p.y, p.x, p.y + ph);
        grad.addColorStopRGBA(0.0, ...p.c1);
        grad.addColorStopRGBA(1.0, ...p.c2);
        cr.setSource(grad);
        cr.fillPreserve();
        cr.setSourceRGBA(1.0, 1.0, 1.0, 0.42);
        cr.setLineWidth(0.9);
        cr.stroke();
        cr.restore();
    }

    cr.$dispose();
}

export function paintWin7GlassButtonPlate(engine, area, state) {
    const [w, h] = area.get_surface_size();
    if (w < 8 || h < 8)
        return;
    const cr = area.get_context();
    cr.setOperator(Cairo.Operator.CLEAR);
    cr.paint();
    cr.setOperator(Cairo.Operator.OVER);

    const spName = state.active
        ? 'btn-glass-pressed.png'
        : ((state.hover && state.focus)
            ? 'btn-glass-hover-focus.png'
            : (state.hover ? 'btn-glass-hover.png' : (state.focus ? 'btn-glass-focus.png' : 'btn-glass-normal.png')));
    const surf = engine._loadPngSurface(spName) || engine._loadPngSurface('btn-glass-normal.png');
    if (surf) {
        engine._drawNineSliceSurface(cr, surf, w, h, { left: 5, right: 5, top: 4, bottom: 4 });
        cr.$dispose();
        return;
    }

    // 1:1 Open-source Aero7 Win7 GenericButton fallback
    const r = 3.5;
    cr.save();
    _roundedRectPath(cr, 1, 1, w - 2, h - 2, r, r, r, r);
    cr.clip();
    const topGrad = new Cairo.LinearGradient(0, 1, 0, h * 0.50);
    if (state.active) {
        topGrad.addColorStopRGBA(0.0, 0.36, 0.62, 0.84, 0.72);
        topGrad.addColorStopRGBA(1.0, 0.14, 0.40, 0.68, 0.72);
    } else if (state.hover) {
        topGrad.addColorStopRGBA(0.0, 0.74, 0.92, 1.0, 0.76);
        topGrad.addColorStopRGBA(1.0, 0.36, 0.72, 0.94, 0.66);
    } else {
        topGrad.addColorStopRGBA(0.0, 0.62, 0.82, 0.98, 0.48);
        topGrad.addColorStopRGBA(1.0, 0.26, 0.52, 0.78, 0.42);
    }
    cr.setSource(topGrad);
    cr.rectangle(1, 1, w - 2, h * 0.50);
    cr.fill();

    const botGrad = new Cairo.LinearGradient(0, h * 0.50, 0, h - 1);
    if (state.active) {
        botGrad.addColorStopRGBA(0.0, 0.05, 0.22, 0.46, 0.82);
        botGrad.addColorStopRGBA(1.0, 0.14, 0.44, 0.74, 0.78);
    } else if (state.hover) {
        botGrad.addColorStopRGBA(0.0, 0.08, 0.40, 0.74, 0.76);
        botGrad.addColorStopRGBA(1.0, 0.28, 0.76, 0.98, 0.80);
    } else {
        botGrad.addColorStopRGBA(0.0, 0.07, 0.26, 0.52, 0.58);
        botGrad.addColorStopRGBA(1.0, 0.18, 0.48, 0.76, 0.62);
    }
    cr.setSource(botGrad);
    cr.rectangle(1, h * 0.50, w - 2, h * 0.50);
    cr.fill();
    cr.restore();

    _roundedRectPath(cr, 0.5, 0.5, w - 1, h - 1, r, r, r, r);
    cr.setSourceRGBA(state.hover || state.focus ? 0.56 : 0.08, state.hover || state.focus ? 0.94 : 0.22, state.hover || state.focus ? 1.0 : 0.40, 0.90);
    cr.setLineWidth(1.0);
    cr.stroke();

    _roundedRectPath(cr, 1.5, 1.5, w - 3, h - 3, r - 1, r - 1, r - 1, r - 1);
    cr.setSourceRGBA(1.0, 1.0, 1.0, state.hover ? 0.88 : 0.68);
    cr.setLineWidth(1.0);
    cr.stroke();
    cr.$dispose();
}

export function buildGlassCapsuleButton(engine, { text, minW, height, fontSize, styleClass, onClick }) {
    const btnState = { hover: false, active: false, focus: false };

    const content = new St.Widget({
        layout_manager: new Clutter.BinLayout(),
        style: `min-width: ${minW}px; min-height: ${height}px;`,
    });

    const bgCanvas = new St.DrawingArea({
        x_expand: true,
        y_expand: true,
    });
    bgCanvas.connect('repaint', (area) => paintWin7GlassButtonPlate(engine, area, btnState));
    content.add_child(bgCanvas);

    const label = new St.Label({
        style_class: `${styleClass}-label`,
        text,
        x_align: Clutter.ActorAlign.CENTER,
        y_align: Clutter.ActorAlign.CENTER,
        style: [
            `font-size: ${fontSize}px;`,
            'font-weight: 400;',
            'color: #FFFFFF;',
            'padding: 0 26px;',
            'text-shadow: 0 1px 2px rgba(0, 16, 40, 0.54);',
        ].join(' '),
    });
    content.add_child(label);

    const buildBtnStyle = () => {
        const parts = [
            'padding: 0;',
            'border: none;',
            'border-radius: 3px;',
            'background-color: transparent;',
            'background-gradient-direction: none;',
            `min-width: ${minW}px;`,
            `height: ${height}px;`,
        ];
        if (btnState.hover || btnState.focus)
            parts.push('box-shadow: 0 0 8px rgba(71, 220, 255, 0.72);');
        else
            parts.push('box-shadow: none;');
        return parts.join(' ');
    };

    let lastBtnStyle = buildBtnStyle();
    const btn = new St.Button({
        style_class: styleClass,
        reactive: true,
        can_focus: true,
        track_hover: true,
        child: content,
        style: lastBtnStyle,
    });

    const sync = () => {
        if (btn.is_finalized?.())
            return;
        btnState.hover = Boolean(btn.hover);
        btnState.focus = Boolean(btn.has_key_focus?.());
        const nextStyle = buildBtnStyle();
        if (nextStyle !== lastBtnStyle) {
            lastBtnStyle = nextStyle;
            btn.set_style(nextStyle);
        }
        safeQueueRepaint(bgCanvas, engine);
    };
    btn.connect('notify::hover', () => sync());
    btn.connect('key-focus-in', () => sync());
    btn.connect('key-focus-out', () => sync());
    btn.connect('button-press-event', () => {
        btnState.active = true;
        sync();
        return Clutter.EVENT_PROPAGATE;
    });
    btn.connect('button-release-event', () => {
        btnState.active = false;
        sync();
        return Clutter.EVENT_PROPAGATE;
    });
    btn.connect('leave-event', () => {
        btnState.active = false;
        sync();
        return Clutter.EVENT_PROPAGATE;
    });
    btn.connect('notify::mapped', () => {
        if (!btn.mapped) {
            btnState.active = false;
            btnState.hover = false;
            btnState.focus = false;
        } else {
            sync();
        }
    });
    btn.connect('clicked', () => {
        btnState.active = false;
        sync();
        if (typeof onClick === 'function')
            onClick();
    });
    return btn;
}

// === SPRITE-FIRST AVATAR FRAME BUILDER ===

export function buildFramedAvatarWidget(engine, user, {
    size,
    visSize = null,
    frameOffX = 0,
    frameOffY = 0,
    cutoutX,
    cutoutY,
    cutoutSize,
    effectiveScale = 1.0,
    variant = 'large',
    state = 'normal',
    empty = false,
}) {
    const boxSize = visSize || size;
    const wrap = new St.Widget({
        style_class: variant === 'tile' ? 'aero7-logon-tile-avatar-wrap' : 'aero7-lock-avatar-wrap',
        layout_manager: new Clutter.FixedLayout(),
        width: boxSize,
        height: boxSize,
        clip_to_allocation: false,
        x_align: Clutter.ActorAlign.CENTER,
        y_align: Clutter.ActorAlign.CENTER,
        style: `width: ${boxSize}px; height: ${boxSize}px; background-color: transparent; background-gradient-direction: none; border: none; box-shadow: none;`,
    });

    // When `empty === true` (Win7 "Other User" mode), leave interior 100% transparent so aurora wallpaper shows through.
    if (!empty) {
        const photoX = cutoutX - frameOffX - 1;
        const photoY = cutoutY - frameOffY - 1;
        const photoSize = cutoutSize + 2;
        const faceUri = _resolveUserFaceUri(user, engine._mode === 'gdm');
        if (faceUri) {
            const faceWidget = new St.Widget({
                style_class: 'aero7-lock-avatar-photo',
                x: photoX,
                y: photoY,
                width: photoSize,
                height: photoSize,
                style: [
                    `width: ${photoSize}px;`,
                    `height: ${photoSize}px;`,
                    `border-radius: ${Math.max(2, Math.round(photoSize * 0.03))}px;`,
                    `background-image: url("${_escapeCssUri(faceUri)}");`,
                    `background-size: ${photoSize}px ${photoSize}px;`,
                    'background-repeat: no-repeat;',
                ].join(' '),
            });
            wrap.add_child(faceWidget);
        } else {
            const fallbackCanvas = new St.DrawingArea({
                x: photoX,
                y: photoY,
                width: photoSize,
                height: photoSize,
            });
            fallbackCanvas.connect('repaint', (area) => paintFallbackAvatarSilhouette(area));
            wrap.add_child(fallbackCanvas);
        }
    }

    const resolveFrameSurface = (st, surfaceW = 0) => {
        if (variant === 'tile') {
            const name = st === 'active'
                ? 'tile-frame-active.png'
                : (st === 'hover'
                    ? 'tile-frame-hover.png'
                    : (st === 'selected' ? 'tile-frame-selected.png' : 'tile-frame-normal.png'));
            return engine._loadPngSurface(name) || engine._loadPngSurface('tile-frame-normal.png');
        }
        const physicalSize = Math.max(surfaceW, Math.round(size * (effectiveScale || 1.0)));
        const preferred = physicalSize >= 210 ? 'avatar-frame-125.png' : 'avatar-frame-100.png';
        const alt = physicalSize >= 210 ? 'avatar-frame-100.png' : 'avatar-frame-125.png';
        return engine._loadPngSurface(preferred) || engine._loadPngSurface(alt);
    };

    const frameState = { current: state };
    const bezelCanvas = new St.DrawingArea({
        style_class: 'aero7-lock-avatar-bezel',
        x: -frameOffX,
        y: -frameOffY,
        width: size,
        height: size,
        reactive: false,
    });
    bezelCanvas.connect('repaint', (area) => {
        const [w, h] = area.get_surface_size();
        const surf = resolveFrameSurface(frameState.current, w);
        if (surf) {
            if (w < 8 || h < 8)
                return;
            const cr = area.get_context();
            cr.setOperator(Cairo.Operator.CLEAR);
            cr.paint();
            cr.setOperator(Cairo.Operator.OVER);
            const sw = surf.getWidth?.() || 0;
            const sh = surf.getHeight?.() || 0;
            if (sw > 0 && sh > 0) {
                cr.scale(w / sw, h / sh);
                cr.setSourceSurface(surf, 0, 0);
                cr.paint();
            }
            cr.$dispose();
            return;
        }
        paintPillowAvatarFrame(area, { variant, state: frameState.current });
    });
    wrap.add_child(bezelCanvas);
    wrap._setFrameState = (nextState) => {
        if (frameState.current === nextState || bezelCanvas.is_finalized?.())
            return;
        frameState.current = nextState;
        safeQueueRepaint(bezelCanvas, engine);
    };

    return wrap;
}

// === MULTI-MONITOR CRISP AURORA BACKGROUND (ZERO BLUR / ZERO DIM) ===

export function clearBackgroundChildBlurs(engine, child) {
    if (!child || child.is_finalized?.() || engine._injectedActors.has(child))
        return;
    const effects = [];
    try {
        const namedFx = child.get_effect?.('blur');
        if (namedFx)
            effects.push(namedFx);
        const allFx = child.get_effects?.();
        if (Array.isArray(allFx)) {
            for (const fx of allFx) {
                if (fx && !effects.includes(fx) && ('radius' in fx || 'sigma' in fx))
                    effects.push(fx);
            }
        }
    } catch (err) {
        _logOnce('inspect-blur', err, 'Failed to inspect background blur effects');
    }

    for (const fx of effects) {
        const prop = 'radius' in fx ? 'radius' : ('sigma' in fx ? 'sigma' : null);
        if (!engine._modifiedBlurs.has(fx)) {
            engine._modifiedBlurs.set(fx, {
                prop,
                origBlur: prop ? fx[prop] : null,
                origBrightness: fx.brightness,
            });
        }
        try {
            if (prop)
                fx[prop] = 0;
            if ('brightness' in fx)
                fx.brightness = 1.0;
        } catch (err) {
            _logOnce('zero-blur', err, 'Failed to neutralize background blur');
        }
    }
}

export function raiseBackdropActorsTopmost(engine, bgGroup) {
    if (!bgGroup || bgGroup.is_finalized?.())
        return;
    for (const actor of engine._backdropActors) {
        if (!actor || actor.is_finalized?.())
            continue;
        try {
            if (actor.get_parent?.() === bgGroup)
                bgGroup.set_child_above_sibling?.(actor, null);
        } catch (err) {
            _logOnce('raise-backdrop', err, 'Failed to keep aurora backdrop topmost in bgGroup');
        }
    }
}

export function applyCrispAuroraBackground(engine, dialog, forceRebuild) {
    const bgGroup = dialog._backgroundGroup;
    if (bgGroup && !bgGroup.is_finalized?.()) {
        engine._watchBackgroundGroup?.(bgGroup);
        if (typeof bgGroup.get_children === 'function') {
            for (const child of bgGroup.get_children())
                clearBackgroundChildBlurs(engine, child);
        }
    }

    if (forceRebuild && engine._backdropActors.length > 0) {
        for (const actor of engine._backdropActors) {
            engine._injectedActors.delete(actor);
            try {
                if (!actor.is_finalized?.())
                    actor.destroy();
            } catch (err) {
                _logOnce('destroy-backdrop', err, 'Failed to destroy previous backdrop');
            }
        }
        engine._backdropActors.length = 0;
    }

    if (engine._backdropActors.length > 0) {
        raiseBackdropActorsTopmost(engine, bgGroup);
        return;
    }

    const wallUri = resolveLogonWallpaperUri();
    const escaped = wallUri ? _escapeCssUri(wallUri) : null;
    const fallbackBgStyle = [
        'background-gradient-direction: vertical;',
        'background-gradient-start: #0B4D8C;',
        'background-gradient-end: #08294F;',
    ].join(' ');

    const mountTarget = bgGroup && !bgGroup.is_finalized?.()
        ? bgGroup
        : engine._resolveOverlayParent(dialog);
    if (!mountTarget || mountTarget.is_finalized?.())
        return;

    const insertBelowDialog = mountTarget !== bgGroup && dialog.get_parent?.() === mountTarget;
    let originX = 0;
    let originY = 0;
    if (insertBelowDialog && typeof mountTarget.get_transformed_position === 'function') {
        try {
            const [mx, my] = mountTarget.get_transformed_position();
            if (Number.isFinite(mx))
                originX = mx;
            if (Number.isFinite(my))
                originY = my;
        } catch (_e) {
            originX = 0;
            originY = 0;
        }
    }
    const hasParentOffset = insertBelowDialog && (Math.abs(originX) > 0.5 || Math.abs(originY) > 0.5);

    const monitors = _getAllMonitors();
    for (let idx = 0; idx < monitors.length; idx++) {
        const mon = monitors[idx];
        if (!mon)
            continue;
        const monIndex = Number.isInteger(mon.index) ? mon.index : idx;
        const monW = Math.max(1, mon.width);
        const monH = Math.max(1, mon.height);
        const bgStyle = escaped
            ? [
                'background-color: #0B3A6E;',
                `background-image: url("${escaped}");`,
                `background-size: ${monW}px ${monH}px;`,
                'background-repeat: no-repeat;',
            ].join(' ')
            : fallbackBgStyle;
        const bgActor = new St.Widget({
            style_class: 'aero7-lock-aurora-backdrop',
            x: Math.round(mon.x - originX),
            y: Math.round(mon.y - originY),
            width: monW,
            height: monH,
            reactive: false,
            style: bgStyle,
        });
        if (!hasParentOffset && typeof Layout?.MonitorConstraint === 'function' && monIndex >= 0) {
            try {
                bgActor.add_constraint?.(new Layout.MonitorConstraint({ index: monIndex }));
            } catch (err) {
                _logOnce('bg-monitor-constraint', err, 'Failed to attach MonitorConstraint to aurora backdrop');
            }
        }
        if (insertBelowDialog)
            mountTarget.insert_child_below(bgActor, dialog);
        else
            mountTarget.add_child(bgActor);
        engine._trackInjected(bgActor);
        engine._backdropActors.push(bgActor);
    }

    if (bgGroup && !bgGroup.is_finalized?.())
        raiseBackdropActorsTopmost(engine, bgGroup);
}
