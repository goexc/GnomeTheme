//! GLES 100 fragment shaders for `aero7-dwm` (Win7 SP1 Calibrated Gaussian Glass & 3D Motion):
//! - Pixel shaders (no `#version`, auto-prepended by Smithay):
//!   - `WALLPAPER_SHADER`, `CURSOR_SHADER`, `SNAP_RIPPLE_PIXEL_SHADER`
//!   - `AERO_FRAME_FALLBACK_PIXEL_SHADER`, `AERO_TASKBAR_FALLBACK_PIXEL_SHADER`
//! - Texture shaders (`#version 100` + `//_DEFINES_`):
//!   - `BLUR_GAUSS_SEP_TEX_SHADER` (2-pass hardware-bilinear 13-tap Separable Gaussian Blur: σ=3.40px / FWHM=8px)
//!   - `AERO_GLASS_FRAME_TEX_SHADER` (4-parameter Win7 DWM physical glass + maximized dark glass + un-clipped outer caption glow bloom + translucent crystal buttons)
//!   - `AERO_REFLECTION_OVERLAY_SHADER` (Screen-space parallax glass reflection texture overlay — clean-room default or runtime local BYOA)
//!   - `AERO_TASKBAR_TEX_SHADER` (4-parameter translucent Win7 Superbar + maximized dark shift)
//!   - `AERO_GLASS_PANEL_TEX_SHADER` (4-parameter Win7 frosted glass Start Menu / Flyout / Peek / Snap panel)
//!   - `WINDOW_ANIM_3D_TEX_SHADER` (True 3D perspective X-axis tilt homography for Win7 Open / Close / Minimize / Maximize animations)
//!   - `FLIP3D_TEX_SHADER` (True hardware 3D perspective Flip 3D card shader)

/// Win7-inspired Aurora sky-blue desktop backdrop pixel shader (clean-room procedural).
pub const WALLPAPER_SHADER: &str = r#"
precision highp float;
varying vec2 v_coords;
uniform vec2 size;
uniform float alpha;
#ifdef DEBUG_FLAGS
uniform float tint;
#endif

void main() {
    vec2 uv = v_coords;
    vec3 topLeft = vec3(0.032, 0.245, 0.625);
    vec3 topRight = vec3(0.052, 0.345, 0.735);
    vec3 botLeft = vec3(0.185, 0.665, 0.940);
    vec3 botRight = vec3(0.032, 0.355, 0.775);

    vec3 top = mix(topLeft, topRight, uv.x);
    vec3 bot = mix(botLeft, botRight, uv.x);
    vec3 col = mix(top, bot, pow(uv.y, 0.92));

    // Soft central cyan-white aurora bloom
    vec2 c1 = (uv - vec2(0.42, 0.56)) * vec2(1.4, 1.0);
    float glow1 = exp(-dot(c1, c1) * 4.2) * 0.28;
    vec2 c2 = (uv - vec2(0.16, 0.86)) * vec2(1.2, 1.3);
    float glow2 = exp(-dot(c2, c2) * 5.5) * 0.34;
    col += vec3(0.55, 0.88, 1.0) * (glow1 + glow2);

    // Sweeping translucent glass light ribbons
    float curveA = abs(uv.y - (0.88 - 0.36 * pow(uv.x, 0.85) + 0.06 * sin(uv.x * 5.2)));
    float ribbonA = smoothstep(0.018, 0.0, curveA) * 0.30 * (1.0 - uv.x * 0.55);
    float curveB = abs(uv.y - (0.98 - 0.14 * sin(uv.x * 3.14159)));
    float ribbonB = smoothstep(0.012, 0.0, curveB) * 0.35 * smoothstep(0.12, 0.65, uv.x);
    col += vec3(0.75, 0.96, 1.0) * (ribbonA + ribbonB);

    col = clamp(col, 0.0, 1.0);
    gl_FragColor = vec4(col * alpha, alpha);
}
"#;

/// Crisp Aero7 software cursor arrow pixel shader (zero KMS cursor-plane EINVAL risk on Maxwell GM107).
pub const CURSOR_SHADER: &str = r#"
precision highp float;
varying vec2 v_coords;
uniform vec2 size;
uniform float alpha;
#ifdef DEBUG_FLAGS
uniform float tint;
#endif

void main() {
    vec2 p = v_coords * size;
    bool inside = (p.x >= 0.0 && p.y >= 0.0 && p.y <= 21.0 && p.x <= p.y * 0.68);
    if (p.y > 14.5 && p.x > 6.0 && (p.y - 14.5) > (p.x - 6.0) * 0.45) {
        inside = false;
    }
    if (!inside) {
        discard;
    }
    bool border = (p.x < 1.3 || abs(p.x - p.y * 0.68) < 1.35 || p.y > 19.6 ||
                   (p.y > 13.4 && p.x > 5.0 && abs((p.y - 14.5) - (p.x - 6.0) * 0.45) < 1.4));
    vec3 col = border ? vec3(0.06, 0.08, 0.12) : vec3(0.98, 0.99, 1.0);
    gl_FragColor = vec4(col * alpha, alpha);
}
"#;

/// M-99-4 DWM2-23: Zero-Blur Pure Transparent Crystal Glass Wireframe Shader for Win7 Aero Peek.
/// Renders non-target windows during `Win+Space` / hover Peek as razor-sharp 100% unblurred glass sheets:
/// 1px dark outer hairline + 1px luminous white inner crystal rim + optional 1px inner client-cavity line
/// + subtle 4.5% icy crystal tint & diagonal 60-degree glass reflection sheen.
pub const AERO_PEEK_WIREFRAME_PIXEL_SHADER: &str = r#"
precision highp float;
varying vec2 v_coords;
uniform vec2 size;
uniform float alpha;
uniform vec2 u_origin;
uniform float u_radius;
uniform float u_title_h;
uniform float u_bezel;
uniform float u_has_ssd;
#ifdef DEBUG_FLAGS
uniform float tint;
#endif

float sdRoundRect(vec2 p, vec2 b, float r) {
    vec2 q = abs(p) - b + vec2(r);
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}

void main() {
    vec2 px = v_coords * size;
    vec2 centered = px - size * 0.5;
    float dist = sdRoundRect(centered, size * 0.5 - vec2(0.5), u_radius);
    if (dist > 0.55) {
        discard;
    }

    float shapeAlpha = 1.0 - smoothstep(-0.55, 0.55, dist);
    float outerDark = smoothstep(-1.45, -0.35, dist) * (1.0 - smoothstep(-0.08, 0.55, dist));
    float innerWhite = smoothstep(-2.60, -1.55, dist) * (1.0 - smoothstep(-1.15, -0.45, dist));

    // Faint inner titlebar/client-cavity wireframe contour when SSD is active
    float innerCav = 0.0;
    if (u_has_ssd > 0.5 && u_title_h > 4.0) {
        float x0 = u_bezel;
        float x1 = size.x - u_bezel;
        float y0 = u_title_h;
        float y1 = size.y - u_bezel;
        if (px.x >= x0 - 1.0 && px.x <= x1 + 1.0 && px.y >= y0 - 1.0 && px.y <= y1 + 1.0) {
            float dx = min(abs(px.x - x0), abs(px.x - x1));
            float dy = min(abs(px.y - y0), abs(px.y - y1));
            if (dx < 1.0 || dy < 1.0) {
                innerCav = 1.0;
            }
        }
    }

    // Subtle 60-degree (\) crystal glass reflection streak with ZERO background blur!
    vec2 screenPx = u_origin + px;
    float s = fract((screenPx.x * 0.866 - screenPx.y * 0.500) / 880.0);
    float sheen = smoothstep(0.05, 0.14, s) * (1.0 - smoothstep(0.22, 0.34, s)) * 0.09
                + smoothstep(0.56, 0.65, s) * (1.0 - smoothstep(0.71, 0.82, s)) * 0.045;

    vec3 rgb = vec3(0.84, 0.94, 1.0);
    float bodyAlpha = 0.045 + sheen;
    if (innerCav > 0.5) {
        rgb = mix(rgb, vec3(0.95, 0.99, 1.0), 0.72);
        bodyAlpha = max(bodyAlpha, 0.36);
    }
    rgb = mix(rgb, vec3(0.96, 0.995, 1.0), innerWhite * 0.95);
    rgb = mix(rgb, vec3(0.04, 0.10, 0.19), outerDark * 0.90);
    float outAlpha = max(bodyAlpha, max(innerWhite * 0.88, outerDark * 0.78)) * shapeAlpha * alpha;
    gl_FragColor = vec4(clamp(rgb, 0.0, 1.0) * outAlpha, outAlpha);
}
"#;

/// Expanding crystal-blue Aero Snap water ripple ring (clean-room procedural).
pub const SNAP_RIPPLE_PIXEL_SHADER: &str = r#"
precision highp float;
varying vec2 v_coords;
uniform vec2 size;
uniform float alpha;
uniform float u_progress;
#ifdef DEBUG_FLAGS
uniform float tint;
#endif

void main() {
    vec2 p = (v_coords - vec2(0.5)) * 2.0;
    float d = length(p);
    float r = mix(0.10, 0.94, u_progress);
    float ringW = mix(0.12, 0.045, u_progress);
    float outerRing = exp(-pow((d - r) / max(ringW, 0.01), 2.0));
    float innerFill = (1.0 - smoothstep(0.0, r, d)) * 0.22 * (1.0 - u_progress);
    float fade = (1.0 - u_progress) * (1.0 - u_progress * 0.35);
    float a = clamp((outerRing * 0.85 + innerFill) * fade, 0.0, 1.0) * alpha;
    if (a < 0.004) {
        discard;
    }
    vec3 col = mix(vec3(0.42, 0.78, 1.0), vec3(0.92, 0.98, 1.0), outerRing * 0.72);
    gl_FragColor = vec4(col * a, a);
}
"#;

/// Hardware-bilinear tap-packed 13-tap Separable Gaussian Blur Texture Shader (`W/2` H + `W/2` V).
///
/// Exact discrete Gaussian weights for `sigma_half = 1.65 half-px` -> full-resolution `sigma = 3.40 px`,
/// `FWHM = 8 px`, matching Windows 7 SP1 DWM's crisp frosted glass optical PSF with zero `W/8` ringing.
pub const BLUR_GAUSS_SEP_TEX_SHADER: &str = r#"#version 100

//_DEFINES_

#if defined(EXTERNAL)
#extension GL_OES_EGL_image_external : require
#endif

precision highp float;
#if defined(EXTERNAL)
uniform samplerExternalOES tex;
#else
uniform sampler2D tex;
#endif

uniform float alpha;
varying vec2 v_coords;
uniform vec2 u_texel_dir;    // (1.0/w, 0.0) for horizontal pass, (0.0, 1.0/h) for vertical pass
uniform float u_radius_scale; // 1.0 = exact Win7 SP1 active sigma=3.40px (FWHM=8px)

#if defined(DEBUG_FLAGS)
uniform float tint;
#endif

void main() {
    vec2 stepDir = u_texel_dir * u_radius_scale;
    vec2 lo = vec2(0.0005);
    vec2 hi = vec2(0.9995);

    vec3 sum = texture2D(tex, clamp(v_coords, lo, hi)).rgb * 0.241799;

    vec2 o1 = stepDir * 1.365641;
    sum += texture2D(tex, clamp(v_coords + o1, lo, hi)).rgb * 0.317218;
    sum += texture2D(tex, clamp(v_coords - o1, lo, hi)).rgb * 0.317218;

    vec2 o2 = stepDir * 3.216601;
    sum += texture2D(tex, clamp(v_coords + o2, lo, hi)).rgb * 0.059106;
    sum += texture2D(tex, clamp(v_coords - o2, lo, hi)).rgb * 0.059106;

    vec2 o3 = stepDir * 5.117098;
    sum += texture2D(tex, clamp(v_coords + o3, lo, hi)).rgb * 0.002777;
    sum += texture2D(tex, clamp(v_coords - o3, lo, hi)).rgb * 0.002777;

    gl_FragColor = vec4(sum * alpha, alpha);
}
"#;

