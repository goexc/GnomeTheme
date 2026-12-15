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

// Module-level static GLSL sources shared across all instances via Clutter.ShaderEffect.vfunc_get_static_shader_source().
// Compiling once per GObject class keeps total CoglPrograms constant (<= 3) and prevents
// Mutter/Cogl "Over 50 separate fragment/vertex shaders / programs have been generated" stalls.
const AERO_GLASS_FRAGMENT_SHADER = `
    uniform sampler2D tex;
    uniform float u_tint_r;
    uniform float u_tint_g;
    uniform float u_tint_b;
    uniform float u_opacity;
    uniform float u_streak;
    uniform float u_width;
    uniform float u_height;
    uniform float u_target_off_x;
    uniform float u_target_off_y;
    uniform float u_target_w;
    uniform float u_target_h;
    uniform float u_gloss_split;
    uniform float u_rim;
    uniform float u_radius;
    uniform float u_top_only;
    uniform float u_has_blur;
    uniform float u_taskbar;
    uniform float u_opaque_mode;
    uniform float u_vert_fade;

    float sdRoundedBox(vec2 p, vec2 b, float r) {
        vec2 q = abs(p) - b + vec2(r);
        return length(max(q, vec2(0.0))) + min(max(q.x, q.y), 0.0) - r;
    }

    void main() {
        vec2 uv = cogl_tex_coord_in[0].st;
        vec2 sz = vec2(max(1.0, u_width), max(1.0, u_height));
        // Map offscreen FBO texture coords back to exact actor-local pixel coordinates
        // so Shell.BlurEffect / Clutter.OffscreenEffect padding never shifts borders or overlaps neighbors
        vec2 targetSz = vec2(max(1.0, u_target_w), max(1.0, u_target_h));
        vec2 px = vec2(u_target_off_x, u_target_off_y) + uv * targetSz;
        vec2 localUv = clamp(px / sz, 0.0, 1.0);

        float shapeAlpha = 1.0;
        float outerEdgeDark = 0.0;
        float innerEdgeWhite = 0.0;

        if (u_radius > 0.5) {
            vec2 halfSz = sz * 0.5;
            vec2 p = px - halfSz;
            float effRadius = (u_top_only > 0.5 && p.y > 0.0) ? 0.0 : u_radius;
            float dist = sdRoundedBox(p, halfSz, effRadius);
            shapeAlpha = 1.0 - smoothstep(-0.55, 0.15, dist);
            if (shapeAlpha < 0.005) {
                cogl_color_out = vec4(0.0);
                return;
            }
            // Authentic Win7 Aero glass framing: crisp 1px dark outer hairline + 1px bright white inner bevel
            // on all 4 edges (topOnly keeps bottom corners 90 deg square while preserving symmetric bottom bevel)
            outerEdgeDark = smoothstep(-1.45, -0.35, dist) * (1.0 - smoothstep(-0.15, 0.55, dist));
            innerEdgeWhite = smoothstep(-2.45, -1.65, dist) * (1.0 - smoothstep(-1.35, -0.65, dist)) * u_rim;
        } else {
            if (px.x < 0.0 || px.x > sz.x || px.y < 0.0 || px.y > sz.y) {
                cogl_color_out = vec4(0.0);
                return;
            }
            outerEdgeDark = 1.0 - smoothstep(0.65, 1.25, px.y);
            innerEdgeWhite = smoothstep(0.80, 1.18, px.y) * (1.0 - smoothstep(1.85, 2.35, px.y)) * u_rim;
        }

        float useBlur = u_has_blur * (1.0 - u_opaque_mode);
        vec4 bg = (useBlur > 0.5) ? texture2D(tex, uv) : vec4(0.0);
        vec3 tint = vec3(u_tint_r, u_tint_g, u_tint_b);

        if (u_taskbar > 0.5) {
            // Authentic Windows 7 Taskbar clear light-smoked sky-blue crystal glass:
            // Reduced dark crush so bright aurora curves glow softly through (never a black/grey bar),
            // gentle top-bright to bottom-settled luster, and razor-sharp 1px dark + 1px ice-white top bevel.
            float tintLuma = dot(tint, vec3(0.299, 0.587, 0.114));
            float tintScale = mix(0.84, 0.64, smoothstep(0.32, 0.72, tintLuma));
            vec3 tbGlassBase = mix(vec3(0.15, 0.28, 0.42), tint * tintScale, 0.62);
            vec3 tbSolidBase = mix(vec3(0.24, 0.38, 0.54), tint * mix(0.86, 0.72, smoothstep(0.35, 0.78, tintLuma)), clamp(0.46 + u_opacity * 0.62, 0.46, 0.88));
            vec3 tbBase = mix(tbGlassBase, tbSolidBase, u_opaque_mode);

            float topSheen = pow(max(0.0001, clamp(1.0 - localUv.y, 0.0, 1.0)), 1.9) * mix(0.16, 0.20, u_opaque_mode);
            float upperSoft = smoothstep(0.68, 0.02, localUv.y) * mix(0.07, 0.10, u_opaque_mode);
            float lowerSettle = smoothstep(0.45, 1.0, localUv.y) * mix(0.08, 0.14, u_opaque_mode);
            float bottomBounce = smoothstep(0.84, 1.0, localUv.y) * mix(0.025, 0.045, u_opaque_mode);

            float d = (px.x * 0.00095) + (px.y * 0.0040);
            float fd = fract(d);
            float w1 = smoothstep(0.08, 0.24, fd) * (1.0 - smoothstep(0.24, 0.44, fd));
            float w2 = smoothstep(0.56, 0.65, fd) * (1.0 - smoothstep(0.65, 0.80, fd));
            float streaks = (w1 * 0.22 + w2 * 0.14) * u_streak * mix(1.0, 1.25, u_opaque_mode);

            vec3 rgb = tbBase * (1.0 - lowerSettle) + vec3(0.92, 0.97, 1.0) * (topSheen + upperSoft + streaks + bottomBounce);
            rgb = mix(rgb, vec3(0.94, 0.985, 1.0), clamp(innerEdgeWhite * 0.58, 0.0, 0.72));
            rgb = mix(rgb, vec3(0.015, 0.055, 0.11), outerEdgeDark * 0.84);
            rgb = clamp(rgb, 0.0, 1.0);

            float glassAlpha = clamp(
                u_opacity * 0.82 + topSheen * 0.16 + streaks * 0.15 + innerEdgeWhite * 0.36 + outerEdgeDark * 0.60,
                0.20,
                0.88
            );
            float alpha = mix(glassAlpha, 0.985, u_opaque_mode);

            vec4 glassPremul = vec4(rgb * alpha, alpha);
            vec4 composed = (useBlur > 0.5)
                ? (glassPremul + bg * (1.0 - alpha))
                : glassPremul;
            cogl_color_out = composed * shapeAlpha * cogl_color_in;
        } else {
            // Windows 7 Start Menu & Flyout Glass (M24 calibrated to Win7 SP1 DWM optics):
            // Luminous sapphire-sky translucent refractive glass with crisp bright inner specular bevel.
            float tintLuma = dot(tint, vec3(0.299, 0.587, 0.114));
            vec3 mutedTint = mix(vec3(tintLuma), tint, 0.64);
            vec3 smokyGlassBase = mix(vec3(0.11, 0.21, 0.34), mutedTint * 0.78, 0.58);
            vec3 solidTint = mix(vec3(tintLuma), tint, 0.72);
            vec3 smokySolidBase = mix(vec3(0.18, 0.30, 0.44), solidTint * 0.78, clamp(0.46 + u_opacity * 0.56, 0.46, 0.88));
            vec3 smokyBase = mix(smokyGlassBase, smokySolidBase, u_opaque_mode);

            float bgLuma = dot(bg.rgb, vec3(0.299, 0.587, 0.114));
            float bgMax = max(bg.r, max(bg.g, bg.b));
            float bgMin = min(bg.r, min(bg.g, bg.b));
            float bgChroma = bgMax - bgMin;
            float brightSmoke = smoothstep(0.52, 0.90, bgLuma)
                * (1.0 - smoothstep(0.10, 0.40, bgChroma) * 0.62)
                * useBlur;

            float upperHalf = smoothstep(u_gloss_split + 0.03, u_gloss_split - 0.03, localUv.y);
            float topGlow = pow(max(0.0001, clamp(1.0 - localUv.y, 0.0, 1.0)), 2.2) * mix(0.16, 0.21, u_opaque_mode);
            float horizonSheen = upperHalf * (mix(0.065, 0.095, u_opaque_mode) + topGlow);
            float bottomBounce = smoothstep(0.80, 1.0, localUv.y) * mix(0.05, 0.065, u_opaque_mode);

            float vertTopFrost = 0.0;
            float vertMidSmoke = 0.0;
            float vertBottomClear = 0.0;
            if (u_vert_fade > 0.5) {
                vertTopFrost = pow(max(0.0001, clamp(1.0 - localUv.y * 2.8, 0.0, 1.0)), 1.6) * mix(0.16, 0.20, u_opaque_mode);
                vertMidSmoke = smoothstep(0.05, 0.34, localUv.y) * (1.0 - smoothstep(0.50, 0.92, localUv.y));
                vertBottomClear = smoothstep(0.45, 1.0, localUv.y);
            }

            float d = (px.x * 0.00105) + (px.y * 0.0042);
            float fd = fract(d);
            float w1 = smoothstep(0.08, 0.22, fd) * (1.0 - smoothstep(0.22, 0.42, fd));
            float w2 = smoothstep(0.56, 0.64, fd) * (1.0 - smoothstep(0.64, 0.78, fd));
            float streaks = (w1 * 0.32 + w2 * 0.19) * u_streak * mix(1.0, 1.25, u_opaque_mode);

            vec3 effSmokyBase = mix(smokyBase, smokyBase * vec3(0.78, 0.84, 0.90), vertMidSmoke * 0.65);
            vec3 rgb = effSmokyBase + vec3(0.93, 0.97, 1.0) * (horizonSheen + vertTopFrost + streaks + bottomBounce);
            rgb = mix(rgb, vec3(0.96, 0.995, 1.0), clamp(innerEdgeWhite * 0.94, 0.0, 0.96));
            rgb = mix(rgb, vec3(0.015, 0.045, 0.095), outerEdgeDark * 0.92);
            rgb = clamp(rgb, 0.0, 1.0);

            float effBrightSmoke = brightSmoke * (1.0 - vertBottomClear * 0.50);
            float baseGlassAlpha = u_opacity * 0.88 + vertMidSmoke * 0.09 + effBrightSmoke * 0.17 + horizonSheen * 0.18 + streaks * 0.16;
            if (u_vert_fade > 0.5)
                baseGlassAlpha *= mix(1.0, 0.34, vertBottomClear) * (1.0 - vertTopFrost * 0.42);
            float glassAlpha = clamp(
                baseGlassAlpha + innerEdgeWhite * 0.58 + outerEdgeDark * 0.58,
                0.14,
                0.86
            );
            float alpha = mix(glassAlpha, 0.985, u_opaque_mode);

            vec4 bgFiltered = vec4(bg.rgb * mix(vec3(1.0), vec3(0.64, 0.72, 0.82), effBrightSmoke), bg.a);
            vec4 glassPremul = vec4(rgb * alpha, alpha);
            vec4 composed = (useBlur > 0.5)
                ? (glassPremul + bgFiltered * (1.0 - alpha))
                : glassPremul;
            cogl_color_out = composed * shapeAlpha * cogl_color_in;
        }
    }
`;

