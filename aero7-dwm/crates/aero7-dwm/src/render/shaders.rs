//! GLES 100 fragment shaders for aero7-dwm PoC-1:
//! - Pixel shaders (no `#version`, auto-prepended by Smithay): `WALLPAPER_SHADER`, `CURSOR_SHADER`
//! - Texture shaders (`#version 100` + `//_DEFINES_`):
//!   - `BLUR_DOWN_TEX_SHADER` (5-tap Dual-Kawase downsample pass)
//!   - `BLUR_UP_TEX_SHADER` (8-tap Dual-Kawase tent upsample pass)
//!   - `AERO_GLASS_FRAME_TEX_SHADER` (True live FBO frosted glass SSD frame + `aero_dwm_v1` extended glass + soft drop shadow + caption buttons)
//!   - `AERO_TASKBAR_TEX_SHADER` (True live FBO frosted glass 50px Win7 Superbar + Start Orb + Show Desktop strip)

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

/// Dual-Kawase 5-tap Downsample Texture Shader (Pass 1 & Pass 2 of FBO blur pyramid).
pub const BLUR_DOWN_TEX_SHADER: &str = r#"#version 100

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
uniform vec2 u_halfpixel;
uniform float u_offset;

#if defined(DEBUG_FLAGS)
uniform float tint;
#endif

void main() {
    vec2 o = u_halfpixel * u_offset;
    vec4 sum = texture2D(tex, clamp(v_coords, vec2(0.001), vec2(0.999))) * 4.0;
    sum += texture2D(tex, clamp(v_coords - o, vec2(0.001), vec2(0.999)));
    sum += texture2D(tex, clamp(v_coords + o, vec2(0.001), vec2(0.999)));
    sum += texture2D(tex, clamp(v_coords + vec2(o.x, -o.y), vec2(0.001), vec2(0.999)));
    sum += texture2D(tex, clamp(v_coords - vec2(o.x, -o.y), vec2(0.001), vec2(0.999)));
    gl_FragColor = vec4((sum.rgb / 8.0) * alpha, alpha);
}
"#;

/// Dual-Kawase 8-tap Tent Upsample Texture Shader (Pass 3 of FBO blur pyramid -> smooth Win7 DWM frost).
pub const BLUR_UP_TEX_SHADER: &str = r#"#version 100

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
uniform vec2 u_halfpixel;
uniform float u_offset;

#if defined(DEBUG_FLAGS)
uniform float tint;
#endif

void main() {
    vec2 o = u_halfpixel * u_offset;
    vec4 sum = vec4(0.0);
    sum += texture2D(tex, clamp(v_coords + vec2(-o.x * 2.0, 0.0), vec2(0.001), vec2(0.999)));
    sum += texture2D(tex, clamp(v_coords + vec2(-o.x, o.y), vec2(0.001), vec2(0.999))) * 2.0;
    sum += texture2D(tex, clamp(v_coords + vec2(0.0, o.y * 2.0), vec2(0.001), vec2(0.999)));
    sum += texture2D(tex, clamp(v_coords + vec2(o.x, o.y), vec2(0.001), vec2(0.999))) * 2.0;
    sum += texture2D(tex, clamp(v_coords + vec2(o.x * 2.0, 0.0), vec2(0.001), vec2(0.999)));
    sum += texture2D(tex, clamp(v_coords + vec2(o.x, -o.y), vec2(0.001), vec2(0.999))) * 2.0;
    sum += texture2D(tex, clamp(v_coords + vec2(0.0, -o.y * 2.0), vec2(0.001), vec2(0.999)));
    sum += texture2D(tex, clamp(v_coords + vec2(-o.x, -o.y), vec2(0.001), vec2(0.999))) * 2.0;
    gl_FragColor = vec4((sum.rgb / 12.0) * alpha, alpha);
}
"#;