/// True Live FBO Frosted Glass Server-Side Window Frame + `aero_dwm_v1` Extended Glass + Soft Drop Shadow.
///
/// Implements Windows 7 SP1 4-parameter physical glass colorization (`BlurBalance`, `AfterglowBalance`,
/// `ColorBalance`, `ReflectionIntensity`), maximized dark-glass transition, top-left-to-bottom-right (`\`)
/// 60-degree glass reflection, un-clipped outer caption button radial bloom halos, and authentic translucent
/// crystal Min / Max / Restore / Ruby Close buttons with 1px glyph drop-shadows.
pub const AERO_GLASS_FRAME_TEX_SHADER: &str = r#"#version 100

//_DEFINES_

#if defined(EXTERNAL)
#extension GL_OES_EGL_image_external : require
#endif

precision highp float;
#if defined(EXTERNAL)
uniform samplerExternalOES tex;
#else
uniform sampler2D tex;
#endif

uniform float alpha;
varying vec2 v_coords;

uniform vec2 u_uv_min;          // top-left UV of this element inside the blurred screen texture
uniform vec2 u_uv_size;         // UV span of this element inside the blurred screen texture
uniform vec2 u_total_size;      // element logical size including shadow pad
uniform vec2 u_origin;          // element top-left in screen logical px (locks diagonal reflection)
uniform float u_shadow_pad;     // outer drop shadow padding in logical px (e.g. 20.0, 0.0 maximized)
uniform float u_focused;        // 1.0 = active glass, 0.0 = backdrop pale frost
uniform float u_maximized;      // 1.0 = maximized dark glass + Restore glyph, 0.0 = restored
uniform vec3 u_hover_glow;      // smooth 225ms-in / 1000ms-out glow [min, max, close]
uniform vec4 u_btn_state;       // x=pressed(0/1/2/3), yzw=enabled_mask[min,max,close]
uniform float u_radius;         // outer corner radius (8.0 px restored, 0.0 maximized)
uniform float u_title_h;        // SSD titlebar height (36.0 px, or 0.0 for blur-only client)
uniform float u_bezel;          // SSD side/bottom border thickness (9.0 px, or 0.0 maximized)
uniform vec4 u_ext_margins;     // aero_dwm_v1 extended glass margins (left, right, top, bottom)
uniform float u_has_ssd;        // 1.0 = draw SSD caption cluster & bevels, 0.0 = client blur-behind only
uniform vec3 u_tint_rgb;        // Win7 glass chroma RGB (Sky default RGB(116, 184, 252))
uniform vec3 u_afterglow_rgb;   // Win7 separate Afterglow RGB (saturation-boosted or custom)
uniform vec4 u_glass_balances;  // (blur_bal, afterglow_bal, color_bal, refl_intensity)
uniform float u_ext_refl;       // 1.0 = external reflection texture pass follows, 0.0 = procedural \ reflection
uniform float u_draw_proc_caption; // 1.0 = draw procedural caption buttons, 0.0 = STREAM/971 atlas sprites drawn on top
uniform float u_draw_shadow;    // 1.0 = draw analytic dark outer drop shadow, 0.0 = suppressed (e.g. offscreen thumbnail)

#if defined(DEBUG_FLAGS)
uniform float tint;
#endif

float sdRoundRect(vec2 p, vec2 b, float r) {
    vec2 q = abs(p) - b + vec2(r);
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}

// Distance from point p to axis-aligned box [bMin, bMax]
float sdBox2D(vec2 p, vec2 bMin, vec2 bMax) {
    vec2 c = (bMin + bMax) * 0.5;
    vec2 h = (bMax - bMin) * 0.5;
    vec2 d = abs(p - c) - h;
    return length(max(d, 0.0)) + min(max(d.x, d.y), 0.0);
}

// Evaluate caption glyph alpha at offset point `p` (used for both foreground glyph and 1px shadow)
float evalCaptionGlyph(vec2 p, int kind, float isMaximized) {
    if (kind == 2) {
        // Close 'X' glyph (crisp 1.5px diagonal cross)
        if (abs(p.x) <= 5.2 && abs(p.y) <= 4.4) {
            float d1 = abs(p.x - p.y);
            float d2 = abs(p.x + p.y);
            return max(1.0 - smoothstep(0.85, 1.55, d1), 1.0 - smoothstep(0.85, 1.55, d2));
        }
        return 0.0;
    } else if (kind == 1) {
        if (isMaximized > 0.5) {
            // Win7 Restore double overlapping window squares
            vec2 f = p - vec2(-1.4, 1.4);
            bool inFront = abs(f.x) <= 4.2 && abs(f.y) <= 3.5;
            bool frontEdge = inFront && (abs(f.x) >= 2.8 || abs(f.y) >= 2.2 || f.y <= -1.2);
            vec2 b = p - vec2(1.6, -1.5);
            bool inBack = abs(b.x) <= 4.2 && abs(b.y) <= 3.5;
            bool backEdge = inBack && !inFront && (abs(b.x) >= 2.8 || abs(b.y) >= 2.2 || b.y <= -1.2);
            return (frontEdge || backEdge) ? 1.0 : 0.0;
        } else {
            // Win7 Maximize single square with thicker top titlebar stroke
            vec2 g = abs(p);
            if (g.x <= 5.4 && g.y <= 4.4) {
                if (g.x >= 3.9 || g.y >= 3.0 || p.y <= -1.8) {
                    return 1.0;
                }
            }
            return 0.0;
        }
    } else {
        // Win7 Minimize crisp bottom bar
        vec2 m = p - vec2(0.0, 2.8);
        if (abs(m.x) <= 4.8 && abs(m.y) <= 1.15) {
            return 1.0;
        }
        return 0.0;
    }
}

