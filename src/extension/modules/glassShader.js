// Aero7 Glass - True Crystal Aero Glass Shaders + Real-Time Mutter Background Blur
// Targets GNOME Shell 47-49 (Mutter / Clutter-17 / Cogl-17)

import Clutter from 'gi://Clutter';
import Cogl from 'gi://Cogl';
import GObject from 'gi://GObject';
import Shell from 'gi://Shell';
import St from 'gi://St';

export function hexToRgbNormalized(hex) {
    const clean = (hex || '#1D4E7A').replace('#', '').trim();
    if (clean.length !== 6)
        return [0.114, 0.306, 0.478];
    const r = parseInt(clean.slice(0, 2), 16) / 255.0;
    const g = parseInt(clean.slice(2, 4), 16) / 255.0;
    const b = parseInt(clean.slice(4, 6), 16) / 255.0;
    if (Number.isNaN(r) || Number.isNaN(g) || Number.isNaN(b))
        return [0.114, 0.306, 0.478];
    return [r, g, b];
}

export function rgbToCss(rgb, alpha = 1.0) {
    const r = Math.round(Math.max(0, Math.min(1, rgb[0])) * 255);
    const g = Math.round(Math.max(0, Math.min(1, rgb[1])) * 255);
    const b = Math.round(Math.max(0, Math.min(1, rgb[2])) * 255);
    return `rgba(${r}, ${g}, ${b}, ${alpha.toFixed(3)})`;
}

// Pre-allocated reusable GObject.Value containers to eliminate per-frame GJS->C GC pressure
const _floatGVal = new GObject.Value();
_floatGVal.init(GObject.TYPE_FLOAT);

function setFloatUniform(effect, name, val) {
    _floatGVal.set_float(Number(val));
    effect.set_uniform_value(name, _floatGVal);
}

/**
 * Shell-surface Crystal Aero Glass Shader (Taskbar, Start Menu, Previews, Clock Flyout).
 * Designed for low-opacity smoky crystal translucency so real-time blurred wallpaper glows through,
 * with wide, cinema-scale diagonal glass refraction bands (no harsh repeating stripes),
 * crisp 1px dark outer hairline + 1px bright white inner bevel, and classic upper-half gloss horizon.
 *
 * Single-pass composition mode (`hasBlur = true`): attaches directly after Shell.BlurEffect on the
 * same actor and composites glass sheen + SDF rounded-corner clip over the blurred texture in one pass,
 * avoiding a redundant second full-size sheen actor / offscreen FBO.
 */