/// True Live FBO Frosted Glass Server-Side Window Frame + `aero_dwm_v1` Extended Glass + Soft Drop Shadow.
///
/// Samples `tex` (the live multi-pass Dual-Kawase blurred backdrop behind this window), renders:
///   1. Soft outer Win7 drop shadow inside the `u_shadow_pad` outer halo;
///   2. Rounded Win7 glass frame (`u_radius` px) with true optical backdrop refraction & frost;
///   3. Seamless `aero_dwm_v1` extended glass into the client area (`u_ext_margins = vec4(l, r, t, b)`);
///   4. Screen-space locked diagonal Aero reflection streaks (`u_origin`);
///   5. Sculpted glossy Win7 Min / Max / Crimson Close capsule buttons (when `u_has_ssd > 0.5`).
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

uniform vec2 u_uv_min;        // top-left UV of this element inside the blurred screen texture
uniform vec2 u_uv_size;       // UV span of this element inside the blurred screen texture
uniform vec2 u_total_size;    // element logical size including shadow pad
uniform vec2 u_origin;        // element top-left in screen logical px (locks diagonal streaks)
uniform float u_shadow_pad;   // outer drop shadow padding in logical px (e.g. 14.0)
uniform float u_focused;      // 1.0 = active sapphire glass, 0.0 = backdrop silver glass
uniform vec3 u_hover_glow;    // smooth 225ms-in / 1000ms-out glow [min, max, close]
uniform float u_radius;       // outer corner radius (8.0 px)
uniform float u_title_h;      // SSD titlebar height (36.0 px, or 0.0 for blur-only client)
uniform float u_bezel;        // SSD side/bottom border thickness (9.0 px, or 0.0)
uniform vec4 u_ext_margins;   // aero_dwm_v1 extended glass margins (left, right, top, bottom)
uniform float u_has_ssd;      // 1.0 = draw SSD caption cluster & bevels, 0.0 = client blur-behind only
uniform vec3 u_tint_rgb;      // Live Win7 glass tint color (ADR-0004 L15)
uniform float u_tint_alpha;   // Live calibrated active glass tint alpha (Win7 SP1 default 0.2582)

#if defined(DEBUG_FLAGS)
uniform float tint;
#endif

float sdRoundRect(vec2 p, vec2 b, float r) {
    vec2 q = abs(p) - b + vec2(r);
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}