void main() {
    vec2 localUv = (v_coords - u_uv_min) / max(u_uv_size, vec2(0.0001));
    vec2 elemPx = localUv * u_total_size;

    // Frame coordinates relative to the glass frame (excluding outer shadow halo)
    vec2 frameSize = max(u_total_size - vec2(u_shadow_pad * 2.0), vec2(1.0));
    vec2 px = elemPx - vec2(u_shadow_pad);
    vec2 halfFrame = frameSize * 0.5;
    vec2 centered = px - halfFrame;

    // Outer rounded rectangle SDF of the actual Aero Glass window frame
    float effRadius = (u_maximized > 0.5) ? 0.0 : u_radius;
    float dist = sdRoundRect(centered, halfFrame - vec2(0.5), effRadius);

    // 1. Outside glass frame -> authentic Win7 asymmetric dual-stage dark drop shadow (Active 24px / Backdrop 12px)
    if (dist > 0.55) {
        if (u_draw_shadow < 0.5 || u_shadow_pad <= 0.5 || u_maximized > 0.5) {
            discard;
        }
        vec2 shOffset = vec2(0.0, mix(2.0, 4.0, u_focused));
        float sDist = sdRoundRect(centered - shOffset, halfFrame - vec2(0.5), effRadius + 1.0);
        // Guarantee smooth fade to exact 0.0 strictly inside `u_shadow_pad` on ALL 4 edges (including bottom!)
        float spread = max(u_shadow_pad - shOffset.y - 1.0, 1.0);
        float edgeCutoff = 1.0 - smoothstep(spread * 0.54, spread, max(sDist, 0.0));
        float umbra = exp(-max(sDist, 0.0) * (4.8 / spread));
        float penumbra = exp(-max(sDist, 0.0) * (2.2 / spread));
        float sh = (umbra * 0.66 + penumbra * 0.34) * edgeCutoff;
        float shAlpha = sh * mix(0.24, 0.54, u_focused) * alpha;
        if (shAlpha < 0.003) {
            discard;
        }
        vec3 shCol = vec3(0.004, 0.012, 0.032);
        gl_FragColor = vec4(shCol * shAlpha, shAlpha);
        return;
    }

    float shapeAlpha = 1.0 - smoothstep(-0.55, 0.55, dist);

    // 2. Determine inner opaque client cavity (respecting seamless `aero_dwm_v1` extended glass margins)
    float cavX0 = u_bezel + u_ext_margins.x;
    float cavX1 = frameSize.x - u_bezel - u_ext_margins.y;
    float cavY0 = u_title_h + u_ext_margins.z;
    float cavY1 = frameSize.y - u_bezel - u_ext_margins.w;

    bool hasOpaqueCavity = (cavX1 > cavX0 + 2.0) && (cavY1 > cavY0 + 2.0);
    if (hasOpaqueCavity && px.x > cavX0 && px.x < cavX1 && px.y > cavY0 && px.y < cavY1) {
        discard;
    }

    // 3. Sample TRUE LIVE 2-PASS SEPARABLE GAUSSIAN BLURRED BACKDROP (sigma = 3.40px / FWHM = 8px)
    vec3 blurredBg = texture2D(tex, clamp(v_coords, vec2(0.001), vec2(0.999))).rgb;

    // 4-Parameter Win7 SP1 DWM Physical Glass Compositing:
    //   I_active = B * blur_bal + (luma(B) * C_chroma) * afterglow_bal + C_chroma * color_bal + ambient
    // Matches Win7 SP1 Sky transmission (0.631, 0.743, 0.852) to 0.1% and generalizes to all 16 Win7 colors!
    float luma = dot(blurredBg, vec3(0.299, 0.587, 0.114));
    float blurBal = u_glass_balances.x;
    float afterBal = u_glass_balances.y;
    float colorBal = u_glass_balances.z;
    float reflInt = u_glass_balances.w;

    vec3 rgbActive = blurredBg * blurBal
                   + (luma * u_afterglow_rgb) * afterBal
                   + u_tint_rgb * colorBal
                   + vec3(0.039, 0.041, 0.040);

    // Calibrated Win7 SP1 tinted backdrop glass: airy translucent frost that subtly retains
    // ~0.35x active user tint & afterglow so inactive windows carry the chosen Aero glass hue.
    float bdAfter = afterBal * 0.35;
    float bdColor = colorBal * 0.35;
    float bdBlur = clamp(1.0 - bdAfter - bdColor, 0.58, 0.94);
    vec3 rgbBackdrop = blurredBg * bdBlur
                     + (luma * u_afterglow_rgb) * bdAfter
                     + u_tint_rgb * bdColor
                     + vec3(0.036, 0.042, 0.048);
    vec3 rgb = mix(rgbBackdrop, rgbActive, u_focused);

    // Win7 Maximized Window Dark-Glass Shift (richer smoked sapphire with crisp frosted readability)
    if (u_maximized > 0.5) {
        vec3 darkGlass = blurredBg * (blurBal * 0.50)
                       + (luma * u_afterglow_rgb) * (afterBal * 0.42)
                       + u_tint_rgb * (colorBal * 1.45 + 0.14)
                       + vec3(0.015, 0.035, 0.075);
        rgb = mix(rgb, mix(darkGlass * 0.78 + vec3(0.10, 0.13, 0.17), darkGlass, u_focused), 0.76);
    }

    // Subtle Win7 upper titlebar curved sheen + unified crystalline SSD glaze matching native Aero7 GTK4 windows
    if (u_has_ssd > 0.5 && u_maximized < 0.5) {
        vec3 ssdTopCol = mix(vec3(1.0), u_tint_rgb, 0.08);
        vec3 ssdBezelCol = mix(u_tint_rgb, vec3(0.92, 0.96, 1.0), 0.46);
        float topBlend = clamp(1.0 - px.y / 36.0, 0.0, 1.0);
        vec3 glazeCol = mix(ssdBezelCol, ssdTopCol, topBlend * 0.65);
        float glazeAlpha = mix(0.06, 0.14, u_focused) + topBlend * mix(0.03, 0.08, u_focused);
        rgb = mix(rgb, glazeCol, glazeAlpha);
    }
    float topSheen = pow(max(0.0001, 1.0 - clamp(px.y / 24.0, 0.0, 1.0)), 2.4)
                     * mix(0.035, 0.095, u_focused);
    rgb += vec3(0.94, 0.98, 1.0) * topSheen;

    // Clean-room multi-shaft 60-degree top-left-to-bottom-right (\) screen-space glass reflection
    // (automatically yields when `AERO_REFLECTION_OVERLAY_SHADER` composites the texture pass on top!)
    if (u_ext_refl < 0.5 && reflInt > 0.01) {
        vec2 screenPx = u_origin + elemPx;
        // Positive dy/dx = +1.732 (60 deg top-left to bottom-right `\` matching Win7 aero.msstyles!)
        float s = fract((screenPx.x * 0.866 - screenPx.y * 0.500) / 880.0);
        // Organic non-uniform Win7 light-shaft profile (broad primary shaft + thin crisp specular + secondary glow)
        float shaft1 = smoothstep(0.04, 0.14, s) * (1.0 - smoothstep(0.22, 0.34, s));
        float crisp1 = smoothstep(0.35, 0.38, s) * (1.0 - smoothstep(0.39, 0.43, s));
        float shaft2 = smoothstep(0.56, 0.65, s) * (1.0 - smoothstep(0.71, 0.82, s));
        float crisp2 = smoothstep(0.84, 0.865, s) * (1.0 - smoothstep(0.875, 0.90, s));
        float vAtten = mix(0.42, 1.0, 1.0 - smoothstep(18.0, 420.0, px.y));
        float refl = (shaft1 * 0.145 + crisp1 * 0.095 + shaft2 * 0.085 + crisp2 * 0.065)
                     * reflInt * mix(0.38, 1.0, u_focused) * vAtten;
        rgb += vec3(0.95, 0.985, 1.0) * refl;
    }

    // 4. Win7 125% top-right caption button cluster + UN-CLIPPED OUTER RADIAL GLOW BLOOM + 4-STATE CONCAVE CAPSULE!
    if (u_has_ssd > 0.5) {
        if (u_draw_proc_caption > 0.5) {
        float rightInset = (u_maximized > 0.5) ? 6.0 : 9.0;
        float closeX1 = frameSize.x - rightInset;
        float closeX0 = closeX1 - 54.0;
        float maxX0 = closeX0 - 34.0;
        float minX0 = maxX0 - 34.0;
        float btnY0 = (u_maximized > 0.5) ? 0.0 : 1.0;
        float btnY1 = btnY0 + ((u_maximized > 0.5) ? 20.0 : 24.0);
        bool enMin = u_btn_state.y > 0.5;
        bool enMax = u_btn_state.z > 0.5;
        bool enCls = u_btn_state.w > 0.5;
        bool loneClose = (!enMin && !enMax);
        float capLeft = loneClose ? closeX0 : minX0;
        float minGlow = enMin ? u_hover_glow.x : 0.0;
        float maxGlow = enMax ? u_hover_glow.y : 0.0;
        float clsGlow = enCls ? u_hover_glow.z : 0.0;

        // 4a. Un-clipped Win7 outer radial bloom spilling ~15px onto surrounding frosted glass!
        if (minGlow > 0.002) {
            float dMin = sdBox2D(px, vec2(minX0, btnY0), vec2(maxX0, btnY1));
            if (dMin > 0.0 && dMin < 18.0) {
                float halo = exp(-dMin * 0.22) * pow(clamp(minGlow, 0.0, 1.0), 0.85);
                rgb += vec3(0.28, 0.82, 1.0) * (halo * 0.42);
            }
        }
        if (maxGlow > 0.002) {
            float dMax = sdBox2D(px, vec2(maxX0, btnY0), vec2(closeX0, btnY1));
            if (dMax > 0.0 && dMax < 18.0) {
                float halo = exp(-dMax * 0.22) * pow(clamp(maxGlow, 0.0, 1.0), 0.85);
                rgb += vec3(0.28, 0.82, 1.0) * (halo * 0.42);
            }
        }
        if (clsGlow > 0.002) {
            float dCls = sdBox2D(px, vec2(closeX0, btnY0), vec2(closeX1, btnY1));
            if (dCls > 0.0 && dCls < 20.0) {
                float halo = exp(-dCls * 0.20) * pow(clamp(clsGlow, 0.0, 1.0), 0.82);
                rgb += vec3(1.0, 0.30, 0.16) * (halo * 0.54);
            }
        }

        // 4b. Sculpted translucent Win7 3D concave capsule buttons (Normal / Hover / Pressed / Disabled / Single-Close)
        vec2 capHalf = vec2((closeX1 - capLeft) * 0.5, (btnY1 - btnY0) * 0.5);
        vec2 capCenter = vec2((capLeft + closeX1) * 0.5, (btnY0 + btnY1) * 0.5);
        float capR = (px.y > capCenter.y) ? 3.5 : 0.5;
        float capDist = sdRoundRect(px - capCenter, capHalf, capR);

        if (capDist <= 0.75) {
            float capMask = 1.0 - smoothstep(-0.45, 0.55, capDist);
            bool isClose = loneClose || (px.x >= closeX0);
            bool isMax = (!isClose && px.x >= maxX0);
            int kind = isClose ? 2 : (isMax ? 1 : 0);
            bool isEnabled = isClose ? enCls : (isMax ? enMax : enMin);
            bool isPressed = isEnabled && ((kind == 0 && abs(u_btn_state.x - 1.0) < 0.25)
                || (kind == 1 && abs(u_btn_state.x - 2.0) < 0.25)
                || (kind == 2 && abs(u_btn_state.x - 3.0) < 0.25));

            float localY = clamp((px.y - btnY0) / max(btnY1 - btnY0, 1.0), 0.0, 1.0);
            float upperGloss = smoothstep(0.51, 0.45, localY);
            float lowerCrease = smoothstep(0.46, 0.54, localY);

            vec3 btnRgb = rgb;
            if (isClose) {
                // Calibrated 1:1 to tokens/aero7-tokens.json Win7 Ultimate Close coral-ruby crystal capsule
                float hov = pow(clamp(clsGlow, 0.0, 1.0), 1.20);
                vec3 topActive = mix(vec3(0.914, 0.663, 0.612), vec3(0.996, 0.720, 0.640), hov);
                vec3 midTop = mix(vec3(0.875, 0.584, 0.529), vec3(0.975, 0.600, 0.510), hov);
                vec3 botActive = mix(vec3(0.729, 0.286, 0.200), vec3(0.960, 0.235, 0.130), hov);
                vec3 botRim = mix(vec3(0.824, 0.498, 0.431), vec3(0.995, 0.520, 0.340), hov);
                vec3 upperRuby = mix(topActive, midTop, clamp(localY * 2.0, 0.0, 1.0));
                vec3 lowerRuby = mix(botActive, botRim, smoothstep(0.50, 1.0, localY));
                vec3 rubyFill = mix(lowerRuby, upperRuby, upperGloss);
                if (isPressed) {
                    rubyFill = mix(vec3(0.56, 0.10, 0.06), vec3(0.76, 0.24, 0.15), localY)
                             + vec3(0.95, 0.42, 0.24) * smoothstep(0.74, 1.0, localY) * 0.28;
                }

                vec3 backNeutral = mix(rgb * 0.92 + vec3(0.10, 0.12, 0.15), rgb + vec3(0.24, 0.27, 0.30), upperGloss);
                float rubyStrength = isEnabled ? max(u_focused * 0.90, max(hov * 0.96, isPressed ? 0.98 : 0.0)) : 0.0;
                btnRgb = mix(backNeutral, rubyFill, rubyStrength);
                if (!isPressed) {
                    btnRgb += vec3(1.0, 0.92, 0.88) * (pow(1.0 - localY, 2.8) * 0.18 * rubyStrength);
                }
            } else {
                // Calibrated 1:1 to tokens/aero7-tokens.json Win7 Min/Max translucent crystal capsule
                float hov = pow(clamp(isMax ? maxGlow : minGlow, 0.0, 1.0), 1.20);
                vec3 upperCrystal = mix(rgb, vec3(0.92, 0.97, 1.0), mix(0.24, 0.46, 1.0 - clamp(localY * 2.0, 0.0, 1.0)));
                vec3 lowerCrystal = mix(rgb * 0.94, vec3(0.46, 0.70, 0.90), 0.32)
                                  + vec3(0.68, 0.86, 0.98) * smoothstep(0.62, 1.0, localY) * 0.18;
                vec3 glassNorm = mix(lowerCrystal, upperCrystal, upperGloss);
                vec3 hovTop = mix(rgb * 0.65 + vec3(0.32, 0.64, 0.90), vec3(0.74, 0.94, 1.0), 0.56);
                vec3 hovBot = vec3(0.14, 0.58, 0.92) + vec3(0.24, 0.86, 1.0) * smoothstep(0.55, 1.0, localY) * 0.65;
                vec3 glassHov = mix(hovBot, hovTop, upperGloss);
                btnRgb = mix(glassNorm, glassHov, hov * 0.92);
                if (isPressed) {
                    btnRgb = mix(vec3(0.06, 0.24, 0.44), vec3(0.16, 0.48, 0.74), localY)
                           + vec3(0.36, 0.82, 1.0) * smoothstep(0.75, 1.0, localY) * 0.25;
                }
            }

            if (isPressed) {
                btnRgb *= mix(0.68, 1.0, smoothstep(0.0, 0.24, localY));
            }

            if (!loneClose) {
                float divLine = (abs(px.x - closeX0) < 0.65 || abs(px.x - maxX0) < 0.65) ? 1.0 : 0.0;
                float divWhite = (abs(px.x - (closeX0 + 1.0)) < 0.55 || abs(px.x - (maxX0 + 1.0)) < 0.55 ||
                                  abs(px.x - (closeX0 - 1.0)) < 0.55 || abs(px.x - (maxX0 - 1.0)) < 0.55) ? 1.0 : 0.0;
                btnRgb = mix(btnRgb, vec3(0.95, 0.99, 1.0), divWhite * 0.28);
                btnRgb = mix(btnRgb, vec3(0.05, 0.10, 0.18), divLine * 0.62);
            }

            float capInnerWhite = smoothstep(-2.1, -1.2, capDist) * (1.0 - smoothstep(-0.9, -0.2, capDist));
            float capOuterDark = smoothstep(-0.95, -0.15, capDist) * (1.0 - smoothstep(0.10, 0.75, capDist));
            btnRgb = mix(btnRgb, vec3(0.96, 0.99, 1.0), capInnerWhite * (isPressed ? 0.28 : 0.58));
            btnRgb = mix(btnRgb, vec3(0.04, 0.09, 0.16), capOuterDark * 0.78);

            vec2 gCenter = vec2(
                isClose ? (closeX0 + closeX1) * 0.5 : (isMax ? (maxX0 + closeX0) * 0.5 : (minX0 + maxX0) * 0.5),
                (btnY0 + btnY1) * 0.5
            ) + (isPressed ? vec2(1.0, 1.0) : vec2(0.0, 0.0));
            vec2 g = px - gCenter;
            float gFg = evalCaptionGlyph(g, kind, u_maximized);
            float gSh = max(
                max(evalCaptionGlyph(g - vec2(0.0, 1.0), kind, u_maximized),
                    evalCaptionGlyph(g - vec2(1.0, 0.0), kind, u_maximized)),
                max(evalCaptionGlyph(g + vec2(1.0, 0.0), kind, u_maximized),
                    evalCaptionGlyph(g + vec2(0.0, 1.0), kind, u_maximized))
            );
            float glyphVis = isEnabled
                ? mix(0.76, 0.98, max(u_focused, max(minGlow, max(maxGlow, clsGlow))))
                : 0.34;
            btnRgb = mix(btnRgb, vec3(0.03, 0.06, 0.12), gSh * (1.0 - gFg) * 0.68 * glyphVis);
            btnRgb = mix(btnRgb, vec3(1.0, 1.0, 1.0), gFg * glyphVis);

            rgb = mix(rgb, btnRgb, capMask);
        }
        }

        // Crisp Win7 double-bevel inner content frame around the opaque cavity (1px dark etch + 1px white highlight,
        // clipped cleanly inside the outer rounded rim so corners never kink or protrude!)
        if (hasOpaqueCavity && u_maximized < 0.5 && dist < -1.8) {
            float cavDist = sdBox2D(px, vec2(cavX0, cavY0), vec2(cavX1, cavY1));
            if (cavDist >= 0.0 && cavDist < 1.15) {
                rgb = mix(rgb, vec3(0.05, 0.14, 0.25), mix(0.45, 0.72, u_focused));
            } else if (cavDist >= 1.15 && cavDist < 2.25 && dist < -2.3) {
                rgb = mix(rgb, vec3(0.96, 0.99, 1.0), mix(0.30, 0.52, u_focused));
            }
        }
    }

    // 5. Outer Win7 double crystal rim bevel (1px crisp dark hairline + 1px luminous white inner bevel)
    if (u_maximized < 0.5) {
        float outerDark = smoothstep(-1.35, -0.30, dist) * (1.0 - smoothstep(-0.05, 0.55, dist));
        float innerWhite = smoothstep(-2.45, -1.55, dist) * (1.0 - smoothstep(-1.15, -0.45, dist));
        rgb = mix(rgb, vec3(0.96, 0.99, 1.0), innerWhite * mix(0.68, 0.86, u_focused));
        rgb = mix(rgb, vec3(0.02, 0.05, 0.10), outerDark * mix(0.62, 0.86, u_focused));
    }
    rgb = clamp(rgb, 0.0, 1.0);

    float outAlpha = shapeAlpha * alpha;
    gl_FragColor = vec4(rgb * outAlpha, outAlpha);
}
"#;