export const AeroGlassShaderEffect = GObject.registerClass(
class AeroGlassShaderEffect extends Clutter.ShaderEffect {
    _init(params = {}) {
        const fragType = Cogl.ShaderType?.FRAGMENT ?? Clutter.ShaderType?.FRAGMENT_SHADER ?? 1;
        super._init({ shader_type: fragType });

        this._tint = hexToRgbNormalized(params.tintHex || '#246BB2');
        this._opacity = params.opacity ?? 0.34;
        this._streakIntensity = params.streakIntensity ?? 0.30;
        this._width = 1920.0;
        this._height = 40.0;
        this._glossSplit = params.glossSplit ?? 0.47;
        this._rimStrength = params.rimStrength ?? 0.78;
        this._radius = params.radius ?? 0.0;
        this._hasBlur = params.hasBlur ? 1.0 : 0.0;
        this._isTaskbar = params.isTaskbar ? 1.0 : 0.0;
        this._warnedOnce = false;

        this._texBound = false;
        this._styleDirty = true;
        this._sizeDirty = true;

        this.set_shader_source(`
            uniform sampler2D tex;
            uniform float u_tint_r;
            uniform float u_tint_g;
            uniform float u_tint_b;
            uniform float u_opacity;
            uniform float u_streak;
            uniform float u_width;
            uniform float u_height;
            uniform float u_gloss_split;
            uniform float u_rim;
            uniform float u_radius;
            uniform float u_has_blur;
            uniform float u_taskbar;

            float sdRoundedBox(vec2 p, vec2 b, float r) {
                vec2 q = abs(p) - b + vec2(r);
                return length(max(q, vec2(0.0))) + min(max(q.x, q.y), 0.0) - r;
            }

            void main() {
                vec2 uv = cogl_tex_coord_in[0].st;
                vec2 sz = vec2(max(1.0, u_width), max(1.0, u_height));
                vec2 px = uv * sz;

                float shapeAlpha = 1.0;
                float outerEdgeDark = 0.0;
                float innerEdgeWhite = 0.0;

                if (u_radius > 0.5) {
                    float dist = sdRoundedBox(px - sz * 0.5, sz * 0.5, u_radius);
                    shapeAlpha = 1.0 - smoothstep(-0.75, 0.75, dist);
                    if (shapeAlpha < 0.005) {
                        cogl_color_out = vec4(0.0);
                        return;
                    }
                    outerEdgeDark = smoothstep(-1.5, -0.3, dist) * (1.0 - smoothstep(-0.2, 0.6, dist));
                    innerEdgeWhite = smoothstep(-2.6, -1.7, dist) * (1.0 - smoothstep(-1.4, -0.7, dist)) * u_rim;
                } else {
                    outerEdgeDark = 1.0 - smoothstep(0.6, 1.4, px.y);
                    innerEdgeWhite = smoothstep(0.7, 1.2, px.y) * (1.0 - smoothstep(1.8, 2.6, px.y)) * u_rim;
                }

                vec4 bg = (u_has_blur > 0.5) ? texture2D(tex, uv) : vec4(0.0);
                vec3 tint = vec3(u_tint_r, u_tint_g, u_tint_b);

                if (u_taskbar > 0.5) {
                    // Authentic Windows 7 Taskbar DWM smoked translucent crystal glass:
                    // Deep smoky tint + silky top-to-bottom sheen (NO harsh 50% milky stripe) +
                    // crisp 2px top glass bevel, keeping true premultiplied alpha so Shell.BlurEffect shines through.
                    float tintLuma = dot(tint, vec3(0.299, 0.587, 0.114));
                    float tintScale = mix(0.68, 0.44, smoothstep(0.30, 0.68, tintLuma));
                    vec3 tbBase = mix(vec3(0.03, 0.08, 0.14), tint * tintScale, 0.66);

                    float topSheen = pow(clamp(1.0 - uv.y, 0.0, 1.0), 2.1) * 0.14;
                    float upperSoft = smoothstep(0.62, 0.04, uv.y) * 0.05;
                    float bottomBounce = smoothstep(0.78, 1.0, uv.y) * 0.03;

                    float d = (px.x * 0.00095) + (px.y * 0.0040);
                    float fd = fract(d);
                    float w1 = smoothstep(0.08, 0.24, fd) * (1.0 - smoothstep(0.24, 0.44, fd));
                    float w2 = smoothstep(0.56, 0.65, fd) * (1.0 - smoothstep(0.65, 0.80, fd));
                    float streaks = (w1 * 0.22 + w2 * 0.14) * u_streak;

                    vec3 rgb = tbBase + vec3(0.92, 0.97, 1.0) * (topSheen + upperSoft + streaks + bottomBounce);
                    rgb += vec3(1.0) * (innerEdgeWhite * 0.78);
                    rgb = mix(rgb, vec3(0.01, 0.04, 0.09), outerEdgeDark * 0.86);
                    rgb = clamp(rgb, 0.0, 1.0);

                    float alpha = clamp(
                        u_opacity * 0.94 + topSheen * 0.22 + streaks * 0.18 + innerEdgeWhite * 0.56 + outerEdgeDark * 0.54,
                        0.22,
                        0.86
                    );

                    vec4 glassPremul = vec4(rgb * alpha, alpha);
                    vec4 composed = (u_has_blur > 0.5)
                        ? (glassPremul + bg * (1.0 - alpha))
                        : glassPremul;
                    cogl_color_out = composed * shapeAlpha * cogl_color_in;
                } else {
                    // Preserved Start Menu & Popup Crystal Aero Glass Shader (exact match for 9e3af605 Start Menu!)
                    vec3 smokyBase = mix(vec3(0.08, 0.18, 0.30), tint, 0.76);

                    float upperHalf = smoothstep(u_gloss_split + 0.03, u_gloss_split - 0.03, uv.y);
                    float topGlow = pow(1.0 - uv.y, 2.1) * 0.28;
                    float horizonSheen = upperHalf * (0.16 + topGlow);
                    float bottomBounce = smoothstep(0.76, 1.0, uv.y) * 0.09;

                    float d = (px.x * 0.00105) + (px.y * 0.0042);
                    float fd = fract(d);
                    float w1 = smoothstep(0.08, 0.22, fd) * (1.0 - smoothstep(0.22, 0.42, fd));
                    float w2 = smoothstep(0.56, 0.64, fd) * (1.0 - smoothstep(0.64, 0.78, fd));
                    float streaks = (w1 * 0.44 + w2 * 0.28) * u_streak;

                    vec3 rgb = smokyBase + vec3(1.0) * (horizonSheen + streaks + bottomBounce + innerEdgeWhite * 0.90);
                    rgb = mix(rgb, vec3(0.03, 0.09, 0.16), outerEdgeDark * 0.82);
                    rgb = clamp(rgb, 0.0, 1.0);

                    float alpha = clamp(
                        u_opacity + horizonSheen * 0.32 + streaks * 0.26 + innerEdgeWhite * 0.56 + outerEdgeDark * 0.46,
                        0.14,
                        0.86
                    );

                    vec4 glassPremul = vec4(rgb * alpha, alpha);
                    vec4 composed = (u_has_blur > 0.5)
                        ? (glassPremul + bg * (1.0 - alpha))
                        : glassPremul;
                    cogl_color_out = composed * shapeAlpha * cogl_color_in;
                }
            }
        `);
    }

    updateParams({ tintHex, opacity, streakIntensity, glossSplit, rimStrength, radius, hasBlur }) {
        let changed = false;
        if (tintHex !== undefined) {
            const next = hexToRgbNormalized(tintHex);
            if (next[0] !== this._tint[0] || next[1] !== this._tint[1] || next[2] !== this._tint[2]) {
                this._tint = next;
                changed = true;
            }
        }
        if (opacity !== undefined && opacity !== this._opacity) {
            this._opacity = opacity;
            changed = true;
        }
        if (streakIntensity !== undefined && streakIntensity !== this._streakIntensity) {
            this._streakIntensity = streakIntensity;
            changed = true;
        }
        if (glossSplit !== undefined && glossSplit !== this._glossSplit) {
            this._glossSplit = glossSplit;
            changed = true;
        }
        if (rimStrength !== undefined && rimStrength !== this._rimStrength) {
            this._rimStrength = rimStrength;
            changed = true;
        }
        if (radius !== undefined && radius !== this._radius) {
            this._radius = radius;
            changed = true;
        }
        if (hasBlur !== undefined) {
            const hb = hasBlur ? 1.0 : 0.0;
            if (hb !== this._hasBlur) {
                this._hasBlur = hb;
                changed = true;
            }
        }
        if (changed) {
            this._styleDirty = true;
            this.queue_repaint();
        }
    }

    vfunc_paint_target(node, paintContext) {
        try {
            const actor = this.get_actor();
            if (actor) {
                const [w, h] = actor.get_size();
                if (w > 0 && h > 0 && (w !== this._width || h !== this._height)) {
                    this._width = w;
                    this._height = h;
                    this._sizeDirty = true;
                }
            }
            if (!this._texBound) {
                this.set_uniform_value('tex', 0);
                this._texBound = true;
            }
            if (this._styleDirty) {
                setFloatUniform(this, 'u_tint_r', this._tint[0]);
                setFloatUniform(this, 'u_tint_g', this._tint[1]);
                setFloatUniform(this, 'u_tint_b', this._tint[2]);
                setFloatUniform(this, 'u_opacity', this._opacity);
                setFloatUniform(this, 'u_streak', this._streakIntensity);
                setFloatUniform(this, 'u_gloss_split', this._glossSplit);
                setFloatUniform(this, 'u_rim', this._rimStrength);
                setFloatUniform(this, 'u_radius', this._radius);
                setFloatUniform(this, 'u_has_blur', this._hasBlur);
                setFloatUniform(this, 'u_taskbar', this._isTaskbar);
                this._styleDirty = false;
            }
            if (this._sizeDirty) {
                setFloatUniform(this, 'u_width', this._width);
                setFloatUniform(this, 'u_height', this._height);
                this._sizeDirty = false;
            }
        } catch (e) {
            if (!this._warnedOnce) {
                this._warnedOnce = true;
                logError(e, '[Aero7-Glass] Shell shader uniform warning');
            }
        }
        super.vfunc_paint_target(node, paintContext);
    }
});