const AERO_WINDOW_GLASS_FRAGMENT_SHADER = `
    uniform sampler2D tex;
    uniform float u_tint_r;
    uniform float u_tint_g;
    uniform float u_tint_b;
    uniform float u_opacity;
    uniform float u_streak;
    uniform float u_focused;
    uniform float u_has_blur;
    uniform float u_opaque_mode;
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

        // Anti-aliased SDF rounded corners (top-only for 54px/88px headerbar strip, or all 4 sides)
        float shapeAlpha = 1.0;
        float innerEdgeWhite = 0.0;
        float innerBevelScale = mix(0.30, 0.72, u_focused);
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
            innerEdgeWhite = smoothstep(-2.4, -1.5, dist) * (1.0 - smoothstep(-1.1, -0.4, dist)) * innerBevelScale;
        } else {
            innerEdgeWhite = smoothstep(0.6, 1.2, px.y) * (1.0 - smoothstep(1.8, 2.6, px.y)) * innerBevelScale;
        }

        float useBlur = u_has_blur * (1.0 - u_opaque_mode);
        vec4 bg = (useBlur > 0.5) ? texture2D(tex, uv) : vec4(0.0);

        // Monitor-local screen-space diagonal light refraction streaks (Aero Streaks)
        vec2 localPos = (vec2(u_win_x, u_win_y) - vec2(u_mon_x, u_mon_y)) + px;
        float refSpan = max(1.0, sqrt(max(1.0, u_screen_w) * max(1.0, u_screen_h)));
        vec2 suv = localPos / refSpan;
        float diag = fract(suv.x * 1.875 + suv.y * 2.0666667);
        float s1 = smoothstep(0.05, 0.16, diag) * (1.0 - smoothstep(0.19, 0.35, diag));
        float s2 = smoothstep(0.49, 0.57, diag) * (1.0 - smoothstep(0.59, 0.72, diag));
        float s3 = smoothstep(0.77, 0.81, diag) * (1.0 - smoothstep(0.82, 0.88, diag));
        float streakFocus = mix(0.12, 1.0, u_focused);
        float streaks = (s1 * 0.82 + s2 * 0.52 + s3 * 0.24) * u_streak * streakFocus;

        // Aero glass upper specular horizon + crisp top white highlight
        float topSkylight = pow(max(0.0001, clamp(1.0 - px.y / 30.0, 0.0, 1.0)), 1.75) * mix(0.035, 0.18, u_focused);
        float upperHorizon = smoothstep(34.0, 20.0, px.y) * mix(0.045, 0.20, u_focused);
        float upperGloss = upperHorizon + topSkylight;
        float topRim = smoothstep(0.55, 1.15, px.y) * (1.0 - smoothstep(1.9, 2.8, px.y)) * mix(0.36, 0.94, u_focused);
        float rimGlow = max(innerEdgeWhite, topRim);

        // Focused: rich luminous crystal sapphire/ice-white glass;
        // Unfocused: gossamer pale silver-ice membrane
        vec3 userTint = vec3(u_tint_r, u_tint_g, u_tint_b);
        float userLuma = dot(userTint, vec3(0.299, 0.587, 0.114));
        vec3 activeTint = mix(vec3(0.34, 0.64, 0.93), userTint, 0.60);
        vec3 paleSilver = vec3(0.91, 0.925, 0.945);
        vec3 softNeutral = mix(vec3(userLuma), userTint, 0.15);
        vec3 inactiveTint = mix(paleSilver, mix(paleSilver, softNeutral, 0.25), 0.18);
        vec3 tint = mix(inactiveTint, activeTint, u_focused);

        float tintGain = mix(0.96, 0.86, u_focused);
        vec3 glassRgb = mix(tint * tintGain, vec3(0.94, 0.98, 1.0), clamp(upperGloss * 1.10, 0.0, 0.55));
        glassRgb = mix(glassRgb, vec3(0.97, 0.99, 1.0), clamp(streaks * 2.15, 0.0, 0.78));
        glassRgb = mix(glassRgb, vec3(1.0), clamp(rimGlow * mix(0.48, 0.95, u_focused), 0.0, 0.96));
        glassRgb = clamp(glassRgb, 0.0, 1.0);

        float alphaScale = mix(0.32, 1.14, u_focused);
        float glassAlpha = clamp(
            (u_opacity * alphaScale)
            + upperGloss * mix(0.10, 0.24, u_focused)
            + streaks * mix(0.20, 0.68, u_focused)
            + rimGlow * mix(0.22, 0.54, u_focused),
            0.06,
            0.78
        );
        float outAlpha = mix(glassAlpha, mix(0.92, 0.99, u_focused), u_opaque_mode);

        vec4 glassPremul = vec4(glassRgb * outAlpha, outAlpha);
        vec4 composed = (useBlur > 0.5)
            ? (glassPremul + bg * (1.0 - outAlpha))
            : glassPremul;
        cogl_color_out = composed * shapeAlpha * cogl_color_in;
    }
`;