void main() {
    vec2 localUv = (v_coords - u_uv_min) / max(u_uv_size, vec2(0.0001));
    vec2 elemPx = localUv * u_total_size;

    // Frame coordinates relative to the glass frame (excluding shadow padding)
    vec2 frameSize = max(u_total_size - vec2(u_shadow_pad * 2.0), vec2(1.0));
    vec2 px = elemPx - vec2(u_shadow_pad);
    vec2 halfFrame = frameSize * 0.5;
    vec2 centered = px - halfFrame;

    // Outer rounded rectangle SDF of the actual Aero Glass window frame
    float dist = sdRoundRect(centered, halfFrame - vec2(0.5), u_radius);

    // 1. Outside glass frame -> soft Win7 outer drop shadow
    if (dist > 0.55) {
        if (u_shadow_pad <= 0.5) {
            discard;
        }
        // Subtle downward offset for realistic Win7 top-lit shadow depth
        float sDist = sdRoundRect(centered - vec2(0.0, 2.5), halfFrame - vec2(0.5), u_radius + 1.0);
        float spread = max(u_shadow_pad - 1.0, 1.0);
        float sh = exp(-max(sDist, 0.0) * (2.9 / spread));
        float shAlpha = sh * mix(0.24, 0.44, u_focused) * alpha;
        if (shAlpha < 0.003) {
            discard;
        }
        vec3 shCol = vec3(0.01, 0.03, 0.07);
        gl_FragColor = vec4(shCol * shAlpha, shAlpha);
        return;
    }

    float shapeAlpha = 1.0 - smoothstep(-0.55, 0.55, dist);

    // 2. Determine inner opaque client cavity (respecting seamless `aero_dwm_v1` extended glass margins!)
    float cavX0 = u_bezel + u_ext_margins.x;
    float cavX1 = frameSize.x - u_bezel - u_ext_margins.y;
    float cavY0 = u_title_h + u_ext_margins.z;
    float cavY1 = frameSize.y - u_bezel - u_ext_margins.w;

    bool hasOpaqueCavity = (cavX1 > cavX0 + 2.0) && (cavY1 > cavY0 + 2.0);
    if (hasOpaqueCavity && px.x > cavX0 && px.x < cavX1 && px.y > cavY0 && px.y < cavY1) {
        discard;
    }

    // 3. Sample TRUE LIVE MULTI-PASS BLURRED BACKDROP behind this exact screen pixel!
    vec3 blurredBg = texture2D(tex, clamp(v_coords, vec2(0.002), vec2(0.998))).rgb;

    // Win7 SP1 DWM Calibrated Per-Channel Optical Compositing (`win7_optics_report.json`):
    // Physically inverted law: I = frostedBg * (1 - effAlpha) + tint * effAlpha
    //   Active default  (u_tint_alpha=0.2582): effAlpha=(0.3690, 0.2574, 0.1481), trans=(0.6310, 0.7426, 0.8519)
    //   Backdrop        (u_focused=0.0):       effAlpha=(0.0653, 0.0732, 0.0849), trans=(0.9347, 0.9268, 0.9151)
    float luma = dot(blurredBg, vec3(0.299, 0.587, 0.114));
    vec3 frostedBg = mix(blurredBg, vec3(luma), mix(0.08, 0.04, u_focused));
    float intensityScale = clamp(u_tint_alpha / 0.2582, 0.25, 2.2);
    vec3 effAlphaActive = clamp(vec3(0.3690, 0.2574, 0.1481) * intensityScale, 0.04, 0.85);
    vec3 effAlphaBackdrop = vec3(0.0653, 0.0732, 0.0849);
    vec3 effAlpha = mix(effAlphaBackdrop, effAlphaActive, u_focused);

    vec3 activeTint = u_tint_rgb;                     // Default Win7 SP1 RGB(51, 96, 200)
    vec3 backdropTint = vec3(0.6976, 0.7298, 0.7675); // Calibrated Win7 SP1 RGB(177.9, 186.1, 195.7)
    vec3 tintCol = mix(backdropTint, activeTint, u_focused);
    vec3 rgb = frostedBg * (vec3(1.0) - effAlpha) + tintCol * effAlpha;

    // Vertical Win7 glass titlebar top sheen + subtle mid-titlebar glass crease
    float topSheen = pow(max(0.0001, 1.0 - clamp(px.y / 38.0, 0.0, 1.0)), 2.2)
                     * mix(0.05, 0.12, u_focused);
    float glossSplit = smoothstep(20.0, 17.5, px.y) * mix(0.02, 0.045, u_focused);

    // Screen-space locked diagonal Win7 Aero reflection streaks (glide naturally during window drag!)
    vec2 screenPx = u_origin + elemPx;
    float diag = screenPx.x * 0.00105 + screenPx.y * 0.0022;
    float fd = fract(diag);
    float w1 = smoothstep(0.05, 0.20, fd) * (1.0 - smoothstep(0.20, 0.42, fd));
    float w2 = smoothstep(0.52, 0.62, fd) * (1.0 - smoothstep(0.62, 0.76, fd));
    float bodyAtten = mix(0.18, 1.0, 1.0 - smoothstep(28.0, 76.0, px.y));
    float streaks = (w1 * 0.10 + w2 * 0.055) * mix(0.25, 0.65, u_focused) * bodyAtten;

    rgb = clamp(rgb + vec3(0.92, 0.97, 1.0) * (topSheen + glossSplit + streaks), 0.0, 1.0);

    // 4. Win7 125% top-right capsule caption buttons (Close=54, Max=34, Min=34, H=24, right inset=9)
    if (u_has_ssd > 0.5) {
        float closeX1 = frameSize.x - 9.0;
        float closeX0 = closeX1 - 54.0;
        float maxX0 = closeX0 - 34.0;
        float minX0 = maxX0 - 34.0;
        float btnY0 = 1.0;
        float btnY1 = 25.0;

        if (px.y >= btnY0 && px.y <= btnY1 && px.x >= minX0 && px.x <= closeX1) {
            bool isClose = px.x >= closeX0;
            bool isMax = (!isClose && px.x >= maxX0);
            bool isMin = (!isClose && !isMax);

            float localY = (px.y - btnY0) / (btnY1 - btnY0);
            float upperHalf = smoothstep(0.52, 0.46, localY);

            vec3 btnCol;
            if (isClose) {
                float hover = clamp(u_hover_glow.z, 0.0, 1.0);
                vec3 cActive = mix(vec3(0.76, 0.16, 0.11), vec3(0.98, 0.28, 0.16), hover);
                vec3 cBack = mix(vec3(0.54, 0.42, 0.44), vec3(0.92, 0.25, 0.15), hover);
                btnCol = mix(cBack, cActive, u_focused);
                btnCol += vec3(1.0, 0.72, 0.62) * (upperHalf * 0.26 + hover * 0.24);
                btnCol += vec3(0.98, 0.32, 0.16) * (smoothstep(0.50, 1.0, localY) * (0.18 * u_focused + hover * 0.28));
            } else {
                float hover = clamp(isMax ? u_hover_glow.y : u_hover_glow.x, 0.0, 1.0);
                vec3 bNorm = mix(vec3(0.42, 0.54, 0.68), vec3(0.22, 0.48, 0.80), u_focused);
                vec3 bHov = vec3(0.18, 0.68, 0.99);
                btnCol = mix(bNorm, bHov, hover);
                btnCol += vec3(0.90, 0.98, 1.0) * (upperHalf * 0.28 + hover * 0.28);
            }

            float sep = (abs(px.x - closeX0) < 0.75 || abs(px.x - maxX0) < 0.75 ||
                         abs(px.x - minX0) < 0.75 || abs(px.x - closeX1) < 0.75 ||
                         abs(px.y - btnY1) < 0.85) ? 1.0 : 0.0;
            btnCol = mix(btnCol, vec3(0.08, 0.16, 0.28), sep * 0.65);

            float glyph = 0.0;
            if (isClose) {
                vec2 g = px - vec2((closeX0 + closeX1) * 0.5, (btnY0 + btnY1) * 0.5);
                if (abs(g.x) <= 5.2 && abs(g.y) <= 4.5) {
                    float d1 = abs(g.x - g.y);
                    float d2 = abs(g.x + g.y);
                    glyph = max(1.0 - smoothstep(0.9, 1.7, d1), 1.0 - smoothstep(0.9, 1.7, d2));
                }
            } else if (isMax) {
                vec2 g = abs(px - vec2((maxX0 + closeX0) * 0.5, (btnY0 + btnY1) * 0.5));
                if (g.x <= 5.5 && g.y <= 4.5) {
                    bool edge = (g.x >= 4.0 || g.y >= 3.0 || (px.y - (btnY0 + btnY1) * 0.5 < -2.0));
                    if (edge) glyph = 1.0;
                }
            } else if (isMin) {
                vec2 g = px - vec2((minX0 + maxX0) * 0.5, (btnY0 + btnY1) * 0.5 + 3.0);
                if (abs(g.x) <= 5.0 && abs(g.y) <= 1.2) {
                    glyph = 1.0;
                }
            }
            rgb = mix(rgb, mix(btnCol, vec3(1.0, 1.0, 1.0), glyph * 0.96), mix(0.84, 0.94, u_focused));
        }

        // Crisp 1px inner content frame border around the opaque cavity (automatically sits below extended glass!)
        if (hasOpaqueCavity) {
            float cDistX = min(abs(px.x - cavX0), abs(px.x - cavX1));
            float cDistY = min(abs(px.y - cavY0), abs(px.y - cavY1));
            bool nearCav = (px.x >= cavX0 - 1.5 && px.x <= cavX1 + 1.5 &&
                            px.y >= cavY0 - 1.5 && px.y <= cavY1 + 1.5);
            if (nearCav && (cDistX < 1.0 || cDistY < 1.0)) {
                rgb = mix(rgb, vec3(0.05, 0.14, 0.25), 0.60);
            }
        }
    }

    // 5. Outer Win7 double crystal rim bevel (1px dark hairline + 1px luminous white inner bevel)
    float outerDark = smoothstep(-1.45, -0.35, dist) * (1.0 - smoothstep(-0.1, 0.55, dist));
    float innerWhite = smoothstep(-2.6, -1.65, dist) * (1.0 - smoothstep(-1.25, -0.55, dist));
    rgb = mix(rgb, vec3(0.95, 0.99, 1.0), innerWhite * 0.88);
    rgb = mix(rgb, vec3(0.02, 0.07, 0.14), outerDark * 0.92);
    rgb = clamp(rgb, 0.0, 1.0);

    // Since `rgb` already incorporates the true blurred backdrop, output opaque inside the glass shape
    // with anti-aliased outer corner coverage (`shapeAlpha`)!
    float outAlpha = shapeAlpha * alpha;
    gl_FragColor = vec4(rgb * outAlpha, outAlpha);
}
"#;