/// Screen-space parallax glass reflection texture overlay (clean-room multi-shaft texture or runtime BYOA `reflection.png`).
///
/// Clips cleanly to the rounded glass window frame (excluding the opaque client cavity via `u_ext_margins`),
/// mapping `tex` in screen coordinates so diagonal light shafts glide organically across glass during drag!
pub const AERO_REFLECTION_OVERLAY_SHADER: &str = r#"#version 100

//_DEFINES_

#if defined(EXTERNAL)
#extension GL_OES_EGL_image_external : require
#endif

precision highp float;
#if defined(EXTERNAL)
uniform samplerExternalOES tex;
#else
uniform sampler2D tex;
#endif

uniform float alpha;
varying vec2 v_coords;

uniform vec2 u_frame_size;    // glass frame size in logical px (excluding shadow pad)
uniform vec2 u_origin;        // glass frame top-left in screen logical px
uniform vec2 u_refl_span;     // screen-space repeat span of reflection texture (e.g. 1280x760)
uniform float u_radius;       // outer corner radius (8.0 restored, 0.0 maximized/taskbar)
uniform float u_title_h;      // SSD titlebar height (0.0 for taskbar/panel)
uniform float u_bezel;        // SSD bezel width (0.0 for taskbar/panel)
uniform vec4 u_ext_margins;   // extended glass margins (l, r, t, b)
uniform float u_has_cavity;   // 1.0 for window frames, 0.0 for full-glass taskbar/panels
uniform float u_refl_strength;// calibrated optical opacity (0.0..1.0)

#if defined(DEBUG_FLAGS)
uniform float tint;
#endif

float sdRoundRect(vec2 p, vec2 b, float r) {
    vec2 q = abs(p) - b + vec2(r);
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}

void main() {
    vec2 px = v_coords * u_frame_size;
    vec2 halfFrame = u_frame_size * 0.5;
    float dist = sdRoundRect(px - halfFrame, halfFrame - vec2(1.0), u_radius);
    if (dist > 0.35) {
        discard;
    }

    if (u_has_cavity > 0.5) {
        // Keep top-right caption button capsule razor-crisp (avoid washing ruby Close button)
        if (u_title_h > 10.0 && px.y <= 26.0 && px.x >= u_frame_size.x - 134.0) {
            discard;
        }
        float cavX0 = u_bezel + u_ext_margins.x;
        float cavX1 = u_frame_size.x - u_bezel - u_ext_margins.y;
        float cavY0 = u_title_h + u_ext_margins.z;
        float cavY1 = u_frame_size.y - u_bezel - u_ext_margins.w;
        if (cavX1 > cavX0 + 2.0 && cavY1 > cavY0 + 2.0 &&
            px.x > cavX0 && px.x < cavX1 && px.y > cavY0 && px.y < cavY1) {
            discard;
        }
    }

    float edgeMask = 1.0 - smoothstep(-0.6, 0.35, dist);
    vec2 screenPx = u_origin + px;
    // Map reflection texture seamlessly across full display dimensions (zero wrap seam, zero bottom clamp!)
    vec2 ruv = clamp(screenPx / max(u_refl_span, vec2(1.0)), vec2(0.002), vec2(0.998));
    vec4 sampleCol = texture2D(tex, ruv);
    float vAtten = mix(0.65, 1.0, 1.0 - smoothstep(24.0, 900.0, px.y));
    // Supports Win7's true dual-polarity glass reflection: luminous white light shafts AND subtle dark crystal valleys!
    float a = clamp(sampleCol.a * u_refl_strength * vAtten * edgeMask, 0.0, 0.85) * alpha;
    if (a < 0.003) {
        discard;
    }
    gl_FragColor = vec4(sampleCol.rgb * a, a);
}
"#;

/// True Live FBO Frosted Glass 50px Win7 Superbar Texture Shader (4-parameter translucent glass + maximized dark shift).
pub const AERO_TASKBAR_TEX_SHADER: &str = r#"#version 100

//_DEFINES_

#if defined(EXTERNAL)
#extension GL_OES_EGL_image_external : require
#endif

precision highp float;
#if defined(EXTERNAL)
uniform samplerExternalOES tex;
#else
uniform sampler2D tex;
#endif

uniform float alpha;
varying vec2 v_coords;
uniform vec2 u_uv_min;
uniform vec2 u_uv_size;
uniform vec2 u_bar_size;
uniform vec3 u_tint_rgb;
uniform vec4 u_glass_balances;  // (blur_bal, afterglow_bal, color_bal, refl_intensity)
uniform float u_maximized;      // 1.0 = a window is maximized -> Win7 subtle dark-smoked Superbar
uniform float u_draw_proc_orb;  // 1.0 = fallback procedural orb, 0.0 = real skin texture orb drawn on top
uniform float u_edge;           // 0=Bottom, 1=Top, 2=Left, 3=Right

#if defined(DEBUG_FLAGS)
uniform float tint;
#endif

void main() {
    vec2 localUv = (v_coords - u_uv_min) / max(u_uv_size, vec2(0.0001));
    vec2 px = localUv * u_bar_size;
    bool isVert = u_edge >= 1.5;
    float edgeDist = (u_edge < 0.5)
        ? px.y
        : ((u_edge < 1.5)
            ? (u_bar_size.y - px.y)
            : ((u_edge < 2.5) ? (u_bar_size.x - px.x) : px.x));
    float crossUv = (u_edge < 0.5)
        ? localUv.y
        : ((u_edge < 1.5)
            ? (1.0 - localUv.y)
            : ((u_edge < 2.5) ? (1.0 - localUv.x) : localUv.x));

    // Sample TRUE LIVE 2-PASS SEPARABLE GAUSSIAN BLURRED SCENE behind the Superbar
    vec3 blurredBg = texture2D(tex, clamp(v_coords, vec2(0.001), vec2(0.999))).rgb;
    float luma = dot(blurredBg, vec3(0.299, 0.587, 0.114));

    float blurBal = u_glass_balances.x;
    float afterBal = u_glass_balances.y;
    float colorBal = u_glass_balances.z;

    // Authentic Win7 SP1 `TaskBar2Composited::TaskBar` (IMAGE/845, 1x3) submerged underwater glass:
    //   1. Energy-normalized 4-parameter DWM glass base (`sumBal -> ~1.017`, exact match to Win7 SP1 2K oracle)
    //   2. Uniform 58/255 (22.75%) dark-smoked glass body — ZERO diagonal specular streaks,
    //      ZERO bright upper-half white spotlight sheen!
    //   3. Crisp 1px desktop-facing outer dark edge (rgba(0,0,0, 153/255 = 0.600)) +
    //      1px inner translucent white hairline (rgba(255,255,255, 102/255 = 0.400)) composited
    //      directly over the pre-smoked `dwmGlass` layer.
    float sumBal = max(0.001, blurBal + afterBal + colorBal);
    float normGain = min(1.12, 1.017 / sumBal);
    vec3 dwmGlass = (blurredBg * blurBal
                   + (luma * u_tint_rgb) * afterBal
                   + u_tint_rgb * colorBal) * normGain;

    vec3 rgb = dwmGlass * (1.0 - 0.2275);

    if (u_maximized > 0.5) {
        // Win7 maximized-window dark smoked Superbar transition (still calm & glare-free)
        vec3 maxGlass = (blurredBg * (blurBal * 0.34)
                       + (luma * u_tint_rgb) * (afterBal * 0.28)
                       + u_tint_rgb * (colorBal * 0.85 + 0.05)) * normGain;
        rgb = mix(rgb, maxGlass * 0.54, 0.78);
    }

    // Exact 1px outer dark border (px=0.5: 60% black) + 1px inner translucent white rim (px=1.5: 40% white)
    float outerDark = 1.0 - smoothstep(0.75, 1.05, edgeDist);
    float innerWhite = smoothstep(0.95, 1.25, edgeDist) * (1.0 - smoothstep(1.75, 2.05, edgeDist));
    vec3 outerCol = dwmGlass * (1.0 - 0.600);
    vec3 innerCol = mix(dwmGlass, vec3(1.0), 0.400);
    rgb = mix(rgb, innerCol, innerWhite);
    rgb = mix(rgb, outerCol, outerDark);

    // Procedural Start Orb ONLY when external Start Orb texture is unavailable
    if (u_draw_proc_orb > 0.5) {
        vec2 orbCenter = isVert ? vec2(u_bar_size.x * 0.5, 28.0) : vec2(28.0, u_bar_size.y * 0.5);
        vec2 op = px - orbCenter;
        float od = length(op);
        if (od <= 21.5) {
            float orbMask = 1.0 - smoothstep(20.2, 21.5, od);
            vec2 on = op / 21.0;
            vec3 orbCol = mix(vec3(0.05, 0.34, 0.62), vec3(0.16, 0.72, 0.94), clamp(on.y * 0.7 + 0.45, 0.0, 1.0));
            float dome = smoothstep(0.05, -0.85, on.y) * (1.0 - smoothstep(0.2, 0.95, length(on - vec2(0.0, -0.35)))) * 0.65;
            orbCol += vec3(0.92, 0.98, 1.0) * dome;
            if (abs(on.x) < 0.48 && abs(on.y) < 0.46 && abs(on.x) > 0.05 && abs(on.y) > 0.05) {
                if (on.x < 0.0 && on.y < 0.0) orbCol = mix(orbCol, vec3(0.94, 0.31, 0.14), 0.92);
                else if (on.x > 0.0 && on.y < 0.0) orbCol = mix(orbCol, vec3(0.49, 0.78, 0.12), 0.92);
                else if (on.x < 0.0 && on.y > 0.0) orbCol = mix(orbCol, vec3(0.12, 0.62, 0.96), 0.92);
                else orbCol = mix(orbCol, vec3(0.99, 0.78, 0.08), 0.92);
            }
            float rim = smoothstep(18.0, 19.6, od) * (1.0 - smoothstep(19.8, 21.2, od));
            orbCol = mix(orbCol, vec3(0.90, 0.97, 1.0), rim * 0.74);
            rgb = mix(rgb, orbCol, orbMask);
        }
        // Procedural Show Desktop glass strip fallback ONLY when BYOA show-desktop sprite is absent
        float alongPx = isVert ? px.y : px.x;
        float alongSpan = isVert ? u_bar_size.y : u_bar_size.x;
        if (alongPx >= alongSpan - 16.0) {
            float darkLine = 1.0 - smoothstep(0.0, 0.9, abs(alongPx - (alongSpan - 15.5)));
            float whiteLine = 1.0 - smoothstep(0.0, 0.9, abs(alongPx - (alongSpan - 14.5)));
            rgb = mix(rgb, rgb * 0.45, darkLine * 0.65);
            rgb = mix(rgb, vec3(0.92, 0.97, 1.0), whiteLine * 0.36);
        }
    }

    gl_FragColor = vec4(clamp(rgb, 0.0, 1.0) * alpha, alpha);
}
"#;