const AERO_CORNER_CLIP_FRAGMENT_SHADER = `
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
`;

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
        this._topOnly = params.topOnly ? 1.0 : 0.0;
        this._hasBlur = params.hasBlur ? 1.0 : 0.0;
        this._isTaskbar = params.isTaskbar ? 1.0 : 0.0;
        this._opaqueMode = params.opaqueMode ? 1.0 : 0.0;
        this._verticalFade = params.verticalFade ? 1.0 : 0.0;
        this._warnedOnce = false;

        this._texBound = false;
        this._styleDirty = true;
        this._sizeDirty = true;
        this._targetOffX = 0.0;
        this._targetOffY = 0.0;
        this._targetW = 1920.0;
        this._targetH = 40.0;
        this._targetDirty = true;
        this._metricsDirty = true;
        this._watchedActor = null;
        this._watchedSignals = [];
    }

    vfunc_get_static_shader_source() {
        return AERO_GLASS_FRAGMENT_SHADER;
    }

    _disconnectWatchedActor() {
        if (this._watchedActor && this._watchedSignals.length > 0) {
            for (const id of this._watchedSignals) {
                try {
                    this._watchedActor.disconnect(id);
                } catch (_e) {
                    // Actor already disposed
                }
            }
        }
        this._watchedSignals = [];
        this._watchedActor = null;
    }

    vfunc_set_actor(actor) {
        this._disconnectWatchedActor();
        super.vfunc_set_actor(actor);
        this._metricsDirty = true;
        this._sizeDirty = true;
        if (!actor)
            return;

        this._watchedActor = actor;
        const markDirty = () => {
            this._metricsDirty = true;
        };
        for (const sig of ['notify::allocation', 'notify::size', 'notify::position', 'notify::resource-scale']) {
            try {
                const id = actor.connect(sig, markDirty);
                if (id)
                    this._watchedSignals.push(id);
            } catch (_e) {
                // Signal unavailable on this Clutter minor version
            }
        }
        try {
            const did = actor.connect('destroy', () => this._disconnectWatchedActor());
            if (did)
                this._watchedSignals.push(did);
        } catch (_e) {
            // Ignore
        }
    }

    destroy() {
        this._disconnectWatchedActor();
    }

    cleanup() {
        this._disconnectWatchedActor();
    }

    invalidateMetrics() {
        this._metricsDirty = true;
        this.queue_repaint();
    }

    updateParams({ tintHex, opacity, streakIntensity, glossSplit, rimStrength, radius, topOnly, hasBlur, opaqueMode, verticalFade }) {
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
        if (topOnly !== undefined) {
            const nt = topOnly ? 1.0 : 0.0;
            if (nt !== this._topOnly) {
                this._topOnly = nt;
                changed = true;
            }
        }
        if (hasBlur !== undefined) {
            const hb = hasBlur ? 1.0 : 0.0;
            if (hb !== this._hasBlur) {
                this._hasBlur = hb;
                this._metricsDirty = true;
                changed = true;
            }
        }
        if (opaqueMode !== undefined) {
            const om = opaqueMode ? 1.0 : 0.0;
            if (om !== this._opaqueMode) {
                this._opaqueMode = om;
                this._metricsDirty = true;
                changed = true;
            }
        }
        if (verticalFade !== undefined) {
            const vf = verticalFade ? 1.0 : 0.0;
            if (vf !== this._verticalFade) {
                this._verticalFade = vf;
                changed = true;
            }
        }
        if (changed) {
            this._styleDirty = true;
            this.queue_repaint();
        }
    }

    _resolveTargetMetrics(actor, w, h) {
        let offX = 0.0;
        let offY = 0.0;
        let targetW = w;
        let targetH = h;
        let detected = false;

        try {
            const [ax, ay] = actor.get_transformed_position();
            const [tw, th] = actor.get_transformed_size();
            const scaleX = (w > 0 && tw > 0) ? (tw / w) : 1.0;
            const scaleY = (h > 0 && th > 0) ? (th / h) : 1.0;

            if (typeof this.get_target_rect === 'function') {
                const res = this.get_target_rect();
                const ok = Array.isArray(res) ? res[0] : Boolean(res);
                const rect = Array.isArray(res) ? res[1] : res;
                if (ok && rect && rect.size && rect.size.width > 0 && rect.size.height > 0) {
                    const rx = rect.origin.x;
                    const ry = rect.origin.y;
                    const looksStage = (Math.abs(ax) > 16 || Math.abs(ay) > 16)
                        && (Math.abs(rx - ax) < Math.abs(rx) || Math.abs(ry - ay) < Math.abs(ry));
                    const candOffX = (looksStage ? (rx - ax) : rx) / scaleX;
                    const candOffY = (looksStage ? (ry - ay) : ry) / scaleY;
                    const candW = rect.size.width / scaleX;
                    const candH = rect.size.height / scaleY;
                    if (Math.abs(candOffX) > 0.25 || Math.abs(candOffY) > 0.25
                        || Math.abs(candW - w) > 0.25 || Math.abs(candH - h) > 0.25) {
                        offX = candOffX;
                        offY = candOffY;
                        targetW = candW;
                        targetH = candH;
                        detected = true;
                    }
                }
            }

            if (!detected && typeof actor.get_paint_box === 'function') {
                const [pbOk, pb] = actor.get_paint_box();
                if (pbOk && pb && (pb.x2 - pb.x1) > 0 && (pb.y2 - pb.y1) > 0) {
                    const candOffX = (pb.x1 - ax) / scaleX;
                    const candOffY = (pb.y1 - ay) / scaleY;
                    const candW = (pb.x2 - pb.x1) / scaleX;
                    const candH = (pb.y2 - pb.y1) / scaleY;
                    if (Math.abs(candOffX) > 0.25 || Math.abs(candOffY) > 0.25
                        || Math.abs(candW - w) > 0.25 || Math.abs(candH - h) > 0.25) {
                        offX = candOffX;
                        offY = candOffY;
                        targetW = candW;
                        targetH = candH;
                        detected = true;
                    }
                }
            }

            if (!detected && typeof this.get_texture === 'function') {
                const tex = this.get_texture();
                if (tex) {
                    const resScale = (typeof actor.get_resource_scale === 'function')
                        ? (actor.get_resource_scale() || 1.0)
                        : 1.0;
                    const texW = tex.get_width() / (scaleX * resScale);
                    const texH = tex.get_height() / (scaleY * resScale);
                    const extraX = texW - w;
                    const extraY = texH - h;
                    const stage = actor.get_stage?.();
                    const stageH = stage ? stage.height : 0;
                    if (extraX > 0.5 && extraX < 32) {
                        offX = -Math.ceil(extraX * 0.5);
                        targetW = texW;
                    }
                    if (extraY > 0.5 && extraY < 32) {
                        if (stageH > 0 && (ay + th) >= (stageH - 0.5) && extraY <= 2.5)
                            offY = -extraY;
                        else
                            offY = -Math.ceil(extraY * 0.5);
                        targetH = texH;
                    }
                }
            }
        } catch (_e) {
            // Keep actor-aligned defaults if stage geometry is unavailable
        }

        if (Math.abs(offX - this._targetOffX) > 0.05
            || Math.abs(offY - this._targetOffY) > 0.05
            || Math.abs(targetW - this._targetW) > 0.05
            || Math.abs(targetH - this._targetH) > 0.05) {
            this._targetOffX = offX;
            this._targetOffY = offY;
            this._targetW = targetW;
            this._targetH = targetH;
            this._targetDirty = true;
        }
    }

    vfunc_paint_target(node, paintContext) {
        try {
            const actor = this.get_actor();
            if (actor) {
                const [w, h] = actor.get_size();
                if (w > 0 && h > 0) {
                    if (w !== this._width || h !== this._height) {
                        this._width = w;
                        this._height = h;
                        this._sizeDirty = true;
                        this._metricsDirty = true;
                    }
                    if (this._metricsDirty) {
                        this._resolveTargetMetrics(actor, w, h);
                        this._metricsDirty = false;
                    }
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
                setFloatUniform(this, 'u_top_only', this._topOnly);
                setFloatUniform(this, 'u_has_blur', this._hasBlur);
                setFloatUniform(this, 'u_taskbar', this._isTaskbar);
                setFloatUniform(this, 'u_opaque_mode', this._opaqueMode);
                setFloatUniform(this, 'u_vert_fade', this._verticalFade);
                this._styleDirty = false;
            }
            if (this._sizeDirty) {
                setFloatUniform(this, 'u_width', this._width);
                setFloatUniform(this, 'u_height', this._height);
                this._sizeDirty = false;
            }
            if (this._targetDirty) {
                setFloatUniform(this, 'u_target_off_x', this._targetOffX);
                setFloatUniform(this, 'u_target_off_y', this._targetOffY);
                setFloatUniform(this, 'u_target_w', this._targetW);
                setFloatUniform(this, 'u_target_h', this._targetH);
                this._targetDirty = false;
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
 * Phase 2 Window-Level Screen-Space Parallax Crystal Aero Glass Shader (54px / 88px headerbar band).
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
        this._opaqueMode = params.opaqueMode ? 1.0 : 0.0;
        this._winX = 0;
        this._winY = 0;
        this._winW = 600;
        this._winH = 54;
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
    }

    vfunc_get_static_shader_source() {
        return AERO_WINDOW_GLASS_FRAGMENT_SHADER;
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
        if (opts.opaqueMode !== undefined) {
            const om = opts.opaqueMode ? 1.0 : 0.0;
            if (om !== this._opaqueMode) {
                this._opaqueMode = om;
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
                setFloatUniform(this, 'u_opaque_mode', this._opaqueMode);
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
        this._height = 54.0;
        this._radius = radius;
        this._topOnly = topOnly ? 1.0 : 0.0;
        this._warnedOnce = false;
        this._texBound = false;
        this._dirty = true;
    }

    vfunc_get_static_shader_source() {
        return AERO_CORNER_CLIP_FRAGMENT_SHADER;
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
        blurRadius = 10,
        brightness = 0.96,
        tintHex = '#246BB2',
        opacity = 0.34,
        streakIntensity = 0.30,
        glossSplit = 0.47,
        rimStrength = 0.78,
        radius = 0.0,
        topOnly = false,
        transparent = true,
        isTaskbar = false,
        verticalFade = false,
    } = options;

    let curTintHex = tintHex;
    let curOpacity = opacity;
    let curBlurRadius = blurRadius;
    let curRadius = radius;
    let curTopOnly = Boolean(topOnly);
    let curTransparent = Boolean(transparent);

    const buildRadiusCss = (r, tOnly) => {
        const px = Math.round(r);
        if (px <= 0)
            return '';
        return tOnly ? `border-radius: ${px}px ${px}px 0 0;` : `border-radius: ${px}px;`;
    };

    const container = new St.Widget({
        style_class: styleClass,
        layout_manager: new Clutter.BinLayout(),
        x_expand: true,
        y_expand: true,
        clip_to_allocation: true,
        reactive: false,
    });

    const blurRadiusStyle = `background-color: rgba(255, 255, 255, 0.02); ${buildRadiusCss(curRadius, curTopOnly)}`.trim();

    // Single fused layer: behind-actor Gaussian blur + GLSL glass sheen & SDF rounded clip
    const blurLayer = new St.Widget({
        style_class: 'aero7-glass-blur-layer',
        style: blurRadiusStyle,
        layout_manager: new Clutter.FixedLayout(),
        clip_to_allocation: true,
        x_expand: true,
        y_expand: true,
        reactive: false,
    });

    const initEffBlur = curTransparent ? curBlurRadius : 0;
    const blurEffect = new Shell.BlurEffect({
        mode: Shell.BlurMode.BACKGROUND,
        radius: initEffBlur,
        brightness,
    });
    blurEffect.enabled = initEffBlur > 0;
    blurLayer.add_effect_with_name('aero7-bg-blur', blurEffect);
    container.add_child(blurLayer);

    // M16.5: Optional static pre-blurred wallpaper backdrop layer for clean desktop idle state.
    // Uses Shell.BlurMode.ACTOR on a padded Clutter.Clone of the desktop wallpaper so Mutter skips
    // per-frame fullscreen BACKGROUND backbuffer readbacks when no windows overlap the bar.
    let staticMode = false;
    let staticClip = null;
    let staticClone = null;
    let staticBlurEffect = null;
    let staticSource = null;
    let staticSourceSigId = 0;

    const clearStaticWallpaper = () => {
        staticMode = false;
        if (staticSource && staticSourceSigId) {
            try { staticSource.disconnect(staticSourceSigId); } catch (_e) { /* ignore */ }
        }
        staticSource = null;
        staticSourceSigId = 0;
        if (staticBlurEffect) {
            try { staticBlurEffect.enabled = false; } catch (_e) { /* ignore */ }
        }
        if (staticClip && !staticClip.is_finalized?.()) {
            try { staticClip.clear_effects?.(); } catch (_e) { /* ignore */ }
            try { staticClip.destroy(); } catch (_e) { /* ignore */ }
        }
        staticClip = null;
        staticClone = null;
        staticBlurEffect = null;
    };

    let sheenLayer = blurLayer;
    let shaderEffect = null;
    try {
        shaderEffect = new AeroGlassShaderEffect({
            tintHex: curTintHex,
            opacity: curOpacity,
            streakIntensity,
            glossSplit,
            rimStrength,
            radius: curRadius,
            topOnly: curTopOnly,
            hasBlur: initEffBlur > 0,
            opaqueMode: !curTransparent,
            isTaskbar,
            verticalFade,
        });
        blurLayer.add_effect_with_name('aero7-glass-shader', shaderEffect);
    } catch (e) {
        logError(e, '[Aero7-Glass] GLSL shader unavailable, using CSS glass fallback');
        const rgb = hexToRgbNormalized(curTintHex);
        const fbAlpha = curTransparent ? curOpacity : 0.96;
        sheenLayer = new St.Widget({
            style_class: 'aero7-glass-sheen-layer',
            style: `background-color: ${rgbToCss(rgb, fbAlpha)}; ${buildRadiusCss(curRadius, curTopOnly)}`,
            x_expand: true,
            y_expand: true,
            reactive: false,
        });
        container.add_child(sheenLayer);
    }

    let destroyed = false;
    let suspended = false;
    const applySuspension = () => {
        if (destroyed)
            return;
        const effBlur = curTransparent ? curBlurRadius : 0;
        const useStatic = staticMode && !suspended && effBlur > 0 && staticClip && !staticClip.is_finalized?.();
        blurEffect.enabled = !suspended && !useStatic && effBlur > 0;
        if (staticBlurEffect && staticClip && !staticClip.is_finalized?.()) {
            staticBlurEffect.radius = effBlur;
            staticBlurEffect.enabled = useStatic;
            staticClip.visible = useStatic;
        }
        if (shaderEffect) {
            shaderEffect.enabled = !suspended;
            if (!suspended)
                shaderEffect.invalidateMetrics?.();
        }
    };

    const setSuspended = (nextSuspended) => {
        const flag = Boolean(nextSuspended);
        if (flag === suspended || destroyed)
            return;
        suspended = flag;
        applySuspension();
    };

    const setStaticWallpaperMode = (enabled, spec = null) => {
        if (destroyed)
            return;
        const effBlur = curTransparent ? curBlurRadius : 0;
        if (!enabled || !spec || !spec.source || spec.source.is_finalized?.() || effBlur <= 0) {
            const wasStatic = staticMode;
            clearStaticWallpaper();
            if (wasStatic) {
                applySuspension();
                shaderEffect?.invalidateMetrics?.();
            }
            return;
        }

        const pad = Math.max(8, Math.ceil(effBlur));
        const barW = Math.max(1, Math.round(spec.barWidth || blurLayer.width || 1));
        const barH = Math.max(1, Math.round(spec.barHeight || blurLayer.height || 1));
        const srcW = Math.max(1, Math.round(spec.sourceWidth || barW));
        const srcH = Math.max(1, Math.round(spec.sourceHeight || barH));
        const cloneX = Math.round(spec.offsetX || 0);
        const cloneY = Math.round((spec.offsetY || 0) + pad);

        if (staticSource !== spec.source || !staticClip || staticClip.is_finalized?.()) {
            clearStaticWallpaper();
            try {
                staticClip = new St.Widget({
                    layout_manager: new Clutter.FixedLayout(),
                    clip_to_allocation: true,
                    reactive: false,
                    x: 0,
                    y: -pad,
                    width: barW,
                    height: barH + pad,
                });
                staticClone = new Clutter.Clone({
                    source: spec.source,
                    x: cloneX,
                    y: cloneY,
                    width: srcW,
                    height: srcH,
                });
                staticClip.add_child(staticClone);
                staticBlurEffect = new Shell.BlurEffect({
                    mode: Shell.BlurMode.ACTOR,
                    radius: effBlur,
                    brightness,
                });
                staticClip.add_effect_with_name('aero7-static-wall-blur', staticBlurEffect);
                blurLayer.add_child(staticClip);
                staticSource = spec.source;
                staticSourceSigId = spec.source.connect('destroy', () => {
                    clearStaticWallpaper();
                    applySuspension();
                });
            } catch (_e) {
                clearStaticWallpaper();
                applySuspension();
                return;
            }
        } else {
            staticClip.set_position(0, -pad);
            staticClip.set_size(barW, barH + pad);
            if (staticClone && !staticClone.is_finalized?.()) {
                staticClone.set_position(cloneX, cloneY);
                staticClone.set_size(srcW, srcH);
            }
        }

        staticMode = true;
        applySuspension();
        shaderEffect?.invalidateMetrics?.();
    };

    const updateGlass = (next = {}) => {
        if (destroyed)
            return;
        if (next.tintHex !== undefined)
            curTintHex = next.tintHex;
        if (next.opacity !== undefined)
            curOpacity = next.opacity;
        if (next.blurRadius !== undefined)
            curBlurRadius = next.blurRadius;
        if (next.radius !== undefined)
            curRadius = next.radius;
        if (next.topOnly !== undefined)
            curTopOnly = Boolean(next.topOnly);
        if (next.transparent !== undefined)
            curTransparent = Boolean(next.transparent);

        const effBlur = curTransparent ? curBlurRadius : 0;
        if (next.blurRadius !== undefined || next.transparent !== undefined) {
            blurEffect.radius = effBlur;
            if (effBlur <= 0 && staticMode)
                clearStaticWallpaper();
            applySuspension();
        }
        if (next.brightness !== undefined) {
            blurEffect.brightness = next.brightness;
            if (staticBlurEffect)
                staticBlurEffect.brightness = next.brightness;
        }
        if (next.radius !== undefined || next.topOnly !== undefined)
            blurLayer.style = `background-color: rgba(255, 255, 255, 0.02); ${buildRadiusCss(curRadius, curTopOnly)}`.trim();

        if (shaderEffect) {
            shaderEffect.updateParams({
                tintHex: next.tintHex,
                opacity: next.opacity,
                streakIntensity: next.streakIntensity,
                glossSplit: next.glossSplit,
                rimStrength: next.rimStrength,
                radius: next.radius,
                topOnly: next.topOnly,
                hasBlur: (next.blurRadius !== undefined || next.transparent !== undefined) ? (effBlur > 0) : undefined,
                opaqueMode: next.transparent !== undefined ? !curTransparent : undefined,
                verticalFade: next.verticalFade,
            });
        } else if (next.tintHex !== undefined || next.opacity !== undefined || next.transparent !== undefined || next.radius !== undefined || next.topOnly !== undefined) {
            const rgb = hexToRgbNormalized(curTintHex);
            const fbAlpha = curTransparent ? curOpacity : 0.96;
            sheenLayer.style = `background-color: ${rgbToCss(rgb, fbAlpha)}; ${buildRadiusCss(curRadius, curTopOnly)}`;
        }
    };

    container.connect('destroy', () => {
        destroyed = true;
        clearStaticWallpaper();
        try {
            blurEffect.enabled = false;
            if (shaderEffect) {
                shaderEffect.enabled = false;
                shaderEffect.destroy?.();
            }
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
        setSuspended,
        setStaticWallpaperMode,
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