/// True Live FBO Frosted Glass 50px Win7 Superbar Texture Shader (samples live full-scene blur!).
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
uniform float u_tint_alpha;

#if defined(DEBUG_FLAGS)
uniform float tint;
#endif

void main() {
    vec2 localUv = (v_coords - u_uv_min) / max(u_uv_size, vec2(0.0001));
    vec2 px = localUv * u_bar_size;

    // Sample TRUE LIVE MULTI-PASS BLURRED SCENE behind the 50px Superbar
    vec3 blurredBg = texture2D(tex, clamp(v_coords, vec2(0.002), vec2(0.998))).rgb;
    float luma = dot(blurredBg, vec3(0.299, 0.587, 0.114));
    vec3 frosted = mix(blurredBg, vec3(luma), 0.16);

    // Calibrated Win7 Superbar smoked sapphire glass blend driven by live Aero7 tint
    vec3 tbTint = u_tint_rgb * 0.56;
    vec3 rgb = mix(frosted, tbTint, clamp(u_tint_alpha * 2.0, 0.32, 0.72));

    float topSheen = pow(max(0.0001, 1.0 - localUv.y), 1.9) * 0.22;
    float lowerSettle = smoothstep(0.45, 1.0, localUv.y) * 0.12;
    float d = px.x * 0.00095 + px.y * 0.0040;
    float fd = fract(d);
    float streaks = smoothstep(0.08, 0.24, fd) * (1.0 - smoothstep(0.24, 0.44, fd)) * 0.14;

    rgb = rgb * (1.0 - lowerSettle) + vec3(0.90, 0.96, 1.0) * (topSheen + streaks);

    // Soft calibrated 1px dark outer + 1px translucent white inner top specular rim
    float outerDark = 1.0 - smoothstep(0.65, 1.25, px.y);
    float innerWhite = smoothstep(0.80, 1.18, px.y) * (1.0 - smoothstep(1.85, 2.35, px.y));
    rgb = mix(rgb, vec3(0.94, 0.985, 1.0), innerWhite * 0.62);
    rgb = mix(rgb, vec3(0.015, 0.055, 0.11), outerDark * 0.88);

    // Glowing procedural Aero7 Start Orb on bottom-left (cx=28, cy=25, r=21)
    vec2 orbCenter = vec2(28.0, u_bar_size.y * 0.5);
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

    // Right-edge Win7 Show Desktop glass strip (14px wide)
    if (px.x >= u_bar_size.x - 15.0) {
        float sep = 1.0 - smoothstep(0.0, 1.4, abs(px.x - (u_bar_size.x - 15.0)));
        rgb = mix(rgb + vec3(0.08, 0.12, 0.16), vec3(0.90, 0.96, 1.0), sep * 0.58);
    }

    gl_FragColor = vec4(clamp(rgb, 0.0, 1.0) * alpha, alpha);
}
"#;