/// User-tinted Win7 OpaqueBlend & non-FBO Aero7 Glass Frame pixel shader.
/// Honors exact user `u_tint_rgb`, `u_glass_balances`, `u_maximized`, `u_hover_glow`, `u_btn_state`,
/// and `u_draw_proc_caption` when `!enable_blur || !glass_transparency` or nested non-FBO fallback.
pub const AERO_FRAME_FALLBACK_PIXEL_SHADER: &str = r#"
precision highp float;
varying vec2 v_coords;
uniform vec2 size;
uniform float alpha;
uniform vec2 u_origin;
uniform float u_shadow_pad;
uniform float u_focused;
uniform float u_maximized;
uniform vec3 u_hover_glow;
uniform vec4 u_btn_state;
uniform float u_radius;
uniform float u_title_h;
uniform float u_bezel;
uniform vec4 u_ext_margins;
uniform float u_has_ssd;
uniform vec3 u_tint_rgb;
uniform vec4 u_glass_balances;
uniform float u_draw_proc_caption;
#ifdef DEBUG_FLAGS
uniform float tint;
#endif

float sdRoundRect(vec2 p, vec2 b, float r) {
    vec2 q = abs(p) - b + vec2(r);
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}

void main() {
    vec2 elemPx = v_coords * size;
    vec2 frameSize = max(size - vec2(u_shadow_pad * 2.0), vec2(1.0));
    vec2 px = elemPx - vec2(u_shadow_pad);
    vec2 halfFrame = frameSize * 0.5;
    vec2 centered = px - halfFrame;
    float effRadius = (u_maximized > 0.5) ? 0.0 : u_radius;

    float dist = sdRoundRect(centered, halfFrame - vec2(0.5), effRadius);
    if (dist > 0.55) {
        if (u_shadow_pad <= 0.5 || u_maximized > 0.5) discard;
        vec2 shOffset = vec2(0.0, mix(2.0, 4.0, u_focused));
        float sDist = sdRoundRect(centered - shOffset, halfFrame - vec2(0.5), effRadius + 1.0);
        float spread = max(u_shadow_pad - shOffset.y - 1.0, 1.0);
        float edgeCutoff = 1.0 - smoothstep(spread * 0.54, spread, max(sDist, 0.0));
        float umbra = exp(-max(sDist, 0.0) * (4.8 / spread));
        float penumbra = exp(-max(sDist, 0.0) * (2.2 / spread));
        float sh = (umbra * 0.66 + penumbra * 0.34) * edgeCutoff;
        float shAlpha = sh * mix(0.24, 0.54, u_focused) * alpha;
        if (shAlpha < 0.003) discard;
        gl_FragColor = vec4(vec3(0.004, 0.012, 0.032) * shAlpha, shAlpha);
        return;
    }

    float shapeAlpha = 1.0 - smoothstep(-0.55, 0.55, dist);
    float cavX0 = u_bezel + u_ext_margins.x;
    float cavX1 = frameSize.x - u_bezel - u_ext_margins.y;
    float cavY0 = u_title_h + u_ext_margins.z;
    float cavY1 = frameSize.y - u_bezel - u_ext_margins.w;
    bool hasOpaqueCavity = (cavX1 > cavX0 + 2.0) && (cavY1 > cavY0 + 2.0);
    if (hasOpaqueCavity && px.x > cavX0 && px.x < cavX1 && px.y > cavY0 && px.y < cavY1) {
        discard;
    }

    // Authentic Win7 OpaqueBlend: blends user chroma tint cleanly across active/backdrop/maximized!
    vec3 activeCol = mix(vec3(0.18, 0.24, 0.32), u_tint_rgb, clamp(u_glass_balances.z + 0.22, 0.35, 0.96));
    vec3 backdropCol = mix(vec3(0.68, 0.72, 0.77), u_tint_rgb * 0.55 + vec3(0.36), 0.42);
    vec3 baseCol = mix(backdropCol, activeCol, u_focused);
    if (u_maximized > 0.5) {
        baseCol = mix(baseCol * 0.58 + vec3(0.03, 0.05, 0.08), u_tint_rgb * 0.35 + vec3(0.04, 0.06, 0.10), 0.55);
    }

    float glassBandH = max(u_title_h + u_ext_margins.z, 36.0);
    float topSheen = pow(max(0.0001, 1.0 - clamp(px.y / max(glassBandH * 0.95, 1.0), 0.0, 1.0)), 2.0)
                     * mix(0.08, 0.16, u_focused);
    float upperGlass = smoothstep(glassBandH * 0.54, glassBandH * 0.42, px.y) * mix(0.03, 0.075, u_focused);
    vec2 screenPx = u_origin + elemPx;
    float s = fract((screenPx.x * 0.866 - screenPx.y * 0.500) / 880.0);
    float w1 = smoothstep(0.04, 0.14, s) * (1.0 - smoothstep(0.22, 0.34, s));
    float w2 = smoothstep(0.56, 0.65, s) * (1.0 - smoothstep(0.71, 0.82, s));
    float streaks = (w1 * 0.18 + w2 * 0.10) * u_glass_balances.w * mix(0.38, 0.90, u_focused);

    vec3 rgb = baseCol + vec3(0.92, 0.97, 1.0) * (topSheen + upperGlass + streaks);
    // Win7 OpaqueBlend is solid (alpha=1.0 * shapeAlpha * alpha) when blur/transparency is disabled!
    float outAlpha = shapeAlpha * alpha;

    if (u_has_ssd > 0.5) {
        if (u_draw_proc_caption > 0.5) {
            float rightInset = (u_maximized > 0.5) ? 6.0 : 9.0;
            float closeX1 = frameSize.x - rightInset;
            float closeX0 = closeX1 - 54.0;
            float maxX0 = closeX0 - 34.0;
            float minX0 = maxX0 - 34.0;
            float btnY0 = (u_maximized > 0.5) ? 0.0 : 1.0;
            float btnY1 = btnY0 + ((u_maximized > 0.5) ? 20.0 : 24.0);
            bool enMin = u_btn_state.y > 0.5;
            bool enMax = u_btn_state.z > 0.5;
            bool enCls = u_btn_state.w > 0.5;
            bool loneClose = (!enMin && !enMax);
            float capLeft = loneClose ? closeX0 : minX0;
            if (px.y >= btnY0 && px.y <= btnY1 && px.x >= capLeft && px.x <= closeX1) {
                bool isClose = loneClose || (px.x >= closeX0);
                bool isMax = (!isClose && px.x >= maxX0);
                bool isEnabled = isClose ? enCls : (isMax ? enMax : enMin);
                bool isPressed = isEnabled && (
                    (isClose && u_btn_state.x > 2.5)
                    || (isMax && u_btn_state.x > 1.5 && u_btn_state.x < 2.5)
                    || (!isClose && !isMax && u_btn_state.x > 0.5 && u_btn_state.x < 1.5)
                );
                float localY = (px.y - btnY0) / max(btnY1 - btnY0, 1.0);
                float upperHalf = smoothstep(0.52, 0.46, localY);
                float hov = isEnabled ? (isClose ? u_hover_glow.z : (isMax ? u_hover_glow.y : u_hover_glow.x)) : 0.0;
                vec3 btnCol;
                if (isClose) {
                    if (isPressed) {
                        btnCol = vec3(0.58, 0.11, 0.08) + vec3(0.85, 0.42, 0.36) * (upperHalf * 0.10);
                    } else {
                        btnCol = mix(vec3(0.54, 0.56, 0.60), mix(vec3(0.78, 0.18, 0.12), vec3(0.96, 0.24, 0.14), hov), max(u_focused, hov))
                               + vec3(1.0, 0.68, 0.60) * (upperHalf * 0.24);
                    }
                } else {
                    if (isPressed) {
                        btnCol = mix(rgb * 0.58, vec3(0.11, 0.36, 0.64), 0.76) + vec3(0.70, 0.88, 1.0) * (upperHalf * 0.08);
                    } else {
                        btnCol = mix(rgb + vec3(0.92, 0.97, 1.0) * (upperHalf * 0.20), vec3(0.24, 0.66, 0.96), hov * 0.78);
                    }
                }
                vec2 gPx = isPressed ? (px - vec2(1.0, 1.0)) : px;
                float glyph = 0.0;
                float cy = (btnY0 + btnY1) * 0.5;
                if (isClose) {
                    vec2 g = gPx - vec2((closeX0 + closeX1) * 0.5, cy);
                    if (abs(g.x) <= 5.2 && abs(g.y) <= 4.5) {
                        glyph = max(1.0 - smoothstep(0.9, 1.7, abs(g.x - g.y)), 1.0 - smoothstep(0.9, 1.7, abs(g.x + g.y)));
                    }
                } else if (isMax) {
                    float mcx = (maxX0 + closeX0) * 0.5;
                    if (u_maximized > 0.5) {
                        // Authentic Win7 Restore overlapping double-box glyph
                        vec2 front = gPx - vec2(mcx - 1.5, cy + 1.5);
                        vec2 back = gPx - vec2(mcx + 1.5, cy - 1.5);
                        bool inFront = abs(front.x) <= 3.8 && abs(front.y) <= 3.2;
                        bool frontStroke = inFront && (abs(front.x) >= 2.6 || abs(front.y) >= 2.1 || front.y <= -1.2);
                        bool inBack = abs(back.x) <= 3.8 && abs(back.y) <= 3.2;
                        bool backStroke = inBack && !inFront && (abs(back.x) >= 2.6 || abs(back.y) >= 2.1 || back.y <= -1.2);
                        if (frontStroke || backStroke) glyph = 1.0;
                    } else {
                        vec2 g = abs(gPx - vec2(mcx, cy));
                        if (g.x <= 5.5 && g.y <= 4.5 && (g.x >= 4.0 || g.y >= 3.0 || (gPx.y - cy < -2.0))) glyph = 1.0;
                    }
                } else {
                    vec2 g = gPx - vec2((minX0 + maxX0) * 0.5, cy + 3.0);
                    if (abs(g.x) <= 5.0 && abs(g.y) <= 1.2) glyph = 1.0;
                }
                rgb = mix(btnCol, vec3(1.0), glyph * (isEnabled ? 0.96 : 0.35));
            }
        }
        if (hasOpaqueCavity && u_maximized < 0.5 && dist < -1.8) {
            vec2 c = (vec2(cavX0, cavY0) + vec2(cavX1, cavY1)) * 0.5;
            vec2 h = (vec2(cavX1, cavY1) - vec2(cavX0, cavY0)) * 0.5;
            vec2 d = abs(px - c) - h;
            float cavDist = length(max(d, 0.0)) + min(max(d.x, d.y), 0.0);
            if (cavDist >= 0.0 && cavDist < 1.15) {
                rgb = mix(rgb, vec3(0.05, 0.14, 0.25), 0.70);
            } else if (cavDist >= 1.15 && cavDist < 2.25 && dist < -2.3) {
                rgb = mix(rgb, vec3(0.96, 0.99, 1.0), 0.48);
            }
        }
    }

    if (u_maximized < 0.5) {
        float outerDark = smoothstep(-1.45, -0.35, dist) * (1.0 - smoothstep(-0.1, 0.55, dist));
        float innerWhite = smoothstep(-2.6, -1.65, dist) * (1.0 - smoothstep(-1.25, -0.55, dist));
        rgb = mix(rgb, vec3(0.95, 0.99, 1.0), innerWhite * 0.88);
        rgb = mix(rgb, vec3(0.02, 0.07, 0.14), outerDark * 0.92);
    }
    gl_FragColor = vec4(clamp(rgb, 0.0, 1.0) * outAlpha, outAlpha);
}
"#;