/**
 * Phase 2 Window-Level Screen-Space Parallax Crystal Aero Glass Shader (48px headerbar band).
 * Fused single-pass shader: attaches directly after Shell.BlurEffect on the headerbar blur layer,
 * performing SDF rounded-corner clipping + screen-space parallax streaks + glass compositing
 * in a single offscreen pass (eliminates both AeroCornerClipEffect and the separate sheen actor).
 */
export const AeroWindowGlassShaderEffect = GObject.registerClass(
class AeroWindowGlassShaderEffect extends Clutter.ShaderEffect {
    _init(params = {}) {
        const fragType = Cogl.ShaderType?.FRAGMENT ?? Clutter.ShaderType?.FRAGMENT_SHADER ?? 1;
        super._init({ shader_type: fragType });

        this._tint = hexToRgbNormalized(params.tintHex || '#1D4E7A');
        this._opacity = params.opacity ?? 0.26;
        this._streak = params.streakIntensity ?? 0.30;
        this._focused = params.focused ? 1.0 : 0.0;
        this._hasBlur = params.hasBlur ? 1.0 : 0.0;
        this._winX = 0;
        this._winY = 0;
        this._winW = 600;
        this._winH = 48;
        this._monX = params.monX ?? 0;
        this._monY = params.monY ?? 0;
        this._screenW = params.screenW ?? 2560;
        this._screenH = params.screenH ?? 1440;
        this._radius = 7.0;
        this._topOnly = 1.0;
        this._warnedOnce = false;

        this._texBound = false;
        this._styleDirty = true;
        this._posDirty = true;
        this._geomDirty = true;

        this.set_shader_source(`
            uniform sampler2D tex;
            uniform float u_tint_r;
            uniform float u_tint_g;
            uniform float u_tint_b;
            uniform float u_opacity;
            uniform float u_streak;
            uniform float u_focused;
            uniform float u_has_blur;
            uniform float u_win_x;
            uniform float u_win_y;
            uniform float u_win_w;
            uniform float u_win_h;
            uniform float u_mon_x;
            uniform float u_mon_y;
            uniform float u_screen_w;
            uniform float u_screen_h;
            uniform float u_radius;
            uniform float u_top_only;

            void main() {
                vec2 uv = cogl_tex_coord_in[0].st;
                vec2 sz = vec2(max(1.0, u_win_w), max(1.0, u_win_h));
                vec2 px = uv * sz;

                // Anti-aliased SDF rounded corners (top-only for 48px headerbar strip, or all 4 sides)
                float shapeAlpha = 1.0;
                float innerEdgeWhite = 0.0;
                if (u_radius > 0.5) {
                    vec2 halfSz = sz * 0.5;
                    float dy = (u_top_only > 0.5) ? max(0.0, halfSz.y - px.y) : abs(px.y - halfSz.y);
                    vec2 q = vec2(abs(px.x - halfSz.x), dy) - halfSz + vec2(u_radius);
                    float dist = length(max(q, vec2(0.0))) + min(max(q.x, q.y), 0.0) - u_radius;
                    shapeAlpha = 1.0 - smoothstep(-0.75, 0.25, dist);
                    if (shapeAlpha < 0.005) {
                        cogl_color_out = vec4(0.0);
                        return;
                    }
                    innerEdgeWhite = smoothstep(-2.4, -1.5, dist) * (1.0 - smoothstep(-1.1, -0.4, dist)) * 0.55;
                } else {
                    innerEdgeWhite = smoothstep(0.6, 1.2, px.y) * (1.0 - smoothstep(1.8, 2.6, px.y)) * 0.55;
                }

                vec4 bg = (u_has_blur > 0.5) ? texture2D(tex, uv) : vec4(0.0);

                // Monitor-local screen-space diagonal light refraction streaks
                // Anchored to the active monitor's origin (u_mon_x, u_mon_y) and normalized by
                // geometric-mean span sqrt(w*h) so 16:9 stays bit-identical while secondary,
                // portrait, and ultrawide displays keep consistent streak angle with zero stretching.
                vec2 localPos = (vec2(u_win_x, u_win_y) - vec2(u_mon_x, u_mon_y)) + px;
                float refSpan = max(1.0, sqrt(max(1.0, u_screen_w) * max(1.0, u_screen_h)));
                vec2 suv = localPos / refSpan;
                float diag = fract(suv.x * 1.875 + suv.y * 2.0666667);
                float s1 = smoothstep(0.06, 0.18, diag) * (1.0 - smoothstep(0.18, 0.36, diag));
                float s2 = smoothstep(0.52, 0.60, diag) * (1.0 - smoothstep(0.60, 0.74, diag));
                float streaks = (s1 * 0.50 + s2 * 0.32) * u_streak * mix(0.32, 1.0, u_focused);

                // Pixel-locked Aero glass upper specular horizon (y = 0..30px, consistent for any window height!)
                float upperGloss = smoothstep(32.0, 22.0, px.y) * 0.20;
                float topRim = smoothstep(0.6, 1.2, px.y) * (1.0 - smoothstep(1.8, 2.8, px.y)) * 0.78;
                float rimGlow = max(innerEdgeWhite, topRim);

                // Focused: luminous icy sapphire crystal; Unfocused: airy frosted pale ice
                vec3 activeTint = mix(vec3(0.52, 0.74, 0.94), vec3(u_tint_r, u_tint_g, u_tint_b), 0.44);
                vec3 inactiveTint = vec3(0.84, 0.90, 0.96);
                vec3 tint = mix(inactiveTint, activeTint, u_focused);

                vec3 glassRgb = tint * 0.80 + vec3(1.0) * (upperGloss + streaks + rimGlow * 0.82);
                glassRgb = clamp(glassRgb, 0.0, 1.0);

                float alphaScale = mix(0.75, 1.0, u_focused);
                float outAlpha = clamp(
                    (u_opacity * alphaScale) + upperGloss * 0.24 + streaks * 0.36 + rimGlow * 0.42,
                    0.12,
                    0.74
                );

                vec4 glassPremul = vec4(glassRgb * outAlpha, outAlpha);
                vec4 composed = (u_has_blur > 0.5)
                    ? (glassPremul + bg * (1.0 - outAlpha))
                    : glassPremul;
                cogl_color_out = composed * shapeAlpha * cogl_color_in;
            }
        `);
    }

    updateState(opts = {}) {
        let styleChanged = false;
        let posChanged = false;
        let geomChanged = false;

        if (opts.tintHex !== undefined) {
            const next = hexToRgbNormalized(opts.tintHex);
            if (next[0] !== this._tint[0] || next[1] !== this._tint[1] || next[2] !== this._tint[2]) {
                this._tint = next;
                styleChanged = true;
            }
        }
        if (opts.opacity !== undefined && opts.opacity !== this._opacity) {
            this._opacity = opts.opacity;
            styleChanged = true;
        }
        if (opts.streakIntensity !== undefined && opts.streakIntensity !== this._streak) {
            this._streak = opts.streakIntensity;
            styleChanged = true;
        }
        if (opts.focused !== undefined) {
            const f = opts.focused ? 1.0 : 0.0;
            if (f !== this._focused) {
                this._focused = f;
                styleChanged = true;
            }
        }
        if (opts.hasBlur !== undefined) {
            const hb = opts.hasBlur ? 1.0 : 0.0;
            if (hb !== this._hasBlur) {
                this._hasBlur = hb;
                styleChanged = true;
            }
        }
        if (opts.winX !== undefined && opts.winX !== this._winX) {
            this._winX = opts.winX;
            posChanged = true;
        }
        if (opts.winY !== undefined && opts.winY !== this._winY) {
            this._winY = opts.winY;
            posChanged = true;
        }
        if (opts.winW !== undefined) {
            const nw = Math.max(1, opts.winW);
            if (nw !== this._winW) {
                this._winW = nw;
                geomChanged = true;
            }
        }
        if (opts.winH !== undefined) {
            const nh = Math.max(1, opts.winH);
            if (nh !== this._winH) {
                this._winH = nh;
                geomChanged = true;
            }
        }
        if (opts.monX !== undefined && opts.monX !== this._monX) {
            this._monX = opts.monX;
            geomChanged = true;
        }
        if (opts.monY !== undefined && opts.monY !== this._monY) {
            this._monY = opts.monY;
            geomChanged = true;
        }
        if (opts.screenW !== undefined) {
            const sw = Math.max(1, opts.screenW);
            if (sw !== this._screenW) {
                this._screenW = sw;
                geomChanged = true;
            }
        }
        if (opts.screenH !== undefined) {
            const sh = Math.max(1, opts.screenH);
            if (sh !== this._screenH) {
                this._screenH = sh;
                geomChanged = true;
            }
        }
        if (opts.radius !== undefined && opts.radius !== this._radius) {
            this._radius = opts.radius;
            geomChanged = true;
        }
        if (opts.topOnly !== undefined) {
            const nt = opts.topOnly ? 1.0 : 0.0;
            if (nt !== this._topOnly) {
                this._topOnly = nt;
                geomChanged = true;
            }
        }

        if (styleChanged) this._styleDirty = true;
        if (posChanged) this._posDirty = true;
        if (geomChanged) this._geomDirty = true;

        if (styleChanged || posChanged || geomChanged)
            this.queue_repaint();
    }

    invalidateUniforms() {
        this._texBound = false;
        this._styleDirty = true;
        this._posDirty = true;
        this._geomDirty = true;
        this.queue_repaint();
    }

    vfunc_paint_target(node, paintContext) {
        try {
            if (!this._texBound) {
                this.set_uniform_value('tex', 0);
                this._texBound = true;
            }
            if (this._styleDirty) {
                setFloatUniform(this, 'u_tint_r', this._tint[0]);
                setFloatUniform(this, 'u_tint_g', this._tint[1]);
                setFloatUniform(this, 'u_tint_b', this._tint[2]);
                setFloatUniform(this, 'u_opacity', this._opacity);
                setFloatUniform(this, 'u_streak', this._streak);
                setFloatUniform(this, 'u_focused', this._focused);
                setFloatUniform(this, 'u_has_blur', this._hasBlur);
                this._styleDirty = false;
            }
            if (this._posDirty) {
                setFloatUniform(this, 'u_win_x', this._winX);
                setFloatUniform(this, 'u_win_y', this._winY);
                this._posDirty = false;
            }
            if (this._geomDirty) {
                setFloatUniform(this, 'u_win_w', this._winW);
                setFloatUniform(this, 'u_win_h', this._winH);
                setFloatUniform(this, 'u_mon_x', this._monX);
                setFloatUniform(this, 'u_mon_y', this._monY);
                setFloatUniform(this, 'u_screen_w', this._screenW);
                setFloatUniform(this, 'u_screen_h', this._screenH);
                setFloatUniform(this, 'u_radius', this._radius);
                setFloatUniform(this, 'u_top_only', this._topOnly);
                this._geomDirty = false;
            }
        } catch (e) {
            if (!this._warnedOnce) {
                this._warnedOnce = true;
                logError(e, '[Aero7-Glass] Window shader uniform warning');
            }
        }
        super.vfunc_paint_target(node, paintContext);
    }
});