/// Fallback translucent Aero7 Glass Frame pixel shader (for nested Winit on NVIDIA egl-wayland where
/// switching to `EGL_NO_SURFACE` offscreen FBOs unlatches the host `wl_egl_window` surface).
pub const AERO_FRAME_FALLBACK_PIXEL_SHADER: &str = r#"
precision highp float;
varying vec2 v_coords;
uniform vec2 size;
uniform float alpha;
uniform vec2 u_origin;
uniform float u_shadow_pad;
uniform float u_focused;
uniform float u_hover_btn;
uniform float u_radius;
uniform float u_title_h;
uniform float u_bezel;
uniform vec4 u_ext_margins;
uniform float u_has_ssd;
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

    float dist = sdRoundRect(centered, halfFrame - vec2(0.5), u_radius);
    if (dist > 0.55) {
        if (u_shadow_pad <= 0.5) discard;
        float sDist = sdRoundRect(centered - vec2(0.0, 2.5), halfFrame - vec2(0.5), u_radius + 1.0);
        float spread = max(u_shadow_pad - 1.0, 1.0);
        float shAlpha = exp(-max(sDist, 0.0) * (2.9 / spread)) * mix(0.24, 0.44, u_focused) * alpha;
        if (shAlpha < 0.003) discard;
        gl_FragColor = vec4(vec3(0.01, 0.03, 0.07) * shAlpha, shAlpha);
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

    vec3 baseCol = mix(vec3(0.46, 0.56, 0.68), vec3(0.14, 0.38, 0.74), u_focused);
    float glassBandH = max(u_title_h + u_ext_margins.z, 36.0);
    float topSheen = pow(max(0.0001, 1.0 - clamp(px.y / max(glassBandH * 0.95, 1.0), 0.0, 1.0)), 1.9)
                     * mix(0.14, 0.22, u_focused);
    vec2 screenPx = u_origin + elemPx;
    float fd = fract(screenPx.x * 0.00105 + screenPx.y * 0.0022);
    float w1 = smoothstep(0.05, 0.20, fd) * (1.0 - smoothstep(0.20, 0.42, fd));
    float w2 = smoothstep(0.52, 0.62, fd) * (1.0 - smoothstep(0.62, 0.76, fd));
    float streaks = (w1 * 0.22 + w2 * 0.13) * mix(0.38, 0.85, u_focused);

    vec3 rgb = baseCol + vec3(0.88, 0.96, 1.0) * (topSheen + streaks);
    float outAlpha = mix(0.58, 0.74, u_focused) * shapeAlpha * alpha;

    if (u_has_ssd > 0.5) {
        float closeX1 = frameSize.x - 9.0;
        float closeX0 = closeX1 - 54.0;
        float maxX0 = closeX0 - 34.0;
        float minX0 = maxX0 - 34.0;
        if (px.y >= 1.0 && px.y <= 25.0 && px.x >= minX0 && px.x <= closeX1) {
            bool isClose = px.x >= closeX0;
            bool isMax = (!isClose && px.x >= maxX0);
            float localY = (px.y - 1.0) / 24.0;
            float upperHalf = smoothstep(0.52, 0.46, localY);
            vec3 btnCol = isClose
                ? mix(vec3(0.54, 0.42, 0.44), vec3(0.76, 0.16, 0.11), u_focused) + vec3(1.0, 0.68, 0.60) * (upperHalf * 0.24)
                : mix(vec3(0.42, 0.54, 0.68), vec3(0.22, 0.48, 0.80), u_focused) + vec3(0.90, 0.97, 1.0) * (upperHalf * 0.26);
            float glyph = 0.0;
            if (isClose) {
                vec2 g = px - vec2((closeX0 + closeX1) * 0.5, 13.0);
                if (abs(g.x) <= 5.2 && abs(g.y) <= 4.5) {
                    glyph = max(1.0 - smoothstep(0.9, 1.7, abs(g.x - g.y)), 1.0 - smoothstep(0.9, 1.7, abs(g.x + g.y)));
                }
            } else if (isMax) {
                vec2 g = abs(px - vec2((maxX0 + closeX0) * 0.5, 13.0));
                if (g.x <= 5.5 && g.y <= 4.5 && (g.x >= 4.0 || g.y >= 3.0 || (px.y - 13.0 < -2.0))) glyph = 1.0;
            } else {
                vec2 g = px - vec2((minX0 + maxX0) * 0.5, 16.0);
                if (abs(g.x) <= 5.0 && abs(g.y) <= 1.2) glyph = 1.0;
            }
            rgb = mix(btnCol, vec3(1.0), glyph * 0.96);
            outAlpha = mix(0.84, 0.95, u_focused) * shapeAlpha * alpha;
        }
        if (hasOpaqueCavity) {
            float cDistX = min(abs(px.x - cavX0), abs(px.x - cavX1));
            float cDistY = min(abs(px.y - cavY0), abs(px.y - cavY1));
            if (px.x >= cavX0 - 1.5 && px.x <= cavX1 + 1.5 && px.y >= cavY0 - 1.5 && px.y <= cavY1 + 1.5 && (cDistX < 1.0 || cDistY < 1.0)) {
                rgb = mix(rgb, vec3(0.05, 0.14, 0.25), 0.65);
                outAlpha = max(outAlpha, 0.85 * alpha);
            }
        }
    }

    float outerDark = smoothstep(-1.45, -0.35, dist) * (1.0 - smoothstep(-0.1, 0.55, dist));
    float innerWhite = smoothstep(-2.6, -1.65, dist) * (1.0 - smoothstep(-1.25, -0.55, dist));
    rgb = mix(rgb, vec3(0.95, 0.99, 1.0), innerWhite * 0.88);
    rgb = mix(rgb, vec3(0.02, 0.07, 0.14), outerDark * 0.92);
    outAlpha = max(outAlpha, max(innerWhite * 0.82, outerDark * 0.90) * alpha);
    gl_FragColor = vec4(clamp(rgb, 0.0, 1.0) * outAlpha, outAlpha);
}
"#;