/// User-tinted Win7 OpaqueBlend & Nested Winit Superbar pixel shader (4-edge aware + solid opaque mode).
pub const AERO_TASKBAR_FALLBACK_PIXEL_SHADER: &str = r#"
precision highp float;
varying vec2 v_coords;
uniform vec2 size;
uniform float alpha;
uniform vec3 u_tint_rgb;
uniform vec4 u_glass_balances;
uniform float u_maximized;
uniform float u_draw_proc_orb;
uniform float u_edge;
uniform float u_opaque;
#ifdef DEBUG_FLAGS
uniform float tint;
#endif

void main() {
    vec2 px = v_coords * size;
    vec2 uv = v_coords;
    bool isVert = u_edge >= 1.5;
    float edgeDist = (u_edge < 0.5)
        ? px.y
        : ((u_edge < 1.5)
            ? (size.y - px.y)
            : ((u_edge < 2.5) ? (size.x - px.x) : px.x));
    float crossUv = (u_edge < 0.5)
        ? uv.y
        : ((u_edge < 1.5)
            ? (1.0 - uv.y)
            : ((u_edge < 2.5) ? (1.0 - uv.x) : uv.x));

    vec3 base = mix(vec3(0.09, 0.17, 0.27), u_tint_rgb * 0.52 + vec3(0.04, 0.07, 0.11), clamp(u_glass_balances.z + 0.22, 0.28, 0.88));
    if (u_maximized > 0.5) {
        base = base * 0.52 + vec3(0.015, 0.03, 0.055);
    }
    // Calm submerged smoked taskbar without bright white top spotlight glare
    vec3 rgb = base * (1.0 - 0.18);
    float outerDark = 1.0 - smoothstep(0.75, 1.05, edgeDist);
    float innerWhite = smoothstep(0.95, 1.25, edgeDist) * (1.0 - smoothstep(1.75, 2.05, edgeDist));
    rgb = mix(rgb, mix(base, vec3(1.0), 0.40), innerWhite);
    rgb = mix(rgb, base * 0.40, outerDark);

    if (u_draw_proc_orb > 0.5) {
        float alongPx = isVert ? px.y : px.x;
        float alongSpan = isVert ? size.y : size.x;
        if (alongPx >= alongSpan - 15.0) {
            float sep = 1.0 - smoothstep(0.0, 1.4, abs(alongPx - (alongSpan - 15.0)));
            rgb = mix(rgb, vec3(0.90, 0.96, 1.0), sep * 0.36);
        }
    }
    float baseAlpha = (u_opaque > 0.5) ? 1.0 : clamp(0.86 + innerWhite * 0.06 + outerDark * 0.08, 0.0, 1.0);
    float outAlpha = baseAlpha * alpha;
    gl_FragColor = vec4(clamp(rgb, 0.0, 1.0) * outAlpha, outAlpha);
}
"#;

/// Phase 2: Hardware 9-Slice Atlas Sub-Rect Shader for Win7 `STREAM/971` (`dwm_atlas.png` 1357x780).
/// Blits caption button capsules, 125% DPI glyphs, outer hover bloom glows, top bevels & shadows
/// from a single shared GPU atlas with half-texel clamping (zero atlas bleeding).
pub const AERO_ATLAS_9SLICE_SHADER: &str = r#"#version 100

//_DEFINES_

#if defined(EXTERNAL)
#extension GL_OES_EGL_image_external : require
#endif

precision highp float;
#if defined(EXTERNAL)
uniform samplerExternalOES tex;
#else
uniform sampler2D tex;
#endif

uniform float alpha;
varying vec2 v_coords;
uniform vec2 u_atlas_size; // (1357.0, 780.0)
uniform vec4 u_src_rect;   // (x, y, w, h) in atlas texels
uniform vec2 u_dst_size;   // destination element size in logical px
uniform vec4 u_margins;    // 9-slice sizing margins (left, right, top, bottom) in texels
uniform float u_opacity;   // extra smooth animation opacity multiplier

#if defined(DEBUG_FLAGS)
uniform float tint;
#endif

float mapNineSlice(float p, float dstLen, float srcLen, float m0, float m1) {
    float effM0 = min(m0, dstLen * 0.5);
    float effM1 = min(m1, dstLen * 0.5);
    if (m0 <= 0.01 && m1 <= 0.01) {
        return (p / max(dstLen, 0.001)) * srcLen;
    }
    if (p < effM0) {
        return p;
    }
    if (p > dstLen - effM1) {
        return srcLen - (dstLen - p);
    }
    float innerDst = max(dstLen - effM0 - effM1, 0.001);
    float innerSrc = max(srcLen - m0 - m1, 0.001);
    return m0 + ((p - effM0) / innerDst) * innerSrc;
}

void main() {
    vec2 dstPx = clamp(v_coords, vec2(0.0), vec2(1.0)) * u_dst_size;
    float sx = mapNineSlice(dstPx.x, u_dst_size.x, u_src_rect.z, u_margins.x, u_margins.y);
    float sy = mapNineSlice(dstPx.y, u_dst_size.y, u_src_rect.w, u_margins.z, u_margins.w);

    vec2 lo = (u_src_rect.xy + vec2(0.5)) / max(u_atlas_size, vec2(1.0));
    vec2 hi = (u_src_rect.xy + u_src_rect.zw - vec2(0.5)) / max(u_atlas_size, vec2(1.0));
    vec2 uv = clamp((u_src_rect.xy + vec2(sx, sy)) / max(u_atlas_size, vec2(1.0)), lo, max(lo, hi));

    vec4 texel = texture2D(tex, uv);
    float mul = alpha * u_opacity;
    if (texel.a * mul < 0.002) {
        discard;
    }
    gl_FragColor = texel * mul;
}
"#;

/// Rounded Frosted Glass Panel Texture Shader (Start Menu, Aero Peek bar, Alt+Tab, Win+P, Flyouts, Aero Snap preview).
pub const AERO_GLASS_PANEL_TEX_SHADER: &str = r#"#version 100

//_DEFINES_

#if defined(EXTERNAL)
#extension GL_OES_EGL_image_external : require
#endif

precision highp float;
#if defined(EXTERNAL)
uniform samplerExternalOES tex;
#else
uniform sampler2D tex;
#endif

uniform float alpha;
varying vec2 v_coords;
uniform vec2 u_uv_min;
uniform vec2 u_uv_size;
uniform vec2 u_total_size;
uniform vec2 u_origin;
uniform float u_shadow_pad;
uniform float u_radius;
uniform vec4 u_corner_radii;    // (rTL, rTR, rBR, rBL) — supports Win7 Start Menu square bottom seated on Superbar!
uniform float u_is_snap;        // 0.0 = generic panel, 1.0 = Aero Snap preview, 2.0 = Win7 Start Menu StartPanelPriv
uniform vec3 u_tint_rgb;
uniform vec4 u_glass_balances;

#if defined(DEBUG_FLAGS)
uniform float tint;
#endif

float sdRoundRect4(vec2 p, vec2 b, vec4 r4) {
    // r4 = (rTL, rTR, rBR, rBL) in screen-space (+Y downward)
    float rx = (p.x > 0.0) ? ((p.y > 0.0) ? r4.z : r4.y) : ((p.y > 0.0) ? r4.w : r4.x);
    vec2 q = abs(p) - b + vec2(rx);
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - rx;
}

void main() {
    vec2 localUv = (v_coords - u_uv_min) / max(u_uv_size, vec2(0.0001));
    vec2 elemPx = localUv * u_total_size;
    vec2 panelSize = max(u_total_size - vec2(u_shadow_pad * 2.0), vec2(1.0));
    vec2 px = elemPx - vec2(u_shadow_pad);
    vec2 panelUv = clamp(px / panelSize, vec2(0.0), vec2(1.0));
    vec2 centered = px - panelSize * 0.5;
    vec4 r4 = (u_corner_radii.x + u_corner_radii.y + u_corner_radii.z + u_corner_radii.w > 0.01)
        ? u_corner_radii
        : vec4(u_radius);
    float dist = sdRoundRect4(centered, panelSize * 0.5 - vec2(0.5), r4);

    if (dist > 0.55) {
        if (u_shadow_pad <= 0.5) discard;
        // Clip downward drop shadow cleanly where a bottom-docked Start Menu meets the Superbar
        if (u_is_snap > 1.5 && r4.z < 0.5 && r4.w < 0.5 && px.y > panelSize.y + 0.5) discard;
        if (u_is_snap > 1.5 && r4.x < 0.5 && r4.y < 0.5 && px.y < -0.5) discard;
        float sDist = sdRoundRect4(centered - vec2(1.0, 2.0), panelSize * 0.5 - vec2(0.5), r4 + vec4(1.0));
        float shAlpha = exp(-max(sDist, 0.0) * (2.6 / max(u_shadow_pad, 1.0))) * ((u_is_snap > 1.5) ? 0.36 : 0.46) * alpha;
        if (shAlpha < 0.003) discard;
        gl_FragColor = vec4(vec3(0.008, 0.02, 0.05) * shAlpha, shAlpha);
        return;
    }

    float shapeAlpha = 1.0 - smoothstep(-0.55, 0.55, dist);
    vec3 blurredBg = texture2D(tex, clamp(v_coords, vec2(0.001), vec2(0.999))).rgb;
    float luma = dot(blurredBg, vec3(0.299, 0.587, 0.114));

    vec3 rgb;
    if (u_is_snap > 1.5) {
        // Authentic Win7 SP1 `StartMenuComposited::StartPanelPriv` smoked slate-blue underwater glass:
        // Energy-normalized 4-param DWM glass + Win7's signature vertical U-shaped smoked-slate belly
        // (deep calm smoked slate around v=0.47 for razor-crisp white Places text, gently opening at top & bottom)
        // with ZERO milky top spotlight washout or harsh diagonal streaks!
        float blurBal = u_glass_balances.x;
        float afterBal = u_glass_balances.y;
        float colorBal = u_glass_balances.z;
        float sumBal = max(0.001, blurBal + afterBal + colorBal);
        float normGain = min(1.12, 1.017 / sumBal);
        vec3 dwmGlass = (blurredBg * blurBal
                       + (luma * u_tint_rgb) * afterBal
                       + u_tint_rgb * colorBal) * normGain;
        float dv = (panelUv.y - 0.47) / 0.38;
        float smoke = clamp(mix(0.11, 0.03, panelUv.y) + 0.565 * exp(-(dv * dv)), 0.04, 0.72);
        rgb = dwmGlass * (1.0 - smoke) + vec3(0.015, 0.022, 0.028) * smoke;

        // Win7 Start Menu crisp 1px dark navy outer edge + 1px refined translucent white inner bevel
        float outerDark = smoothstep(-1.35, -0.30, dist) * (1.0 - smoothstep(-0.05, 0.55, dist));
        float innerWhite = smoothstep(-2.45, -1.50, dist) * (1.0 - smoothstep(-1.10, -0.45, dist));
        rgb = mix(rgb, vec3(0.92, 0.97, 1.0), innerWhite * 0.54);
        rgb = mix(rgb, vec3(0.04, 0.13, 0.21), outerDark * 0.84);
        float outAlpha = shapeAlpha * alpha;
        gl_FragColor = vec4(clamp(rgb, 0.0, 1.0) * outAlpha, outAlpha);
        return;
    } else if (u_is_snap > 0.5) {
        // Crystal translucent Aero Snap / Aero Peek glass sheet
        rgb = mix(blurredBg, vec3(0.68, 0.86, 1.0), 0.28);
    } else {
        float blurBal = u_glass_balances.x;
        float afterBal = u_glass_balances.y;
        float colorBal = u_glass_balances.z;
        rgb = blurredBg * (blurBal * 0.95)
            + (luma * u_tint_rgb) * (afterBal * 0.90)
            + u_tint_rgb * (colorBal * 1.15)
            + vec3(0.028, 0.036, 0.048);
    }

    // Screen-space 60-deg top-left-to-bottom-right (\) glass reflection sheen (generic non-Start panels)
    vec2 screenPx = u_origin + elemPx;
    float s = fract((screenPx.x * 0.866 - screenPx.y * 0.500) / 880.0);
    float sheen = (smoothstep(0.05, 0.15, s) * (1.0 - smoothstep(0.23, 0.35, s)) * 0.13
                 + smoothstep(0.56, 0.65, s) * (1.0 - smoothstep(0.71, 0.82, s)) * 0.07)
                 * u_glass_balances.w;
    rgb += vec3(0.94, 0.985, 1.0) * (sheen + pow(max(0.0001, 1.0 - panelUv.y), 2.3) * 0.12);

    float outerDark = smoothstep(-1.45, -0.35, dist) * (1.0 - smoothstep(-0.08, 0.55, dist));
    float innerWhite = smoothstep(-2.55, -1.55, dist) * (1.0 - smoothstep(-1.15, -0.45, dist));
    rgb = mix(rgb, vec3(0.96, 0.99, 1.0), innerWhite * 0.88);
    rgb = mix(rgb, vec3(0.02, 0.06, 0.12), outerDark * 0.86);
    float outAlpha = ((u_is_snap > 0.5) ? 0.56 : 1.0) * shapeAlpha * alpha;
    gl_FragColor = vec4(clamp(rgb, 0.0, 1.0) * outAlpha, outAlpha);
}
"#;