/**
 * Clean SDF rounded-corner alpha mask (kept for backward compatibility / fallback if needed).
 */
export const AeroCornerClipEffect = GObject.registerClass(
class AeroCornerClipEffect extends Clutter.ShaderEffect {
    _init(radius = 7.0, topOnly = true) {
        const fragType = Cogl.ShaderType?.FRAGMENT ?? Clutter.ShaderType?.FRAGMENT_SHADER ?? 1;
        super._init({ shader_type: fragType });
        this._width = 600.0;
        this._height = 48.0;
        this._radius = radius;
        this._topOnly = topOnly ? 1.0 : 0.0;
        this._warnedOnce = false;
        this._texBound = false;
        this._dirty = true;

        this.set_shader_source(`
            uniform sampler2D tex;
            uniform float u_width;
            uniform float u_height;
            uniform float u_radius;
            uniform float u_top_only;

            void main() {
                vec2 uv = cogl_tex_coord_in[0].st;
                vec4 c = texture2D(tex, uv);
                if (u_radius <= 0.5) {
                    cogl_color_out = c * cogl_color_in;
                    return;
                }
                vec2 sz = vec2(max(1.0, u_width), max(1.0, u_height));
                vec2 px = uv * sz;
                vec2 halfSz = sz * 0.5;
                float dy = (u_top_only > 0.5) ? max(0.0, halfSz.y - px.y) : abs(px.y - halfSz.y);
                vec2 q = vec2(abs(px.x - halfSz.x), dy) - halfSz + vec2(u_radius);
                float dist = length(max(q, vec2(0.0))) + min(max(q.x, q.y), 0.0) - u_radius;
                float mask = 1.0 - smoothstep(-0.75, 0.25, dist);
                cogl_color_out = c * mask * cogl_color_in;
            }
        `);
    }

    updateBounds(w, h, radius, topOnly = true) {
        const nw = Math.max(1.0, w);
        const nh = Math.max(1.0, h);
        const nt = topOnly ? 1.0 : 0.0;
        if (this._width === nw && this._height === nh && this._radius === radius && this._topOnly === nt)
            return;
        this._width = nw;
        this._height = nh;
        this._radius = radius;
        this._topOnly = nt;
        this._dirty = true;
        this.queue_repaint();
    }

    vfunc_paint_target(node, paintContext) {
        try {
            if (!this._texBound) {
                this.set_uniform_value('tex', 0);
                this._texBound = true;
            }
            if (this._dirty) {
                setFloatUniform(this, 'u_width', this._width);
                setFloatUniform(this, 'u_height', this._height);
                setFloatUniform(this, 'u_radius', this._radius);
                setFloatUniform(this, 'u_top_only', this._topOnly);
                this._dirty = false;
            }
        } catch (e) {
            if (!this._warnedOnce) {
                this._warnedOnce = true;
                logError(e, '[Aero7-Glass] Corner clip shader uniform warning');
            }
        }
        super.vfunc_paint_target(node, paintContext);
    }
});