/// Fallback translucent Win7 Superbar pixel shader for Nested Winit.
pub const AERO_TASKBAR_FALLBACK_PIXEL_SHADER: &str = r#"
precision highp float;
varying vec2 v_coords;
uniform vec2 size;
uniform float alpha;
#ifdef DEBUG_FLAGS
uniform float tint;
#endif

void main() {
    vec2 px = v_coords * size;
    vec2 uv = v_coords;
    vec3 rgb = vec3(0.11, 0.28, 0.49) * (1.0 - smoothstep(0.45, 1.0, uv.y) * 0.14)
             + vec3(0.90, 0.96, 1.0) * (pow(max(0.0001, 1.0 - uv.y), 1.8) * 0.22);
    float outerDark = 1.0 - smoothstep(0.65, 1.25, px.y);
    float innerWhite = smoothstep(0.80, 1.18, px.y) * (1.0 - smoothstep(1.85, 2.35, px.y));
    rgb = mix(rgb, vec3(0.94, 0.985, 1.0), innerWhite * 0.58);
    rgb = mix(rgb, vec3(0.015, 0.055, 0.11), outerDark * 0.86);

    vec2 op = px - vec2(28.0, size.y * 0.5);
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
        rgb = mix(rgb, orbCol, orbMask);
    }
    if (px.x >= size.x - 15.0) {
        float sep = 1.0 - smoothstep(0.0, 1.4, abs(px.x - (size.x - 15.0)));
        rgb = mix(rgb + vec3(0.08, 0.12, 0.16), vec3(0.90, 0.96, 1.0), sep * 0.56);
    }
    float outAlpha = clamp(0.84 + innerWhite * 0.10 + outerDark * 0.12, 0.0, 0.96) * alpha;
    gl_FragColor = vec4(clamp(rgb, 0.0, 1.0) * outAlpha, outAlpha);
}
"#;