/// True GPU 3D Perspective X-Axis Tilt Homography Shader for Windows 7 Window Animations.
///
/// Replicates Win7 SP1 DWM's signature 3D perspective open/close/minimize/unminimize animation:
/// tilts the window snapshot smoothly around its horizontal X-axis (bottom edge recedes into depth
/// with `1/z` perspective-correct UVs, symmetric horizontal foreshortening, scale, and smooth AA).
pub const WINDOW_ANIM_3D_TEX_SHADER: &str = r#"#version 100

//_DEFINES_

#if defined(EXTERNAL)
#extension GL_OES_EGL_image_external : require
#endif

precision highp float;
#if defined(EXTERNAL)
uniform samplerExternalOES tex;
#else
uniform sampler2D tex;
#endif

uniform float alpha;
varying vec2 v_coords;
uniform float u_tilt_x;  // 0.0 = flat, +0.08 = bottom edge tilted backward into screen (Win7 Open/Close)
uniform float u_scale;   // uniform scale around center (e.g. 0.93..1.0)

#if defined(DEBUG_FLAGS)
uniform float tint;
#endif

void main() {
    // Undo uniform scale centered on the window quad
    float invScale = 1.0 / max(u_scale, 0.15);
    vec2 uv = (v_coords - vec2(0.5)) * invScale + vec2(0.5);
    if (uv.x < 0.0 || uv.x > 1.0 || uv.y < 0.0 || uv.y > 1.0) {
        discard;
    }

    // 3D perspective X-axis tilt: top edge at zNear=1.0, bottom edge recedes to zFar=1.0 + tilt*2.2
    float tilt = clamp(u_tilt_x, -0.18, 0.18);
    float zTop = (tilt >= 0.0) ? 1.0 : (1.0 - tilt * 2.2);
    float zBot = (tilt >= 0.0) ? (1.0 + tilt * 2.2) : 1.0;

    // Perspective-correct vertical UV interpolation (`1/z`)
    float invZ = mix(1.0 / zTop, 1.0 / zBot, uv.y);
    float srcY = ((uv.y / zBot) / invZ);
    float zAtY = mix(zTop, zBot, srcY);

    // Horizontal foreshortening proportional to `1 / zAtY`
    float halfW = 0.5 / zAtY;
    float srcX = (uv.x - 0.5) / max(halfW * 2.0, 0.05) + 0.5;

    if (srcX < 0.0 || srcX > 1.0 || srcY < 0.0 || srcY > 1.0) {
        discard;
    }

    vec4 col = texture2D(tex, clamp(vec2(srcX, srcY), vec2(0.001), vec2(0.999)));
    float aaX = smoothstep(0.0, 0.004, srcX) * (1.0 - smoothstep(0.996, 1.0, srcX));
    float aaY = smoothstep(0.0, 0.005, srcY) * (1.0 - smoothstep(0.995, 1.0, srcY));
    // `col.rgb` is ALREADY premultiplied by `col.a` from the FBO — add scaled sheen and multiply ONLY by edge/anim alpha!
    float edgeAlpha = aaX * aaY * alpha;
    float outA = col.a * edgeAlpha;
    vec3 sheen = vec3(0.08, 0.14, 0.22) * abs(tilt) * 1.4 * col.a;
    vec3 premulRgb = clamp(col.rgb + sheen, 0.0, col.a) * edgeAlpha;
    gl_FragColor = vec4(premulRgb, outA);
}
"#;

/// True Hardware 3D Perspective Homography Shader for Windows 7 Flip 3D (`Super+Tab`).
pub const FLIP3D_TEX_SHADER: &str = r#"#version 100

//_DEFINES_

#if defined(EXTERNAL)
#extension GL_OES_EGL_image_external : require
#endif

precision highp float;
#if defined(EXTERNAL)
uniform samplerExternalOES tex;
#else
uniform sampler2D tex;
#endif

uniform float alpha;
varying vec2 v_coords;
uniform float u_tilt;      // 0.0 = flat, 1.0 = full Win7 Flip 3D perspective slant
uniform float u_selected;  // 1.0 = frontmost focused card, 0.0 = deeper card
uniform float u_depth;     // normalized depth index 0.0 (front) .. 1.0 (back)
uniform vec4 u_uv_crop;    // normalized (u0, v0, u1, v1) crop inside thumbnail texture (default 0,0,1,1)

#if defined(DEBUG_FLAGS)
uniform float tint;
#endif

void main() {
    vec2 uv = v_coords;

    // 3D perspective trapezoid: left edge near camera = tall, right edge deeper into screen = foreshortened
    float shrink = 0.24 * clamp(u_tilt, 0.0, 1.0);
    float topEdge = mix(0.02, 0.02 + shrink * 0.72, uv.x);
    float botEdge = mix(0.98, 0.98 - shrink * 1.15, uv.x);

    // Perspective-correct horizontal depth warp (`1 / z` interpolation)
    float zNear = 1.0;
    float zFar = 1.0 + 0.52 * clamp(u_tilt, 0.0, 1.0);
    float invZ = mix(1.0 / zNear, 1.0 / zFar, uv.x);
    float srcX = ((uv.x / zFar) / invZ);
    float spanY = max(botEdge - topEdge, 0.001);
    float srcY = (uv.y - topEdge) / spanY;

    // Soft cast drop shadow right below the 3D card
    if (srcX < 0.0 || srcX > 1.0 || srcY < 0.0 || srcY > 1.0) {
        if (srcX >= -0.02 && srcX <= 1.02 && srcY > 1.0 && srcY < 1.16) {
            float sh = (1.0 - smoothstep(1.0, 1.16, srcY)) * 0.34 * (1.0 - u_depth * 0.5) * alpha;
            gl_FragColor = vec4(vec3(0.01, 0.03, 0.08) * sh, sh);
            return;
        }
        discard;
    }

    vec2 cropMin = clamp(u_uv_crop.xy, vec2(0.0), vec2(0.998));
    vec2 cropMax = clamp(max(u_uv_crop.zw, cropMin + vec2(0.002)), vec2(0.002), vec2(1.0));
    vec2 sampleUv = mix(cropMin, cropMax, clamp(vec2(srcX, srcY), vec2(0.002), vec2(0.998)));
    vec4 texCol = texture2D(tex, sampleUv);
    vec3 rgb = texCol.rgb;

    // Atmospheric depth fade + subtle Win7 blue-glass Fresnel sheen on tilted card
    float dim = 1.0 - clamp(u_depth * 0.22, 0.0, 0.45);
    rgb *= dim;
    float fresnel = pow(uv.x, 1.6) * 0.14 * clamp(u_tilt, 0.0, 1.0);
    rgb += vec3(0.55, 0.80, 1.0) * fresnel;

    // Crisp Win7 glass card border (luminous cyan-white rim for front selected card)
    float borderX = min(srcX, 1.0 - srcX);
    float borderY = min(srcY, 1.0 - srcY);
    if (borderX < 0.008 || borderY < 0.010) {
        vec3 rimCol = mix(vec3(0.70, 0.84, 0.96), vec3(0.82, 0.96, 1.0), u_selected);
        rgb = mix(rgb, rimCol, mix(0.65, 0.95, u_selected));
    }

    // Smooth anti-aliased silhouette edge along top/bottom tilted perspective borders
    float aaY = smoothstep(0.0, 0.006, srcY) * (1.0 - smoothstep(0.994, 1.0, srcY));
    float aaX = smoothstep(0.0, 0.004, srcX) * (1.0 - smoothstep(0.996, 1.0, srcX));
    float outAlpha = aaX * aaY * alpha;
    gl_FragColor = vec4(clamp(rgb, 0.0, 1.0) * outAlpha, outAlpha);
}
"#;