/**
 * Create a single-actor true frosted Aero glass backdrop for Shell chrome.
 * Chains Shell.BlurEffect(BACKGROUND) + AeroGlassShaderEffect directly on one St.Widget
 * to avoid redundant double-layer screen blending while delivering SDF anti-aliased rounded blur.
 * NOTE: blurLayer has a 2% alpha fill so Mutter 49 reliably paints the BACKGROUND blur pass!
 */
export function createGlassBackdrop(options = {}) {
    const {
        styleClass = 'aero7-glass-backdrop',
        blurRadius = 26,
        brightness = 0.92,
        tintHex = '#246BB2',
        opacity = 0.34,
        streakIntensity = 0.30,
        glossSplit = 0.47,
        rimStrength = 0.78,
        radius = 0.0,
        isTaskbar = false,
    } = options;

    const container = new St.Widget({
        style_class: styleClass,
        layout_manager: new Clutter.BinLayout(),
        x_expand: true,
        y_expand: true,
        reactive: false,
    });

    const blurRadiusStyle = radius > 0.5
        ? `background-color: rgba(255, 255, 255, 0.02); border-radius: ${Math.round(radius)}px;`
        : 'background-color: rgba(255, 255, 255, 0.02);';

    // Single fused layer: behind-actor Gaussian blur + GLSL glass sheen & SDF rounded clip
    const blurLayer = new St.Widget({
        style_class: 'aero7-glass-blur-layer',
        style: blurRadiusStyle,
        x_expand: true,
        y_expand: true,
        reactive: false,
    });

    const blurEffect = new Shell.BlurEffect({
        mode: Shell.BlurMode.BACKGROUND,
        radius: blurRadius,
        brightness,
    });
    blurEffect.enabled = blurRadius > 0;
    blurLayer.add_effect_with_name('aero7-bg-blur', blurEffect);
    container.add_child(blurLayer);

    let sheenLayer = blurLayer;
    let shaderEffect = null;
    try {
        shaderEffect = new AeroGlassShaderEffect({
            tintHex,
            opacity,
            streakIntensity,
            glossSplit,
            rimStrength,
            radius,
            hasBlur: blurRadius > 0,
            isTaskbar,
        });
        blurLayer.add_effect_with_name('aero7-glass-shader', shaderEffect);
    } catch (e) {
        logError(e, '[Aero7-Glass] GLSL shader unavailable, using CSS glass fallback');
        const rgb = hexToRgbNormalized(tintHex);
        sheenLayer = new St.Widget({
            style_class: 'aero7-glass-sheen-layer',
            style: `background-color: ${rgbToCss(rgb, opacity)}; border-radius: ${Math.round(radius)}px;`,
            x_expand: true,
            y_expand: true,
            reactive: false,
        });
        container.add_child(sheenLayer);
    }

    let destroyed = false;
    const updateGlass = (next = {}) => {
        if (destroyed)
            return;
        let nextHasBlur;
        if (next.blurRadius !== undefined) {
            blurEffect.radius = next.blurRadius;
            blurEffect.enabled = next.blurRadius > 0;
            nextHasBlur = next.blurRadius > 0;
        }
        if (next.brightness !== undefined)
            blurEffect.brightness = next.brightness;

        if (shaderEffect) {
            shaderEffect.updateParams({
                tintHex: next.tintHex,
                opacity: next.opacity,
                streakIntensity: next.streakIntensity,
                glossSplit: next.glossSplit,
                rimStrength: next.rimStrength,
                radius: next.radius,
                hasBlur: nextHasBlur,
            });
        } else if (next.tintHex !== undefined || next.opacity !== undefined) {
            const rgb = hexToRgbNormalized(next.tintHex ?? tintHex);
            sheenLayer.style = `background-color: ${rgbToCss(rgb, next.opacity ?? opacity)};`;
        }
    };

    container.connect('destroy', () => {
        destroyed = true;
        try {
            blurEffect.enabled = false;
            if (shaderEffect)
                shaderEffect.enabled = false;
            blurLayer.clear_effects?.();
        } catch (_e) {
            // Actor or effects already disposed
        }
    });

    return {
        actor: container,
        blurLayer,
        sheenLayer,
        blurEffect,
        shaderEffect,
        updateGlass,
    };
}