/// Rounded Frosted Glass Panel Texture Shader (used by Win7 Start Menu shell, Aero Peek card, and Aero Snap preview).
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
uniform float u_shadow_pad;
uniform float u_radius;
uniform float u_is_snap;

#if defined(DEBUG_FLAGS)
uniform float tint;
#endif

float sdRoundRect(vec2 p, vec2 b, float r) {
    vec2 q = abs(p) - b + vec2(r);
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}

void main() {
    vec2 localUv = (v_coords - u_uv_min) / max(u_uv_size, vec2(0.0001));
    vec2 elemPx = localUv * u_total_size;
    vec2 panelSize = max(u_total_size - vec2(u_shadow_pad * 2.0), vec2(1.0));
    vec2 px = elemPx - vec2(u_shadow_pad);
    vec2 centered = px - panelSize * 0.5;
    float dist = sdRoundRect(centered, panelSize * 0.5 - vec2(0.5), u_radius);

    if (dist > 0.55) {
        if (u_shadow_pad <= 0.5) discard;
        float sDist = sdRoundRect(centered - vec2(0.0, 3.0), panelSize * 0.5 - vec2(0.5), u_radius + 1.0);
        float shAlpha = exp(-max(sDist, 0.0) * (2.6 / max(u_shadow_pad, 1.0))) * 0.42 * alpha;
        if (shAlpha < 0.003) discard;
        gl_FragColor = vec4(vec3(0.01, 0.03, 0.07) * shAlpha, shAlpha);
        return;
    }

    float shapeAlpha = 1.0 - smoothstep(-0.55, 0.55, dist);
    vec3 blurredBg = texture2D(tex, clamp(v_coords, vec2(0.002), vec2(0.998))).rgb;
    float luma = dot(blurredBg, vec3(0.299, 0.587, 0.114));
    vec3 frosted = mix(blurredBg, vec3(luma), 0.16);

    vec3 glassTint = (u_is_snap > 0.5) ? vec3(0.55, 0.80, 0.99) : vec3(0.11, 0.28, 0.54);
    float blend = (u_is_snap > 0.5) ? 0.34 : 0.48;
    vec3 rgb = mix(frosted, glassTint, blend);

    // Subtle Win7 glass specular diagonal sheen
    float fd = fract((px.x * 0.0014) + (px.y * 0.0020));
    float sheen = smoothstep(0.06, 0.22, fd) * (1.0 - smoothstep(0.22, 0.44, fd)) * 0.14;
    rgb += vec3(0.92, 0.98, 1.0) * (sheen + pow(max(0.0001, 1.0 - localUv.y), 2.2) * 0.14);

    float outerDark = smoothstep(-1.5, -0.35, dist) * (1.0 - smoothstep(-0.1, 0.55, dist));
    float innerWhite = smoothstep(-2.6, -1.6, dist) * (1.0 - smoothstep(-1.2, -0.5, dist));
    rgb = mix(rgb, vec3(0.96, 0.99, 1.0), innerWhite * 0.90);
    rgb = mix(rgb, vec3(0.02, 0.08, 0.16), outerDark * 0.88);
    float outAlpha = ((u_is_snap > 0.5) ? 0.62 : 1.0) * shapeAlpha * alpha;
    gl_FragColor = vec4(clamp(rgb, 0.0, 1.0) * outAlpha, outAlpha);
}
"#;

/// True Hardware 3D Perspective Homography Shader for Windows 7 Flip 3D (`Super+Tab`).
///
/// Maps each live offscreen window snapshot texture onto a 3D perspective-foreshortened trapezoid
/// (left edge near camera = tall, right edge deeper into screen = foreshortened), with perspective-
/// correct texture UVs, Win7 sapphire crystal rim, and soft 3D depth shading!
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

#if defined(DEBUG_FLAGS)
uniform float tint;
#endif

void main() {
    vec2 uv = v_coords;

    // 3D perspective trapezoid: left edge spans [0.02..0.98], right edge foreshortens inward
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

    vec4 texCol = texture2D(tex, clamp(vec2(srcX, srcY), vec2(0.002), vec2(0.998)));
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