/// Pure CPU mirror of `AERO_TASKBAR_TEX_SHADER` (`TaskBar2Composited::TaskBar` IMAGE/845 optics)
/// used for mathematical verification against the real Windows 7 SP1 2K oracle.
#[allow(dead_code)]
pub fn eval_win7_taskbar_glass_rgb(
    blurred_bg: [f32; 3],
    tint_rgb: [f32; 3],
    balances: [f32; 4],
    edge_dist: f32,
    maximized: bool,
) -> [f32; 3] {
    fn smoothstep(e0: f32, e1: f32, x: f32) -> f32 {
        let t = ((x - e0) / (e1 - e0)).clamp(0.0, 1.0);
        t * t * (3.0 - 2.0 * t)
    }
    let luma = 0.299 * blurred_bg[0] + 0.587 * blurred_bg[1] + 0.114 * blurred_bg[2];
    let (blur_bal, after_bal, color_bal) = (balances[0], balances[1], balances[2]);
    let sum_bal = (blur_bal + after_bal + color_bal).max(0.001);
    let norm_gain = (1.017 / sum_bal).min(1.12);
    let mut dwm_glass = [0.0f32; 3];
    for c in 0..3 {
        dwm_glass[c] = (blurred_bg[c] * blur_bal
            + (luma * tint_rgb[c]) * after_bal
            + tint_rgb[c] * color_bal)
            * norm_gain;
    }
    let mut rgb = [
        dwm_glass[0] * (1.0 - 0.2275),
        dwm_glass[1] * (1.0 - 0.2275),
        dwm_glass[2] * (1.0 - 0.2275),
    ];
    if maximized {
        for c in 0..3 {
            let max_g = (blurred_bg[c] * (blur_bal * 0.34)
                + (luma * tint_rgb[c]) * (after_bal * 0.28)
                + tint_rgb[c] * (color_bal * 0.85 + 0.05))
                * norm_gain;
            rgb[c] = rgb[c] * (1.0 - 0.78) + (max_g * 0.54) * 0.78;
        }
    }
    let outer_dark = 1.0 - smoothstep(0.75, 1.05, edge_dist);
    let inner_white =
        smoothstep(0.95, 1.25, edge_dist) * (1.0 - smoothstep(1.75, 2.05, edge_dist));
    for c in 0..3 {
        let outer_col = dwm_glass[c] * (1.0 - 0.600);
        let inner_col = dwm_glass[c] * (1.0 - 0.400) + 0.400;
        rgb[c] = rgb[c] * (1.0 - inner_white) + inner_col * inner_white;
        rgb[c] = rgb[c] * (1.0 - outer_dark) + outer_col * outer_dark;
        rgb[c] = rgb[c].clamp(0.0, 1.0);
    }
    rgb
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_win7_taskbar_submerged_glass_matches_sp1_oracle_without_specular_glare() {
        // Real Win7 SP1 Harmony wallpaper sample behind taskbar (x=1200..2000, y=1395..1438):
        // bg RGB ≈ (24.0, 151.9, 243.1)/255, Sky Glass tint = (116, 184, 252)/255, default t=0.30 balances.
        let bg = [24.0 / 255.0, 151.9 / 255.0, 243.1 / 255.0];
        let tint = [116.0 / 255.0, 184.0 / 255.0, 252.0 / 255.0];
        let bal = [0.440, 0.418, 0.075, 0.50];

        let luma255 = |rgb: [f32; 3]| (0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]) * 255.0;

        // 1. Top 1px outer dark edge (y=0, edge_dist=0.5): real Win7 L=44.5
        let rim_dark = eval_win7_taskbar_glass_rgb(bg, tint, bal, 0.5, false);
        assert!(
            (luma255(rim_dark) - 44.5).abs() <= 2.5,
            "Outer dark edge mismatch: L={:.1} vs Win7 44.5",
            luma255(rim_dark)
        );

        // 2. Second row inner translucent white hairline (y=1, edge_dist=1.5): real Win7 L=168.7
        let rim_light = eval_win7_taskbar_glass_rgb(bg, tint, bal, 1.5, false);
        assert!(
            (luma255(rim_light) - 168.7).abs() <= 3.0,
            "Inner white hairline mismatch: L={:.1} vs Win7 168.7",
            luma255(rim_light)
        );

        // 3. Submerged underwater body (y=5..48): real Win7 L=82.5..85.8 with ZERO top glare gradient!
        let top_body = eval_win7_taskbar_glass_rgb(bg, tint, bal, 5.5, false);
        let mid_body = eval_win7_taskbar_glass_rgb(bg, tint, bal, 25.5, false);
        let bot_body = eval_win7_taskbar_glass_rgb(bg, tint, bal, 48.5, false);
        assert!(
            (luma255(top_body) - 85.8).abs() <= 3.0,
            "Top body too bright/glary: L={:.1} vs Win7 85.8",
            luma255(top_body)
        );
        // Zero vertical spotlight glare over uniform background!
        assert!((luma255(top_body) - luma255(mid_body)).abs() < 1e-4);
        assert!((luma255(mid_body) - luma255(bot_body)).abs() < 1e-4);

        // 4. Maximized dark-smoked shift stays darker & calm
        let max_body = eval_win7_taskbar_glass_rgb(bg, tint, bal, 25.5, true);
        assert!(
            luma255(max_body) < luma255(mid_body) - 20.0,
            "Maximized taskbar should smoke darker: max={:.1} normal={:.1}",
            luma255(max_body),
            luma255(mid_body)
        );

        // 5. Shader source must NOT declare repeating diagonal glare streaks or milky topSheen
        assert!(!AERO_TASKBAR_TEX_SHADER.contains("float topSheen"));
        assert!(!AERO_TASKBAR_TEX_SHADER.contains("float streaks"));
    }

    #[test]
    fn test_win7_startmenu_glass_matches_sp1_smoked_slate_oracle() {
        // Real Win7 SP1 2K Start Menu right-column glass optical oracle over Harmony wallpaper:
        // top v=0.03 L~139, mid belly v=0.47 L~75 (deep calm smoked slate so white text pops!),
        // bottom v=0.91 L~145 (translucent bottom glow behind Shutdown split button).
        let tint = [0.455f32, 0.722, 0.988];
        let bal = [0.58f32, 0.28, 0.14, 0.34];
        let lum = |c: [f32; 3]| (0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]) * 255.0;

        let top_bg = [120.8 / 255.0, 227.0 / 255.0, 246.0 / 255.0];
        let mid_bg = [173.0 / 255.0, 239.0 / 255.0, 249.5 / 255.0];
        let bot_bg = [119.2 / 255.0, 220.9 / 255.0, 241.9 / 255.0];

        let top_l = lum(eval_win7_startmenu_glass_rgb(top_bg, tint, bal, 0.03));
        let mid_l = lum(eval_win7_startmenu_glass_rgb(mid_bg, tint, bal, 0.47));
        let bot_l = lum(eval_win7_startmenu_glass_rgb(bot_bg, tint, bal, 0.91));

        assert!((top_l - 139.0).abs() < 8.0, "Start Menu top L={top_l:.1} drifted from Win7 139.0");
        assert!((mid_l - 75.0).abs() < 6.0, "Start Menu mid belly L={mid_l:.1} drifted from Win7 75.0");
        assert!((bot_l - 145.0).abs() < 8.0, "Start Menu bottom L={bot_l:.1} drifted from Win7 145.0");
        assert!(
            mid_l + 40.0 < top_l && mid_l + 40.0 < bot_l,
            "Start Menu must preserve Win7 U-shaped smoked-slate belly"
        );
        assert!(AERO_GLASS_PANEL_TEX_SHADER.contains("sdRoundRect4"));
    }

    #[test]
    fn test_ssd_frame_shader_seamless_caption_and_double_bevel_cavity() {
        assert!(AERO_GLASS_FRAME_TEX_SHADER.contains("vec3 ssdTopCol"));
        assert!(AERO_GLASS_FRAME_TEX_SHADER.contains("float cavDist = sdBox2D"));
        assert!(AERO_GLASS_FRAME_TEX_SHADER.contains("vec3 upperCrystal"));
        assert!(AERO_GLASS_FRAME_TEX_SHADER.contains("vec3 lowerRuby"));
    }

    #[test]
    fn test_win7_ssd_analytic_shadow_dark_and_zero_at_quad_edges() {
        let frame = [1418.0f32, 1005.0];
        let pad_act = 24.0f32;
        let pad_inact = 12.0f32;

        // 1. All 4 edges right outside an active restored SSD window receive purely dark shadow (never white ghost!)
        let top_near = eval_win7_ssd_drop_shadow_alpha([frame[0] * 0.5, -2.0], frame, pad_act, true);
        let left_near = eval_win7_ssd_drop_shadow_alpha([-2.0, frame[1] * 0.5], frame, pad_act, true);
        let right_near = eval_win7_ssd_drop_shadow_alpha([frame[0] + 2.0, frame[1] * 0.5], frame, pad_act, true);
        let bot_near = eval_win7_ssd_drop_shadow_alpha([frame[0] * 0.5, frame[1] + 2.0], frame, pad_act, true);

        assert!(top_near > 0.12 && top_near < 0.30, "top_near={top_near}");
        assert!((left_near - right_near).abs() < 1e-4, "left={left_near} != right={right_near}");
        assert!(left_near > top_near && bot_near > left_near, "expected bottom > side > top shadow");
        assert!(bot_near > 0.45 && bot_near <= 0.55, "bot_near={bot_near}");

        // 2. Smooth cutoff hits exact 0.0 strictly before ALL 4 outer quad boundaries (zero sharp clipping seam!)
        for (pad, focused) in [(pad_act, true), (pad_inact, false)] {
            assert_eq!(eval_win7_ssd_drop_shadow_alpha([frame[0] * 0.5, -pad], frame, pad, focused), 0.0);
            assert_eq!(eval_win7_ssd_drop_shadow_alpha([-pad, frame[1] * 0.5], frame, pad, focused), 0.0);
            assert_eq!(eval_win7_ssd_drop_shadow_alpha([frame[0] + pad, frame[1] * 0.5], frame, pad, focused), 0.0);
            assert_eq!(eval_win7_ssd_drop_shadow_alpha([frame[0] * 0.5, frame[1] + pad], frame, pad, focused), 0.0);
        }

        // 3. Both primary & fallback shaders use dark shadow RGB (0.004, 0.012, 0.032) and shOffset-aware spread
        assert!(AERO_GLASS_FRAME_TEX_SHADER.contains("vec3(0.004, 0.012, 0.032)"));
        assert!(AERO_GLASS_FRAME_TEX_SHADER.contains("u_shadow_pad - shOffset.y - 1.0"));
        assert!(AERO_FRAME_FALLBACK_PIXEL_SHADER.contains("u_shadow_pad - shOffset.y - 1.0"));
    }
}

/// Pure CPU mirror of `AERO_GLASS_FRAME_TEX_SHADER` outer analytic dark drop shadow alpha.
#[allow(dead_code)]
pub fn eval_win7_ssd_drop_shadow_alpha(
    px: [f32; 2],
    frame_size: [f32; 2],
    shadow_pad: f32,
    focused: bool,
) -> f32 {
    if shadow_pad <= 0.5 {
        return 0.0;
    }
    let half = [frame_size[0] * 0.5, frame_size[1] * 0.5];
    let centered = [px[0] - half[0], px[1] - half[1]];
    let sh_y = if focused { 4.0f32 } else { 2.0f32 };
    let r = 9.0f32;
    let b = [half[0] - 0.5, half[1] - 0.5];
    let sd_rr = |p: [f32; 2], rad: f32| -> f32 {
        let qx = p[0].abs() - b[0] + rad;
        let qy = p[1].abs() - b[1] + rad;
        let ox = qx.max(0.0);
        let oy = qy.max(0.0);
        (ox * ox + oy * oy).sqrt() + qx.max(qy).min(0.0) - rad
    };
    let s_dist = sd_rr([centered[0], centered[1] - sh_y], r).max(0.0);
    let spread = (shadow_pad - sh_y - 1.0).max(1.0);
    let t = ((s_dist - spread * 0.54) / (spread - spread * 0.54)).clamp(0.0, 1.0);
    let edge_cutoff = 1.0 - t * t * (3.0 - 2.0 * t);
    let umbra = (-s_dist * (4.8 / spread)).exp();
    let penumbra = (-s_dist * (2.2 / spread)).exp();
    let sh = (umbra * 0.66 + penumbra * 0.34) * edge_cutoff;
    let alpha = sh * if focused { 0.54 } else { 0.24 };
    if alpha < 0.003 { 0.0 } else { alpha }
}

/// Pure CPU mirror of `AERO_GLASS_PANEL_TEX_SHADER` Start Menu (`u_is_snap > 1.5`) smoked slate-blue glass.
#[allow(dead_code)]
pub fn eval_win7_startmenu_glass_rgb(
    blurred_bg: [f32; 3],
    tint_rgb: [f32; 3],
    balances: [f32; 4],
    panel_v: f32,
) -> [f32; 3] {
    let luma = 0.299 * blurred_bg[0] + 0.587 * blurred_bg[1] + 0.114 * blurred_bg[2];
    let (blur_bal, after_bal, color_bal) = (balances[0], balances[1], balances[2]);
    let sum_bal = (blur_bal + after_bal + color_bal).max(0.001);
    let norm_gain = (1.017 / sum_bal).min(1.12);
    let mut dwm_glass = [0.0f32; 3];
    for c in 0..3 {
        dwm_glass[c] = (blurred_bg[c] * blur_bal
            + (luma * tint_rgb[c]) * after_bal
            + tint_rgb[c] * color_bal)
            * norm_gain;
    }
    let v = panel_v.clamp(0.0, 1.0);
    let dv = (v - 0.47) / 0.38;
    let base_mix = 0.11 * (1.0 - v) + 0.03 * v;
    let smoke = (base_mix + 0.565 * (-dv * dv).exp()).clamp(0.04, 0.72);
    let ambient = [0.015f32, 0.022, 0.028];
    [
        (dwm_glass[0] * (1.0 - smoke) + ambient[0] * smoke).clamp(0.0, 1.0),
        (dwm_glass[1] * (1.0 - smoke) + ambient[1] * smoke).clamp(0.0, 1.0),
        (dwm_glass[2] * (1.0 - smoke) + ambient[2] * smoke).clamp(0.0, 1.0),
    ]
}