const APP_COLOR_HINTS = [
    ['aero7.explorer', [248, 198, 62]],
    ['aero7.taskmanager', [72, 224, 118]],
    ['aero7.photoviewer', [74, 178, 255]],
    ['aero7.calculator', [84, 196, 162]],
    ['aero7.notepad', [106, 208, 255]],
    ['aero7.run', [72, 188, 255]],
    ['aero7.controlpanel', [88, 176, 248]],
    ['aero7.gadgets', [96, 198, 255]],
    ['aero7.snippingtool', [236, 98, 88]],
    ['explorer', [248, 198, 62]],
    ['nautilus', [248, 198, 62]],
    ['files', [248, 198, 62]],
    ['firefox', [255, 134, 48]],
    ['chromium', [76, 166, 255]],
    ['chrome', [76, 166, 255]],
    ['terminal', [72, 188, 255]],
    ['console', [72, 188, 255]],
    ['ptyxis', [72, 188, 255]],
    ['control-center', [118, 196, 255]],
    ['settings', [118, 196, 255]],
    ['text-editor', [106, 208, 255]],
    ['gedit', [106, 208, 255]],
    ['libreoffice-writer', [54, 152, 245]],
    ['libreoffice-calc', [66, 206, 108]],
    ['libreoffice-impress', [245, 128, 56]],
    ['software', [92, 182, 255]],
    ['rhythmbox', [236, 108, 176]],
    ['videos', [168, 118, 248]],
    ['totem', [168, 118, 248]],
    ['calculator', [84, 196, 162]],
    ['system-monitor', [72, 224, 118]],
    ['taskmanager', [72, 224, 118]],
    ['taskmgr', [72, 224, 118]],
    ['code', [56, 168, 255]],
];

export function getAppHotTrackRgb(app) {
    const id = (app?.get_id?.() || app?.get_name?.() || 'app').toLowerCase();
    for (const [needle, rgb] of APP_COLOR_HINTS) {
        if (id.includes(needle))
            return rgb;
    }
    let hash = 0;
    for (let i = 0; i < id.length; i++)
        hash = ((hash << 5) - hash + id.charCodeAt(i)) | 0;
    const hue = Math.abs(hash) % 360;
    return hslToRgb(hue / 360, 0.82, 0.62);
}

function hslToRgb(h, s, l) {
    const hue2rgb = (p, q, t) => {
        if (t < 0) t += 1;
        if (t > 1) t -= 1;
        if (t < 1 / 6) return p + (q - p) * 6 * t;
        if (t < 1 / 2) return q;
        if (t < 2 / 3) return p + (q - p) * (2 / 3 - t) * 6;
        return p;
    };
    const q = l < 0.5 ? l * (1 + s) : l + s - l * s;
    const p = 2 * l - q;
    return [
        Math.round(hue2rgb(p, q, h + 1 / 3) * 255),
        Math.round(hue2rgb(p, q, h) * 255),
        Math.round(hue2rgb(p, q, h - 1 / 3) * 255),
    ];
}
