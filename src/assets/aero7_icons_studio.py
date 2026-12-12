#!/usr/bin/env python3
"""
Aero7 Glass Studio Icon Engine (v0.4 - 1:1 Photorealistic Windows 7 Ultimate Aero Fidelity)
All icons are 100% original procedural SVG artwork authored on a high-precision 256x256 canvas
with multi-stop silky Aero gold/glass/chrome lighting, Gaussian ambient occlusion shadows,
curved Bezier glass refraction domes, and 1:1 Windows 7 Ultimate visual silhouettes.
"""

from __future__ import annotations

import math


# ---------------------------------------------------------------------------
# 1. PHOTOREALISTIC 256x256 STANDING 3D WINDOWS 7 AERO FOLDERS
# ---------------------------------------------------------------------------

def make_folder_svg(badge: str = "", open_style: bool = False, blue_glass: bool = False) -> str:
    """
    1:1 Windows 7 Ultimate Aero standing 3D perspective folder (256x256 canvas):
    - Silky multi-stop cream-to-amber-gold backplate with rounded tab & cast interior AO shadow
    - Rich photorealistic emerging 3D content per folder role (documents, download, music,
      pictures, videos, home, public, templates, search)
    - Foreshortened glossy open front cover flap with curved Bezier specular glass sheen,
      1px bright inner rim, warm bottom bounce light, and soft Gaussian ground shadow
    """
    if blue_glass:
        b0, b1, b2, b3, edge = "#e8f8ff", "#7cd0ff", "#2a8ee4", "#1258a8", "#0e4688"
        f0, f1, f2, f3, f4 = "#f4fcff", "#a4e4ff", "#4ab2f6", "#1d76d0", "#3092e6"
        spine = "#14549c"
    else:
        b0, b1, b2, b3, edge = "#fff7c8", "#f7d56a", "#df9f28", "#b97810", "#9c630c"
        f0, f1, f2, f3, f4 = "#fffde6", "#ffe88e", "#f7c748", "#dc961a", "#efb434"
        spine = "#b87910"

    # Emerging 3D content tucked cleanly inside the open folder pocket
    if badge == "documents":
        content_svg = '''
        <g filter="url(#softCast)">
          <!-- Rear curled document page -->
          <path d="M98,42 L192,62 C196,63 199,67 199,71 L199,212 L98,192 Z"
                fill="url(#paperBack)" stroke="#88a2bc" stroke-width="2.0"/>
          <!-- Front crisp porcelain document page with subtle top-right fold glow -->
          <path d="M88,48 L184,68 C188,69 191,73 191,77 L191,218 L88,197 Z"
                fill="url(#paperFront)" stroke="#7b96b2" stroke-width="2.2"/>
          <path d="M91,51 L182,70 L182,92 L91,73 Z" fill="#e6f1fc" fill-opacity="0.72"/>
          <!-- Crisp document heading & ruled lines -->
          <line x1="106" y1="84" x2="174" y2="98" stroke="#2d7dd2" stroke-width="5.2" stroke-linecap="round"/>
          <line x1="106" y1="104" x2="174" y2="118" stroke="#85a8cc" stroke-width="3.6" stroke-linecap="round"/>
          <line x1="106" y1="121" x2="170" y2="134" stroke="#85a8cc" stroke-width="3.6" stroke-linecap="round"/>
          <line x1="106" y1="138" x2="164" y2="150" stroke="#9ab8d6" stroke-width="3.6" stroke-linecap="round"/>
          <line x1="106" y1="155" x2="172" y2="169" stroke="#9ab8d6" stroke-width="3.6" stroke-linecap="round"/>
          <line x1="106" y1="172" x2="152" y2="181" stroke="#adc6de" stroke-width="3.6" stroke-linecap="round"/>
        </g>'''
    elif badge == "pictures":
        content_svg = '''
        <g filter="url(#softCast)">
          <!-- Thick white-bordered tilted glossy Win7 landscape photograph -->
          <path d="M94,68 L224,92 C228,93 230,96 230,100 L230,198 C230,202 227,204 223,203 L94,179 Z"
                fill="#ffffff" stroke="#7692ae" stroke-width="2.4"/>
          <clipPath id="picClip">
            <polygon points="103,78 221,100 221,192 103,170"/>
          </clipPath>
          <g clip-path="url(#picClip)">
            <rect x="98" y="74" width="128" height="124" fill="url(#picSky)"/>
            <!-- Luminous soft cumulus clouds -->
            <ellipse cx="145" cy="108" rx="34" ry="12" fill="#ffffff" fill-opacity="0.82"/>
            <ellipse cx="170" cy="104" rx="22" ry="10" fill="#ffffff" fill-opacity="0.90"/>
            <ellipse cx="198" cy="116" rx="26" ry="9" fill="#ffffff" fill-opacity="0.72"/>
            <!-- Sun glow -->
            <circle cx="195" cy="112" r="14" fill="#fff4a8" fill-opacity="0.92"/>
            <!-- Distant azure mountain ridge -->
            <path d="M100,148 L138,124 L172,142 L202,126 L224,148 L224,196 L100,196 Z" fill="#4f94c4"/>
            <!-- Sunlit emerald valley hills -->
            <path d="M100,162 C128,136 156,144 182,164 C198,150 212,154 226,170 L226,198 L100,198 Z" fill="url(#hillA)"/>
            <path d="M100,172 C132,154 166,162 226,192 L226,200 L100,200 Z" fill="url(#hillB)"/>
            <!-- Diagonal glossy photo print glass reflection -->
            <polygon points="103,78 188,94 142,178 103,170" fill="url(#photoGloss)"/>
          </g>
          <polygon points="103,78 221,100 221,192 103,170" fill="none" stroke="#b6cde2" stroke-width="1.4"/>
        </g>'''
    elif badge == "videos":
        content_svg = '''
        <g filter="url(#softCast)">
          <!-- 3D Glossy obsidian-sapphire cinema filmstrip -->
          <path d="M106,54 L216,74 C220,75 222,78 222,82 L222,216 C222,220 219,222 215,221 L106,201 Z"
                fill="url(#filmBody)" stroke="#0e1b2c" stroke-width="2.4"/>
          <!-- Backlit sprocket holes along left & right rails -->
          <g fill="#e4f2ff" fill-opacity="0.92">
            <rect x="112" y="66" width="9" height="11" rx="1.5"/>
            <rect x="112" y="88" width="9" height="11" rx="1.5"/>
            <rect x="112" y="110" width="9" height="11" rx="1.5"/>
            <rect x="112" y="132" width="9" height="11" rx="1.5"/>
            <rect x="112" y="154" width="9" height="11" rx="1.5"/>
            <rect x="112" y="176" width="9" height="11" rx="1.5"/>
            <rect x="206" y="83" width="9" height="11" rx="1.5"/>
            <rect x="206" y="105" width="9" height="11" rx="1.5"/>
            <rect x="206" y="127" width="9" height="11" rx="1.5"/>
            <rect x="206" y="149" width="9" height="11" rx="1.5"/>
            <rect x="206" y="171" width="9" height="11" rx="1.5"/>
            <rect x="206" y="193" width="9" height="11" rx="1.5"/>
          </g>
          <!-- Glowing Cinema Frame 1 (Cerulean sky & sunlit clouds) -->
          <polygon points="128,70 199,83 199,135 128,122" fill="url(#vidA)" stroke="#4c88c4" stroke-width="1.2"/>
          <ellipse cx="164" cy="96" rx="22" ry="7" fill="#ffffff" fill-opacity="0.55"/>
          <polygon points="128,122 156,104 178,118 199,110 199,135" fill="#174c86" fill-opacity="0.72"/>
          <!-- Glowing Cinema Frame 2 (Warm amber sunset horizon) -->
          <polygon points="128,136 199,149 199,202 128,189" fill="url(#vidB)" stroke="#b87c42" stroke-width="1.2"/>
          <circle cx="166" cy="170" r="11" fill="#fff2b0" fill-opacity="0.88"/>
          <polygon points="128,189 152,172 178,184 199,176 199,202" fill="#542214" fill-opacity="0.72"/>
          <!-- Diagonal glossy filmstrip reflection -->
          <polygon points="106,54 198,71 142,208 106,201" fill="url(#photoGloss)"/>
        </g>'''
    elif badge == "templates":
        content_svg = '''
        <g filter="url(#softCast)">
          <!-- Architectural blueprint template page -->
          <path d="M90,48 L194,68 C198,69 200,73 200,77 L200,216 L90,195 Z"
                fill="#ffffff" stroke="#6c8eb2" stroke-width="2.2"/>
          <polygon points="100,60 190,78 190,202 100,184" fill="url(#bpBlue)"/>
          <!-- Crisp white architectural drafting grid -->
          <g stroke="#ffffff" stroke-opacity="0.34" stroke-width="1.3">
            <line x1="100" y1="88" x2="190" y2="106"/>
            <line x1="100" y1="116" x2="190" y2="134"/>
            <line x1="100" y1="144" x2="190" y2="162"/>
            <line x1="100" y1="172" x2="190" y2="190"/>
            <line x1="122" y1="64" x2="122" y2="188"/>
            <line x1="145" y1="69" x2="145" y2="193"/>
            <line x1="168" y1="74" x2="168" y2="198"/>
          </g>
          <!-- Crisp white geometric blueprint circle & crosshairs -->
          <ellipse cx="146" cy="130" rx="24" ry="26" fill="none" stroke="#ffffff" stroke-opacity="0.88" stroke-width="2.4"/>
          <line x1="116" y1="124" x2="176" y2="136" stroke="#ffffff" stroke-opacity="0.72" stroke-width="1.8"/>
          <line x1="146" y1="98" x2="146" y2="162" stroke="#ffffff" stroke-opacity="0.72" stroke-width="1.8"/>
        </g>'''
    else:
        content_svg = '''
        <g>
          <!-- Crisp tucked ivory paper pages inside folder -->
          <path d="M88,48 L182,66 C185,67 187,70 187,74 L187,204 L88,185 Z"
                fill="url(#paperBack)" stroke="#92aac4" stroke-width="1.8"/>
          <path d="M82,56 L176,74 C179,75 181,78 181,82 L181,208 L82,189 Z"
                fill="url(#paperFront)" stroke="#85a0bc" stroke-width="1.9"/>
        </g>'''

    # Floating photorealistic 3D beveled front-right emblems (Win7 signature jewels!)
    front_emblem_svg = ""
    if badge == "download":
        front_emblem_svg = '''
        <g filter="url(#softCast)">
          <!-- 3D Jewel-Cut Translucent Aqua-Sapphire Downward Arrow (1:1 Win7 Downloads) -->
          <path d="M140,86 L184,86 C187,86 189,88 189,91 L189,144 L214,144 C218,144 220,149 217,152 L166,210 C163,213 159,213 156,210 L105,152 C102,149 104,144 108,144 L135,144 L135,91 C135,88 137,86 140,86 Z"
                fill="url(#dlJewel)" stroke="#0d4a8e" stroke-width="3.0" stroke-linejoin="round"/>
          <!-- Inner luminous white glass bevel & top curved sheen -->
          <path d="M141,90 L183,90 L183,148 L208,148 L162,202 L116,148 L141,148 Z"
                fill="none" stroke="#ffffff" stroke-opacity="0.62" stroke-width="2.2" stroke-linejoin="round"/>
          <path d="M139,90 L184,90 L184,132 C168,142 150,142 139,134 Z" fill="url(#jewelGloss)"/>
          <!-- Bottom luminous cyan bounce glow -->
          <polygon points="122,152 202,152 162,199" fill="url(#cyanBounce)"/>
        </g>'''
    elif badge == "music":
        front_emblem_svg = '''
        <g filter="url(#softCast)">
          <!-- 3D Sculpted Glossy Cobalt-Aqua Musical Note (1:1 Win7 Music) -->
          <path d="M156,182 L156,82 C156,78 160,76 164,78 C186,88 214,102 214,134 C214,154 202,166 188,172 C196,154 196,132 174,118 L174,190 C174,205 157,217 137,214 C120,211 110,198 114,185 C118,172 136,166 154,172 Z"
                fill="url(#dlJewel)" stroke="#0b4486" stroke-width="3.0" stroke-linejoin="round"/>
          <!-- Sculpted curved glass reflection on note head & flag -->
          <ellipse cx="139" cy="187" rx="16" ry="8" transform="rotate(-18 139 187)" fill="url(#jewelGloss)"/>
          <path d="M161,84 C182,94 205,107 207,130 C200,115 180,104 161,98 Z" fill="#ffffff" fill-opacity="0.56"/>
        </g>'''
    elif badge == "home":
        front_emblem_svg = '''
        <g filter="url(#softCast)">
          <!-- 3D Beveled Crystal Sapphire Aero House (Home folder) -->
          <path d="M164,96 L222,146 C225,149 223,154 219,154 L204,154 L204,204 C204,208 201,211 197,211 L131,211 C127,211 124,208 124,204 L124,154 L109,154 C105,154 103,149 106,146 Z"
                fill="url(#dlJewel)" stroke="#0c4484" stroke-width="3.0" stroke-linejoin="round"/>
          <!-- Roof top glossy glass sheen -->
          <polygon points="164,101 214,146 164,146" fill="#ffffff" fill-opacity="0.34"/>
          <polygon points="164,101 114,146 164,146" fill="#ffffff" fill-opacity="0.52"/>
          <!-- Glowing recessed porcelain doorway -->
          <rect x="150" y="166" width="28" height="43" rx="3" fill="url(#paperFront)" stroke="#125094" stroke-width="2.0"/>
          <circle cx="171" cy="188" r="2.6" fill="#2c7cd2"/>
        </g>'''
    elif badge == "public":
        front_emblem_svg = '''
        <g filter="url(#softCast)">
          <!-- Rear pearl-aqua glass user silhouette -->
          <circle cx="186" cy="126" r="18" fill="url(#pearlJewel)" stroke="#1c64a8" stroke-width="2.4"/>
          <path d="M156,192 C158,164 170,152 186,152 C202,152 214,164 216,192 Z"
                fill="url(#pearlJewel)" stroke="#1c64a8" stroke-width="2.4" stroke-linejoin="round"/>
          <!-- Foreground 3D glossy sapphire-aqua crystal user figure -->
          <circle cx="154" cy="134" r="21" fill="url(#dlJewel)" stroke="#0c4688" stroke-width="2.8"/>
          <ellipse cx="149" cy="125" rx="10" ry="6" fill="#ffffff" fill-opacity="0.54"/>
          <path d="M118,210 C121,176 135,162 154,162 C173,162 187,176 190,210 Z"
                fill="url(#dlJewel)" stroke="#0c4688" stroke-width="2.8" stroke-linejoin="round"/>
          <path d="M126,184 C134,169 150,166 168,172 C156,182 138,186 126,184 Z" fill="#ffffff" fill-opacity="0.40"/>
        </g>'''
    elif badge == "search":
        front_emblem_svg = '''
        <g filter="url(#softCast)">
          <line x1="176" y1="168" x2="218" y2="210" stroke="#18385c" stroke-width="18" stroke-linecap="round"/>
          <line x1="176" y1="168" x2="218" y2="210" stroke="#5290ce" stroke-width="10" stroke-linecap="round"/>
          <circle cx="152" cy="144" r="36" fill="url(#lensGlass)" stroke="url(#chromeRim)" stroke-width="8"/>
          <circle cx="152" cy="144" r="40" fill="none" stroke="#2c5888" stroke-width="2.0"/>
          <path d="M128,132 A26,26 0 0,1 168,120" fill="none" stroke="#ffffff" stroke-opacity="0.86" stroke-width="5.5" stroke-linecap="round"/>
        </g>'''

    # Foreshortened open front flap: slightly narrower when rich content peeks out right side
    front_right_x = 124.0 if badge in ("documents", "pictures", "videos", "templates", "music", "download") else (146.0 if open_style else 166.0)
    front_top_y = 56.0 if front_right_x < 138 else 63.0

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">
  <defs>
    <filter id="groundShadow" x="-25%" y="-25%" width="150%" height="150%">
      <feGaussianBlur stdDeviation="6.5"/>
    </filter>
    <filter id="softCast" x="-20%" y="-20%" width="140%" height="140%">
      <feDropShadow dx="-3" dy="4" stdDeviation="4.5" flood-color="#4e2e04" flood-opacity="0.34"/>
    </filter>
    <linearGradient id="backPlate" x1="0" y1="0" x2="0.85" y2="1">
      <stop offset="0%" stop-color="{b0}"/>
      <stop offset="32%" stop-color="{b1}"/>
      <stop offset="76%" stop-color="{b2}"/>
      <stop offset="100%" stop-color="{b3}"/>
    </linearGradient>
    <linearGradient id="frontLeaf" x1="0" y1="0" x2="0.9" y2="1">
      <stop offset="0%" stop-color="{f0}"/>
      <stop offset="22%" stop-color="{f1}"/>
      <stop offset="56%" stop-color="{f2}"/>
      <stop offset="86%" stop-color="{f3}"/>
      <stop offset="100%" stop-color="{f4}"/>
    </linearGradient>
    <linearGradient id="curvedSheen" x1="0" y1="0" x2="0.8" y2="1">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.72"/>
      <stop offset="48%" stop-color="#ffffff" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0.0"/>
    </linearGradient>
    <linearGradient id="paperFront" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#ffffff"/>
      <stop offset="78%" stop-color="#f2f7fc"/>
      <stop offset="100%" stop-color="#d8e5f2"/>
    </linearGradient>
    <linearGradient id="paperBack" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#f4f8fc"/>
      <stop offset="100%" stop-color="#cedce9"/>
    </linearGradient>
    <linearGradient id="dlJewel" x1="0.2" y1="0" x2="0.8" y2="1">
      <stop offset="0%" stop-color="#a2f0ff"/>
      <stop offset="30%" stop-color="#36a6f6"/>
      <stop offset="68%" stop-color="#1164c4"/>
      <stop offset="100%" stop-color="#0b4696"/>
    </linearGradient>
    <linearGradient id="pearlJewel" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#eefaff"/>
      <stop offset="55%" stop-color="#8cd0f8"/>
      <stop offset="100%" stop-color="#3a8ad4"/>
    </linearGradient>
    <linearGradient id="jewelGloss" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.85"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0.0"/>
    </linearGradient>
    <linearGradient id="cyanBounce" x1="0" y1="1" x2="0" y2="0">
      <stop offset="0%" stop-color="#8cf4ff" stop-opacity="0.58"/>
      <stop offset="100%" stop-color="#8cf4ff" stop-opacity="0.0"/>
    </linearGradient>
    <linearGradient id="picSky" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#2c92ea"/>
      <stop offset="52%" stop-color="#7cd4ff"/>
      <stop offset="100%" stop-color="#dff6ff"/>
    </linearGradient>
    <linearGradient id="hillA" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#60c85c"/><stop offset="100%" stop-color="#1e7838"/>
    </linearGradient>
    <linearGradient id="hillB" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#3ca448"/><stop offset="100%" stop-color="#145428"/>
    </linearGradient>
    <linearGradient id="filmBody" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#3a526c"/><stop offset="40%" stop-color="#1c2c40"/><stop offset="100%" stop-color="#0d1826"/>
    </linearGradient>
    <linearGradient id="vidA" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#48b8fc"/><stop offset="100%" stop-color="#1c68bc"/>
    </linearGradient>
    <linearGradient id="vidB" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#ffc45c"/><stop offset="55%" stop-color="#e06e28"/><stop offset="100%" stop-color="#7c2818"/>
    </linearGradient>
    <linearGradient id="bpBlue" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#2888e0"/><stop offset="100%" stop-color="#145096"/>
    </linearGradient>
    <linearGradient id="photoGloss" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.42"/>
      <stop offset="55%" stop-color="#ffffff" stop-opacity="0.10"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0.0"/>
    </linearGradient>
    <radialGradient id="lensGlass" cx="38%" cy="32%" r="68%">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.92"/>
      <stop offset="55%" stop-color="#c2ecff" stop-opacity="0.65"/>
      <stop offset="100%" stop-color="#58b0ea" stop-opacity="0.72"/>
    </radialGradient>
    <linearGradient id="chromeRim" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#ffffff"/><stop offset="50%" stop-color="#8ca4bc"/><stop offset="100%" stop-color="#e8f2fc"/>
    </linearGradient>
  </defs>
  <!-- Realistic soft Gaussian ground shadow -->
  <ellipse cx="126" cy="228" rx="82" ry="12" fill="#08182a" fill-opacity="0.28" filter="url(#groundShadow)"/>
  <!-- 3D Rear Standing Golden Cover (rounded Win7 perspective tab) -->
  <path d="M56,30 C56,26 59,24 63,25 L94,31 C99,32 103,36 107,41 L114,47 L190,61 C195,62 199,66 199,72 L199,212 C199,217 195,220 190,219 L56,194 Z"
        fill="url(#backPlate)" stroke="{edge}" stroke-width="2.6" stroke-linejoin="round"/>
  <path d="M60,29 L93,35 L112,51 L192,65" fill="none" stroke="#ffffff" stroke-opacity="0.78" stroke-width="2.2" stroke-linecap="round"/>
  <!-- Soft interior pocket ambient shadow -->
  <polygon points="58,34 196,64 196,214 58,192" fill="#6b3e04" fill-opacity="0.08"/>
  <!-- Emerging 3D content inside open folder pocket -->
  {content_svg}
  <!-- Spine shadow crease -->
  <polygon points="52,32 63,35 63,198 52,195" fill="{spine}" fill-opacity="0.52"/>
  <!-- 3D Open Front Standing Folder Leaf (silky Aero gold + smooth curved top sheen) -->
  <path d="M52,33 L{front_right_x:.1f},{front_top_y:.1f} C{front_right_x + 5:.1f},{front_top_y + 1.5:.1f} {front_right_x + 8:.1f},{front_top_y + 6:.1f} {front_right_x + 8:.1f},{front_top_y + 12:.1f} L{front_right_x + 8:.1f},220 C{front_right_x + 8:.1f},226 {front_right_x + 3:.1f},229 {front_right_x - 3:.1f},227 L52,197 Z"
        fill="url(#frontLeaf)" stroke="{edge}" stroke-width="2.6" stroke-linejoin="round"/>
  <!-- Curved silky glass specular sheen across front leaf -->
  <path d="M55,37 L{front_right_x + 4:.1f},{front_top_y + 4:.1f} L{front_right_x + 4:.1f},140 C{front_right_x - 24:.1f},128 84,158 55,146 Z"
        fill="url(#curvedSheen)"/>
  <!-- Luminous 1px inner white top & spine glass highlights -->
  <path d="M56,37 L{front_right_x + 1:.1f},{front_top_y + 4:.1f}" stroke="#ffffff" stroke-opacity="0.92" stroke-width="2.6" stroke-linecap="round"/>
  <line x1="56" y1="38" x2="56" y2="194" stroke="#ffffff" stroke-opacity="0.74" stroke-width="2.4" stroke-linecap="round"/>
  <!-- Floating photorealistic 3D emblem -->
  {front_emblem_svg}
</svg>
'''


def make_zip_folder_svg() -> str:
    """1:1 Windows 7 3D standing golden compressed archive folder with brushed-chrome metallic zipper."""
    teeth = []
    for i in range(13):
        y = 70.0 + i * 11.4
        if i % 2 == 0:
            teeth.append(f'<rect x="142.5" y="{y:.1f}" width="11.5" height="6.2" rx="1.4" fill="url(#chrome)" stroke="#4c5d70" stroke-width="1.3"/>')
        else:
            teeth.append(f'<rect x="150.0" y="{y:.1f}" width="11.5" height="6.2" rx="1.4" fill="url(#chrome)" stroke="#4c5d70" stroke-width="1.3"/>')
    teeth_svg = "\n    ".join(teeth)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">
  <defs>
    <filter id="zShadow" x="-25%" y="-25%" width="150%" height="150%">
      <feGaussianBlur stdDeviation="6.5"/>
    </filter>
    <filter id="pullShadow" x="-30%" y="-30%" width="160%" height="160%">
      <feDropShadow dx="-2" dy="4" stdDeviation="3.5" flood-color="#2c1e04" flood-opacity="0.42"/>
    </filter>
    <linearGradient id="zBack" x1="0" y1="0" x2="0.85" y2="1">
      <stop offset="0%" stop-color="#fff7c8"/><stop offset="42%" stop-color="#f7d56a"/><stop offset="100%" stop-color="#b97810"/>
    </linearGradient>
    <linearGradient id="zFront" x1="0" y1="0" x2="0.9" y2="1">
      <stop offset="0%" stop-color="#fffde6"/><stop offset="28%" stop-color="#ffe88e"/><stop offset="62%" stop-color="#f6c23c"/><stop offset="100%" stop-color="#d69016"/>
    </linearGradient>
    <linearGradient id="chrome" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#ffffff"/><stop offset="38%" stop-color="#c6d4e2"/><stop offset="62%" stop-color="#7c90a4"/><stop offset="100%" stop-color="#edf4fc"/>
    </linearGradient>
    <linearGradient id="pullMetal" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#ffffff"/><stop offset="45%" stop-color="#c4d2e0"/><stop offset="78%" stop-color="#7e92a6"/><stop offset="100%" stop-color="#e4eef8"/>
    </linearGradient>
  </defs>
  <ellipse cx="126" cy="228" rx="82" ry="12" fill="#08182a" fill-opacity="0.28" filter="url(#zShadow)"/>
  <!-- Rear 3D standing cover -->
  <path d="M56,30 C56,26 59,24 63,25 L94,31 C99,32 103,36 107,41 L114,47 L190,61 C195,62 199,66 199,72 L199,212 C199,217 195,220 190,219 L56,194 Z"
        fill="url(#zBack)" stroke="#9c630c" stroke-width="2.6" stroke-linejoin="round"/>
  <!-- Front 3D standing cover -->
  <path d="M52,33 L178,61 C184,63 188,68 188,74 L188,220 C188,226 183,229 177,227 L52,197 Z"
        fill="url(#zFront)" stroke="#9c630c" stroke-width="2.6" stroke-linejoin="round"/>
  <path d="M56,37 L184,66 L184,138 C142,126 92,158 56,146 Z" fill="#ffffff" fill-opacity="0.34"/>
  <line x1="56" y1="37" x2="181" y2="66" stroke="#ffffff" stroke-opacity="0.92" stroke-width="2.6" stroke-linecap="round"/>
  <!-- Recessed dark woven zipper tape -->
  <rect x="139" y="56" width="26" height="164" fill="#6b4b12" fill-opacity="0.56"/>
  <line x1="140" y1="57" x2="140" y2="219" stroke="#54380a" stroke-width="1.6"/>
  <line x1="164" y1="57" x2="164" y2="219" stroke="#ffffff" stroke-opacity="0.45" stroke-width="1.4"/>
  <g>
    {teeth_svg}
  </g>
  <!-- 3D Sculpted Brushed-Chrome Zipper Slider & Hollow Teardrop Pull Tab aligned flush with slanted top edge -->
  <g filter="url(#pullShadow)">
    <rect x="135" y="54" width="34" height="32" rx="6" fill="url(#pullMetal)" stroke="#445668" stroke-width="2.4"/>
    <rect x="142" y="60" width="20" height="7" rx="2.5" fill="#ffffff" fill-opacity="0.76"/>
    <path d="M139,83 L165,83 L171,126 C171,132 162,138 152,138 C142,138 133,132 133,126 Z"
          fill="url(#pullMetal)" stroke="#425466" stroke-width="2.4" stroke-linejoin="round"/>
    <rect x="145" y="98" width="14" height="22" rx="4" fill="#46586a" stroke="#ffffff" stroke-opacity="0.45" stroke-width="1.2"/>
  </g>
</svg>
'''


# ---------------------------------------------------------------------------
# 2. PHOTOREALISTIC 256x256 CRYSTAL GLASS AERO RECYCLE BIN (EMPTY & FULL)
# ---------------------------------------------------------------------------

def make_trash_svg(full: bool = False) -> str:
    """
    1:1 Windows 7 Aero fluted transparent crystal glass Recycle Bin:
    - Tapered translucent crystal cylinder with 7 soft vertical glass flutes
    - Double-ring refracting glass mouth rim & thick refracting crystal base
    - Realistically shaded crumpled white/ice paper sheets visible through front crystal when full
    - Subtle etched translucent green-aqua recycle triad watermark on front glass
    """
    papers = '''
    <g filter="url(#paperShadow)">
      <!-- Multi-faceted 3D crumpled paper balls & folded sheets overflowing slightly inside crystal bin -->
      <path d="M68,84 L104,42 L144,60 L158,92 L112,120 L70,104 Z" fill="url(#pLight)" stroke="#7c9cb8" stroke-width="2.0" stroke-linejoin="round"/>
      <polygon points="104,42 144,60 118,88 84,76" fill="#ffffff" fill-opacity="0.96"/>
      <polygon points="118,88 158,92 112,120 84,76" fill="#c6dcf0" fill-opacity="0.88"/>
      <path d="M124,70 L178,40 L198,74 L188,114 L138,120 Z" fill="url(#pMid)" stroke="#7294b4" stroke-width="2.0" stroke-linejoin="round"/>
      <polygon points="178,40 198,74 162,90 140,70" fill="#ffffff" fill-opacity="0.94"/>
      <line x1="146" y1="84" x2="180" y2="75" stroke="#5c8ec4" stroke-width="2.6" stroke-opacity="0.62"/>
      <line x1="148" y1="96" x2="182" y2="87" stroke="#5c8ec4" stroke-width="2.6" stroke-opacity="0.50"/>
      <path d="M74,114 L126,94 L180,112 L184,162 L130,178 L80,158 Z" fill="url(#pLight)" stroke="#7e9ebc" stroke-width="1.8" stroke-linejoin="round"/>
      <polygon points="126,94 180,112 146,146 96,132" fill="#ffffff" fill-opacity="0.92"/>
      <polygon points="96,132 146,146 130,178 80,158" fill="#c8ddf0" fill-opacity="0.82"/>
      <path d="M86,158 L146,148 L178,166 L172,208 L128,218 L88,206 Z" fill="#eaf4fe" fill-opacity="0.95" stroke="#8aa8c4" stroke-width="1.6"/>
    </g>''' if full else ""

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">
  <defs>
    <filter id="binGround" x="-25%" y="-25%" width="150%" height="150%">
      <feGaussianBlur stdDeviation="7"/>
    </filter>
    <filter id="paperShadow" x="-15%" y="-15%" width="130%" height="130%">
      <feDropShadow dx="0" dy="3" stdDeviation="3" flood-color="#1e446c" flood-opacity="0.22"/>
    </filter>
    <linearGradient id="binBack" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#88bde8" stop-opacity="0.72"/>
      <stop offset="30%" stop-color="#e4f4ff" stop-opacity="0.84"/>
      <stop offset="70%" stop-color="#b4dcf8" stop-opacity="0.68"/>
      <stop offset="100%" stop-color="#6ca4d4" stop-opacity="0.78"/>
    </linearGradient>
    <linearGradient id="binFront" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#8ac2ec" stop-opacity="0.76"/>
      <stop offset="13%" stop-color="#ffffff" stop-opacity="0.82"/>
      <stop offset="28%" stop-color="#d2ecfe" stop-opacity="0.34"/>
      <stop offset="52%" stop-color="#eef8ff" stop-opacity="0.24"/>
      <stop offset="76%" stop-color="#8cc4ec" stop-opacity="0.44"/>
      <stop offset="90%" stop-color="#ffffff" stop-opacity="0.78"/>
      <stop offset="100%" stop-color="#5a92c4" stop-opacity="0.82"/>
    </linearGradient>
    <linearGradient id="binBase" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#d2ecfe" stop-opacity="0.78"/>
      <stop offset="100%" stop-color="#76acd8" stop-opacity="0.90"/>
    </linearGradient>
    <linearGradient id="rimGrad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#9cc6e8"/><stop offset="26%" stop-color="#ffffff"/>
      <stop offset="62%" stop-color="#8bb8de"/><stop offset="86%" stop-color="#ffffff"/><stop offset="100%" stop-color="#7caad2"/>
    </linearGradient>
    <linearGradient id="pLight" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#ffffff"/><stop offset="100%" stop-color="#d8e8f6"/>
    </linearGradient>
    <linearGradient id="pMid" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#f8fcff"/><stop offset="100%" stop-color="#c8dcee"/>
    </linearGradient>
  </defs>
  <!-- Ground shadow + delicate glass caustic bounce -->
  <ellipse cx="128" cy="228" rx="68" ry="12" fill="#06182c" fill-opacity="0.30" filter="url(#binGround)"/>
  <ellipse cx="128" cy="224" rx="52" ry="8" fill="#82dcff" fill-opacity="0.26" filter="url(#binGround)"/>
  <!-- Rear translucent crystal interior -->
  <path d="M48,54 L69,214 C71,224 96,230 128,230 C160,230 185,224 187,214 L208,54 Z"
        fill="url(#binBack)" stroke="#5c8ab4" stroke-width="2.0"/>
  <ellipse cx="128" cy="54" rx="80" ry="19" fill="#c8e6fc" fill-opacity="0.78" stroke="#5a88b2" stroke-width="2.2"/>
  <ellipse cx="128" cy="54" rx="73" ry="15" fill="#9bc8ea" fill-opacity="0.42"/>
  {papers}
  <!-- Thick refracting crystal glass base slab -->
  <path d="M68,208 C71,218 96,224 128,224 C160,224 185,218 188,208 L187,216 C185,226 160,232 128,232 C96,232 71,226 69,216 Z"
        fill="url(#binBase)" stroke="#4c7ca8" stroke-width="1.8"/>
  <!-- Front crystal glass cylinder body -->
  <path d="M48,54 L69,214 C71,224 96,230 128,230 C160,230 185,224 187,214 L208,54 C208,65 172,73 128,73 C84,73 48,65 48,54 Z"
        fill="url(#binFront)" stroke="#4676a4" stroke-width="2.4"/>
  <!-- 7 Fluted vertical crystal refraction ribs -->
  <g fill="#ffffff">
    <polygon points="64,68 78,70 90,218 78,216" fill-opacity="0.54"/>
    <polygon points="88,71 96,72 104,221 97,220" fill-opacity="0.28"/>
    <polygon points="114,73 122,73 124,222 117,222" fill-opacity="0.20"/>
    <polygon points="142,73 148,72 145,222 139,222" fill-opacity="0.18"/>
    <polygon points="168,70 180,68 170,217 159,219" fill-opacity="0.46"/>
    <polygon points="186,66 194,64 180,214 174,216" fill-opacity="0.34"/>
  </g>
  <!-- Proper etched translucent Aero 3-arrow chasing recycle triad emblem on front glass -->
  <g transform="translate(128 148) scale(0.95)" opacity="0.48" fill="#18884c">
    <path d="M-16,-14 L-4,-32 L8,-14 L2,-14 L2,-6 L-10,-6 L-10,-14 Z" transform="rotate(30 -4 -18)"/>
    <path d="M-16,-14 L-4,-32 L8,-14 L2,-14 L2,-6 L-10,-6 L-10,-14 Z" transform="rotate(150 6 12)"/>
    <path d="M-16,-14 L-4,-32 L8,-14 L2,-14 L2,-6 L-10,-6 L-10,-14 Z" transform="rotate(270 -6 14)"/>
  </g>
  <!-- Luminous crystal inner base ellipse ring -->
  <ellipse cx="128" cy="214" rx="57" ry="10.5" fill="none" stroke="#ffffff" stroke-opacity="0.72" stroke-width="2.2"/>
  <!-- 3D Beveled double-ring top crystal glass lip -->
  <ellipse cx="128" cy="54" rx="80" ry="19" fill="none" stroke="url(#rimGrad)" stroke-width="5.2"/>
  <ellipse cx="128" cy="54" rx="80" ry="19" fill="none" stroke="#4272a0" stroke-opacity="0.62" stroke-width="1.6"/>
  <ellipse cx="128" cy="54" rx="75" ry="16" fill="none" stroke="#ffffff" stroke-opacity="0.76" stroke-width="1.6"/>
</svg>
'''


# ---------------------------------------------------------------------------
# 3. 1:1 WINDOWS 7 EXPLORER, MONITOR, NOTEPAD, CALCULATOR, CMD, CONTROL PANEL
# ---------------------------------------------------------------------------

def make_explorer_app_svg() -> str:
    """
    1:1 Windows 7 Superbar File Explorer icon:
    Standing golden Win7 folder with layered ivory papers locked inside a 3D beveled
    translucent aqua-sapphire glass U-shaped desktop binder holder!
    """
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">
  <defs>
    <filter id="eGround" x="-25%" y="-25%" width="150%" height="150%">
      <feGaussianBlur stdDeviation="6.5"/>
    </filter>
    <linearGradient id="eBack" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#fff5bc"/><stop offset="48%" stop-color="#f7ca48"/><stop offset="100%" stop-color="#c48212"/>
    </linearGradient>
    <linearGradient id="eFront" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#fffce0"/><stop offset="40%" stop-color="#ffe072"/><stop offset="100%" stop-color="#dc961a"/>
    </linearGradient>
    <linearGradient id="rackGlass" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#e8f8ff" stop-opacity="0.95"/>
      <stop offset="28%" stop-color="#8cd8ff" stop-opacity="0.88"/>
      <stop offset="52%" stop-color="#2e92e8" stop-opacity="0.90"/>
      <stop offset="84%" stop-color="#1462ba" stop-opacity="0.94"/>
      <stop offset="100%" stop-color="#389ef0" stop-opacity="0.98"/>
    </linearGradient>
    <linearGradient id="rackSheen" x1="0" y1="0" x2="0.8" y2="1">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.72"/>
      <stop offset="55%" stop-color="#ffffff" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0.0"/>
    </linearGradient>
  </defs>
  <ellipse cx="128" cy="228" rx="92" ry="12" fill="#06182c" fill-opacity="0.30" filter="url(#eGround)"/>
  <!-- Golden folder sitting inside the crystal glass holder -->
  <path d="M44,44 C44,39 48,36 53,36 L104,36 L120,56 L203,56 C208,56 212,60 212,65 L212,194 L44,194 Z"
        fill="url(#eBack)" stroke="#9e660c" stroke-width="2.6" stroke-linejoin="round"/>
  <rect x="54" y="66" width="148" height="92" rx="3" fill="#ffffff" stroke="#96aec8" stroke-width="2.0"/>
  <rect x="46" y="78" width="164" height="122" rx="5" fill="url(#eFront)" stroke="#9e660c" stroke-width="2.4"/>
  <line x1="50" y1="82" x2="206" y2="82" stroke="#ffffff" stroke-opacity="0.88" stroke-width="2.4"/>
  <!-- 3D Sculpted Translucent Sapphire-Cyan Crystal U-Shaped Binder Rack -->
  <path d="M22,102 C22,97 26,94 31,94 L72,94 C77,94 81,97 84,102 L97,124 C100,129 104,132 110,132 L146,132 C152,132 156,129 159,124 L172,102 C175,97 179,94 184,94 L225,94 C230,94 234,97 234,102 L222,216 C221,223 216,227 209,227 L47,227 C40,227 35,223 34,216 Z"
        fill="url(#rackGlass)" stroke="#0e488a" stroke-width="3.0" stroke-linejoin="round"/>
  <!-- Curved diagonal glass reflection -->
  <path d="M27,99 L73,99 L92,131 C102,137 122,138 148,136 L98,222 L44,222 Z" fill="url(#rackSheen)"/>
  <!-- Razor-sharp inner white glass bevel around the U-notch -->
  <path d="M28,99 L72,99 C76,99 79,101 82,106 L95,127 C99,134 104,137 111,137 L145,137 C152,137 157,134 161,127 L174,106 C177,101 180,99 184,99 L228,99"
        fill="none" stroke="#ffffff" stroke-opacity="0.90" stroke-width="2.8" stroke-linecap="round"/>
  <line x1="46" y1="221" x2="210" y2="221" stroke="#b6ecff" stroke-opacity="0.65" stroke-width="2.4" stroke-linecap="round"/>
</svg>
'''


def make_computer_svg() -> str:
    """1:1 Windows 7 Aero widescreen glossy LCD Monitor with miniature Aurora Harmony wallpaper & chrome stand."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">
  <defs>
    <filter id="mGround" x="-25%" y="-25%" width="150%" height="150%">
      <feGaussianBlur stdDeviation="6.5"/>
    </filter>
    <linearGradient id="mBezel" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#647486"/><stop offset="10%" stop-color="#2c3846"/>
      <stop offset="86%" stop-color="#141c24"/><stop offset="100%" stop-color="#3a4a5a"/>
    </linearGradient>
    <radialGradient id="mLcd" cx="38%" cy="68%" r="76%">
      <stop offset="0%" stop-color="#76f0ff"/><stop offset="32%" stop-color="#1e94ec"/>
      <stop offset="72%" stop-color="#0b54ac"/><stop offset="100%" stop-color="#06285e"/>
    </radialGradient>
    <linearGradient id="mStand" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#9aa8b8"/><stop offset="28%" stop-color="#f6faff"/>
      <stop offset="56%" stop-color="#7e8e9e"/><stop offset="82%" stop-color="#dce6f0"/><stop offset="100%" stop-color="#96a4b4"/>
    </linearGradient>
    <linearGradient id="mGlass" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.40"/>
      <stop offset="58%" stop-color="#ffffff" stop-opacity="0.10"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0.0"/>
    </linearGradient>
  </defs>
  <ellipse cx="128" cy="226" rx="84" ry="12" fill="#041426" fill-opacity="0.30" filter="url(#mGround)"/>
  <!-- Brushed metallic aluminum neck & curved elliptical stand -->
  <path d="M108,176 L148,176 L154,210 L102,210 Z" fill="url(#mStand)" stroke="#4c5c6e" stroke-width="2.2"/>
  <ellipse cx="128" cy="216" rx="68" ry="12" fill="url(#mStand)" stroke="#4a5a6c" stroke-width="2.4"/>
  <ellipse cx="128" cy="214" rx="62" ry="8" fill="none" stroke="#ffffff" stroke-opacity="0.82" stroke-width="2.0"/>
  <!-- Slim glossy piano-black widescreen LCD bezel -->
  <rect x="20" y="34" width="216" height="148" rx="9" fill="url(#mBezel)" stroke="#0e1620" stroke-width="3.0"/>
  <rect x="24" y="38" width="208" height="140" rx="6" fill="none" stroke="#ffffff" stroke-opacity="0.28" stroke-width="2.0"/>
  <!-- Luminous LCD Screen displaying miniature Win7 Aurora Harmony wallpaper -->
  <rect x="33" y="47" width="190" height="120" rx="2.5" fill="url(#mLcd)"/>
  <path d="M33,152 C74,118 134,112 223,78 L223,167 L33,167 Z" fill="#5cf4e8" fill-opacity="0.26"/>
  <path d="M33,146 C82,118 142,116 196,142" fill="none" stroke="#ffffff" stroke-opacity="0.72" stroke-width="2.8"/>
  <path d="M33,132 C84,108 148,90 223,66" fill="none" stroke="#c4f8ff" stroke-opacity="0.44" stroke-width="1.8"/>
  <!-- Miniature glossy Superbar strip at bottom of LCD screen -->
  <rect x="33" y="157" width="190" height="10" fill="#103660" fill-opacity="0.62"/>
  <line x1="33" y1="157" x2="223" y2="157" stroke="#ffffff" stroke-opacity="0.58" stroke-width="1.2"/>
  <circle cx="41" cy="162" r="3.4" fill="#5ce0ff"/>
  <!-- Crisp 45-degree specular glass reflection across screen -->
  <polygon points="33,47 160,47 88,167 33,167" fill="url(#mGlass)"/>
  <!-- Glowing emerald power LED dot -->
  <circle cx="212" cy="174" r="3.2" fill="#4af876"/>
</svg>
'''


def make_notepad_app_svg() -> str:
    """1:1 Windows 7 Aero Notepad: spiral-bound ruled white pad with glossy teal header & metallic pencil."""
    rings = []
    for i in range(7):
        x = 58 + i * 22
        rings.append(
            f'<rect x="{x}" y="20" width="9" height="24" rx="4.5" fill="url(#ringM)" stroke="#4c5d70" stroke-width="1.8"/>'
        )
    rings_svg = "\n  ".join(rings)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">
  <defs>
    <filter id="nShadow" x="-25%" y="-25%" width="150%" height="150%">
      <feGaussianBlur stdDeviation="6"/>
    </filter>
    <filter id="pencilDrop" x="-25%" y="-25%" width="150%" height="150%">
      <feDropShadow dx="-2" dy="4" stdDeviation="3.5" flood-color="#102844" flood-opacity="0.34"/>
    </filter>
    <linearGradient id="nTeal" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#86eaf2"/><stop offset="48%" stop-color="#229cb0"/><stop offset="100%" stop-color="#12687c"/>
    </linearGradient>
    <linearGradient id="nPaper" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#ffffff"/><stop offset="85%" stop-color="#f2f7fc"/><stop offset="100%" stop-color="#dce8f4"/>
    </linearGradient>
    <linearGradient id="ringM" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#96a8ba"/><stop offset="48%" stop-color="#ffffff"/><stop offset="100%" stop-color="#6e8092"/>
    </linearGradient>
  </defs>
  <ellipse cx="128" cy="230" rx="82" ry="11" fill="#06182c" fill-opacity="0.28" filter="url(#nShadow)"/>
  <!-- Stacked white notebook pages -->
  <rect x="46" y="38" width="164" height="190" rx="6" fill="#d8e4f0" stroke="#6c86a0" stroke-width="2.4"/>
  <rect x="42" y="32" width="164" height="190" rx="6" fill="url(#nPaper)" stroke="#627e9c" stroke-width="2.4"/>
  <!-- Glossy teal leather top binding header -->
  <path d="M42,38 C42,34 45,32 49,32 L199,32 C203,32 206,34 206,38 L206,68 L42,68 Z"
        fill="url(#nTeal)" stroke="#105264" stroke-width="2.2"/>
  <line x1="46" y1="36" x2="202" y2="36" stroke="#ffffff" stroke-opacity="0.72" stroke-width="2.0"/>
  <!-- Pink vertical margin + crisp blue horizontal ruled lines -->
  <line x1="74" y1="70" x2="74" y2="218" stroke="#f098a8" stroke-width="2.0"/>
  <g stroke="#9ac0e4" stroke-width="2.0">
    <line x1="50" y1="92" x2="198" y2="92"/>
    <line x1="50" y1="116" x2="198" y2="116"/>
    <line x1="50" y1="140" x2="198" y2="140"/>
    <line x1="50" y1="164" x2="198" y2="164"/>
    <line x1="50" y1="188" x2="198" y2="188"/>
    <line x1="50" y1="210" x2="198" y2="210"/>
  </g>
  <!-- Crisp handwritten/typed strokes -->
  <g stroke="#345a82" stroke-width="3.6" stroke-linecap="round">
    <line x1="84" y1="86" x2="178" y2="86"/>
    <line x1="84" y1="110" x2="164" y2="110"/>
    <line x1="84" y1="134" x2="182" y2="134"/>
    <line x1="84" y1="158" x2="144" y2="158"/>
  </g>
  <!-- Metallic silver spiral binding rings -->
  {rings_svg}
  <!-- Classic angled golden wooden pencil with silver ferrule & pink eraser -->
  <g transform="translate(178 164) rotate(-38)" filter="url(#pencilDrop)">
    <rect x="-10" y="-58" width="20" height="84" rx="2" fill="#f7c438" stroke="#96620c" stroke-width="2.2"/>
    <rect x="-4" y="-58" width="7" height="84" fill="#ffe682"/>
    <rect x="-10" y="-72" width="20" height="15" rx="2" fill="url(#ringM)" stroke="#4c5d70" stroke-width="2.0"/>
    <rect x="-10" y="-86" width="20" height="15" rx="4" fill="#f08c9c" stroke="#9c4454" stroke-width="2.0"/>
    <polygon points="-10,26 10,26 0,50" fill="#f4d8b4" stroke="#8a6234" stroke-width="2.0" stroke-linejoin="round"/>
    <polygon points="-3.5,41 3.5,41 0,50" fill="#26323e"/>
  </g>
</svg>
'''


def make_calculator_app_svg() -> str:
    """1:1 Windows 7 Aero Calculator: brushed metallic silver chassis, aqua glass LCD, 3D Aero keys with labels."""
    keys = []
    specs = [
        ("7", "#ffffff", "#dce6f2", "#1e344c"), ("8", "#ffffff", "#dce6f2", "#1e344c"),
        ("9", "#ffffff", "#dce6f2", "#1e344c"), ("÷", "#d6eafc", "#9ec4ec", "#144880"),
        ("4", "#ffffff", "#dce6f2", "#1e344c"), ("5", "#ffffff", "#dce6f2", "#1e344c"),
        ("6", "#ffffff", "#dce6f2", "#1e344c"), ("×", "#d6eafc", "#9ec4ec", "#144880"),
        ("1", "#ffffff", "#dce6f2", "#1e344c"), ("2", "#ffffff", "#dce6f2", "#1e344c"),
        ("3", "#ffffff", "#dce6f2", "#1e344c"), ("=", "#ffbe78", "#ec7c24", "#ffffff"),
    ]
    for r in range(3):
        for c in range(4):
            x = 58 + c * 36
            y = 122 + r * 32
            ch, c0, c1, tc = specs[r * 4 + c]
            keys.append(
                f'<rect x="{x}" y="{y}" width="30" height="26" rx="4" fill="{c0}" stroke="#6c849e" stroke-width="1.8"/>'
                f'<rect x="{x+2}" y="{y+13}" width="26" height="11" rx="2" fill="{c1}" fill-opacity="0.76"/>'
                f'<text x="{x+15}" y="{y+19}" text-anchor="middle" fill="{tc}" font-family="sans-serif" font-size="16" font-weight="600">{ch}</text>'
            )
    keys_svg = "\n  ".join(keys)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">
  <defs>
    <filter id="cShadow" x="-25%" y="-25%" width="150%" height="150%">
      <feGaussianBlur stdDeviation="6.5"/>
    </filter>
    <linearGradient id="cBody" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#f2f6fb"/><stop offset="48%" stop-color="#d4e0ec"/><stop offset="100%" stop-color="#9cb0c4"/>
    </linearGradient>
    <linearGradient id="cLcd" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#d8f2ff"/><stop offset="50%" stop-color="#eef9ff"/><stop offset="100%" stop-color="#c6e4f8"/>
    </linearGradient>
  </defs>
  <ellipse cx="128" cy="230" rx="76" ry="11" fill="#06182c" fill-opacity="0.28" filter="url(#cShadow)"/>
  <rect x="42" y="24" width="172" height="206" rx="12" fill="url(#cBody)" stroke="#4c647c" stroke-width="2.8"/>
  <rect x="46" y="28" width="164" height="198" rx="9" fill="none" stroke="#ffffff" stroke-opacity="0.88" stroke-width="2.2"/>
  <!-- Luminous pale-aqua glass LCD readout -->
  <rect x="58" y="46" width="140" height="58" rx="6" fill="url(#cLcd)" stroke="#5c7e9e" stroke-width="2.4"/>
  <rect x="60" y="48" width="136" height="24" rx="4" fill="#ffffff" fill-opacity="0.54"/>
  <text x="184" y="88" text-anchor="end" fill="#143252" font-family="sans-serif" font-size="38" font-weight="600">0</text>
  <!-- Precision 4x3 3D beveled button grid -->
  {keys_svg}
  <!-- Soft diagonal glossy glass reflection -->
  <polygon points="46,28 164,28 84,224 46,224" fill="#ffffff" fill-opacity="0.14"/>
</svg>
'''


def make_terminal_app_svg() -> str:
    """1:1 Windows 7 Command Prompt: glossy Aero Glass blue window frame + obsidian console with C:\\_ prompt."""
    return r'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">
  <defs>
    <filter id="tShadow" x="-25%" y="-25%" width="150%" height="150%">
      <feGaussianBlur stdDeviation="6.5"/>
    </filter>
    <linearGradient id="tGlass" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#e8f6ff"/><stop offset="22%" stop-color="#88c4f4"/>
      <stop offset="48%" stop-color="#4e98dc"/><stop offset="100%" stop-color="#82bcf0"/>
    </linearGradient>
    <linearGradient id="tScreen" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#1c242e"/><stop offset="100%" stop-color="#080c12"/>
    </linearGradient>
  </defs>
  <ellipse cx="128" cy="224" rx="98" ry="12" fill="#041426" fill-opacity="0.30" filter="url(#tShadow)"/>
  <rect x="22" y="38" width="212" height="178" rx="10" fill="url(#tGlass)" stroke="#1a4878" stroke-width="3.0"/>
  <rect x="26" y="42" width="204" height="170" rx="7" fill="none" stroke="#ffffff" stroke-opacity="0.82" stroke-width="2.2"/>
  <!-- Authentic fused Win7 caption capsule (Min / Max / ruby Close) -->
  <rect x="132" y="40" width="25" height="26" fill="#b4d8f6" fill-opacity="0.54" stroke="#2c5e90" stroke-width="1.6"/>
  <line x1="139" y1="57" x2="150" y2="57" stroke="#ffffff" stroke-width="2.4"/>
  <rect x="157" y="40" width="25" height="26" fill="#b4d8f6" fill-opacity="0.54" stroke="#2c5e90" stroke-width="1.6"/>
  <rect x="164" y="48" width="11" height="10" fill="none" stroke="#ffffff" stroke-width="2.2"/>
  <path d="M182,40 L220,40 C223,40 225,42 225,45 L225,63 C225,65 223,66 220,66 L182,66 Z"
        fill="#dc3a2e" stroke="#8a1a12" stroke-width="1.8"/>
  <path d="M198,48 L210,59 M210,48 L198,59" stroke="#ffffff" stroke-width="2.6" stroke-linecap="round"/>
  <!-- Recessed dark obsidian console viewport -->
  <rect x="36" y="78" width="184" height="124" rx="3" fill="url(#tScreen)" stroke="#1c3e62" stroke-width="2.4"/>
  <polygon points="36,78 144,78 86,202 36,202" fill="#ffffff" fill-opacity="0.09"/>
  <text x="52" y="144" fill="#d8ecff" font-family="monospace" font-size="48" font-weight="bold">C:\_</text>
</svg>
'''


def make_settings_app_svg() -> str:
    """1:1 Windows 7 Control Panel: glossy Aero Glass window + category icons & 3D brushed-silver gear."""
    gear_pts = []
    cx, cy = 176.0, 166.0
    for i in range(16):
        ang = i * math.pi / 8.0
        r = 46.0 if (i % 2 == 0) else 35.0
        gear_pts.append(f"{cx + math.cos(ang)*r:.1f},{cy + math.sin(ang)*r:.1f}")
    gear_poly = " ".join(gear_pts)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">
  <defs>
    <filter id="sShadow" x="-25%" y="-25%" width="150%" height="150%">
      <feGaussianBlur stdDeviation="6.5"/>
    </filter>
    <filter id="gearDrop" x="-25%" y="-25%" width="150%" height="150%">
      <feDropShadow dx="-2" dy="4" stdDeviation="4" flood-color="#102844" flood-opacity="0.34"/>
    </filter>
    <linearGradient id="sGlass" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#e8f6ff"/><stop offset="46%" stop-color="#76bcf2"/><stop offset="100%" stop-color="#3c84cc"/>
    </linearGradient>
    <linearGradient id="sGear" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#ffffff"/><stop offset="42%" stop-color="#c4d4e2"/><stop offset="100%" stop-color="#687e94"/>
    </linearGradient>
  </defs>
  <ellipse cx="128" cy="224" rx="98" ry="12" fill="#041426" fill-opacity="0.30" filter="url(#sShadow)"/>
  <rect x="22" y="38" width="212" height="176" rx="10" fill="url(#sGlass)" stroke="#184a7c" stroke-width="3.0"/>
  <rect x="26" y="42" width="204" height="168" rx="7" fill="none" stroke="#ffffff" stroke-opacity="0.82" stroke-width="2.2"/>
  <rect x="36" y="76" width="184" height="124" rx="4" fill="#ffffff" stroke="#5c88b4" stroke-width="2.0"/>
  <!-- Left Win7 Control Panel classic category tiles (Shield, Globe, Appearance) -->
  <path d="M52,92 L66,87 L80,92 L80,104 C80,111 73,116 66,119 C59,116 52,111 52,104 Z" fill="#28b848" stroke="#18782e" stroke-width="1.8"/>
  <line x1="90" y1="98" x2="148" y2="98" stroke="#2c7cd2" stroke-width="5.5" stroke-linecap="round"/>
  <line x1="90" y1="110" x2="132" y2="110" stroke="#a6c2de" stroke-width="4.0" stroke-linecap="round"/>
  <circle cx="66" cy="144" r="14" fill="#2894ec" stroke="#145aa4" stroke-width="1.8"/>
  <line x1="90" y1="138" x2="138" y2="138" stroke="#2c7cd2" stroke-width="5.5" stroke-linecap="round"/>
  <line x1="90" y1="150" x2="124" y2="150" stroke="#a6c2de" stroke-width="4.0" stroke-linecap="round"/>
  <rect x="52" y="168" width="28" height="20" rx="4" fill="#f4b830" stroke="#a67214" stroke-width="1.8"/>
  <line x1="90" y1="176" x2="132" y2="176" stroke="#2c7cd2" stroke-width="5.5" stroke-linecap="round"/>
  <!-- 3D Brushed-Silver Mechanical Gear overlapping bottom-right -->
  <g filter="url(#gearDrop)">
    <polygon points="{gear_poly}" fill="url(#sGear)" stroke="#44586c" stroke-width="3.0" stroke-linejoin="round"/>
    <circle cx="176" cy="166" r="24" fill="none" stroke="#ffffff" stroke-opacity="0.72" stroke-width="2.2"/>
    <circle cx="176" cy="166" r="17" fill="#2484dc" stroke="#ffffff" stroke-width="4.0"/>
    <circle cx="176" cy="166" r="7.5" fill="#ffffff"/>
  </g>
</svg>
'''


def make_monitor_app_svg() -> str:
    """1:1 Windows 7 Task Manager / Resource Monitor: Aero frame + glowing green CRT grid & dual waveform."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">
  <defs>
    <filter id="tmShadow" x="-25%" y="-25%" width="150%" height="150%">
      <feGaussianBlur stdDeviation="6.5"/>
    </filter>
    <linearGradient id="tmGlass" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#e4f4ff"/><stop offset="48%" stop-color="#76bcf2"/><stop offset="100%" stop-color="#3c84cc"/>
    </linearGradient>
  </defs>
  <ellipse cx="128" cy="224" rx="98" ry="12" fill="#041426" fill-opacity="0.30" filter="url(#tmShadow)"/>
  <rect x="22" y="38" width="212" height="176" rx="10" fill="url(#tmGlass)" stroke="#184a7c" stroke-width="3.0"/>
  <rect x="26" y="42" width="204" height="168" rx="7" fill="none" stroke="#ffffff" stroke-opacity="0.82" stroke-width="2.2"/>
  <rect x="36" y="78" width="184" height="122" rx="3" fill="#071a12" stroke="#184632" stroke-width="2.4"/>
  <!-- Subtle emerald oscilloscope grid -->
  <g stroke="#145836" stroke-width="1.4">
    <line x1="36" y1="108" x2="220" y2="108"/><line x1="36" y1="138" x2="220" y2="138"/><line x1="36" y1="168" x2="220" y2="168"/>
    <line x1="72" y1="78" x2="72" y2="200"/><line x1="112" y1="78" x2="112" y2="200"/><line x1="152" y1="78" x2="152" y2="200"/><line x1="192" y1="78" x2="192" y2="200"/>
  </g>
  <polyline points="42,168 70,162 96,112 122,174 150,98 178,150 212,124"
            fill="none" stroke="#48ff78" stroke-width="6.0" stroke-linecap="round" stroke-linejoin="round"/>
  <polyline points="42,180 76,174 106,154 136,166 168,140 212,154"
            fill="none" stroke="#48dcff" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round" stroke-opacity="0.82"/>
</svg>
'''


def make_software_app_svg() -> str:
    """1:1 Windows 7 Programs & Features / Software Installer: glossy 3D crystal box + holographic disc."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">
  <defs>
    <filter id="swShadow" x="-25%" y="-25%" width="150%" height="150%">
      <feGaussianBlur stdDeviation="6.5"/>
    </filter>
    <linearGradient id="boxLeft" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#a8e4ff"/><stop offset="100%" stop-color="#2c84d8"/>
    </linearGradient>
    <linearGradient id="boxRight" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#60b8f8"/><stop offset="100%" stop-color="#1458a8"/>
    </linearGradient>
    <linearGradient id="swDisc" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#ffffff"/><stop offset="35%" stop-color="#b4e2ff"/>
      <stop offset="65%" stop-color="#f2d4ff"/><stop offset="100%" stop-color="#b8f4de"/>
    </linearGradient>
  </defs>
  <ellipse cx="128" cy="226" rx="84" ry="12" fill="#041426" fill-opacity="0.28" filter="url(#swShadow)"/>
  <!-- Gleaming holographic optical disc rising behind box -->
  <circle cx="152" cy="96" r="56" fill="url(#swDisc)" stroke="#6284a6" stroke-width="2.6"/>
  <circle cx="152" cy="96" r="17" fill="#ffffff" stroke="#6c8ca8" stroke-width="2.4"/>
  <!-- 3D Isometric Translucent Sapphire Software Box -->
  <polygon points="34,104 128,74 214,106 122,140" fill="#dcf4ff" stroke="#185494" stroke-width="2.6" stroke-linejoin="round"/>
  <polygon points="34,104 122,140 122,222 34,186" fill="url(#boxLeft)" stroke="#185494" stroke-width="2.6" stroke-linejoin="round"/>
  <polygon points="122,140 214,106 214,188 122,222" fill="url(#boxRight)" stroke="#12447c" stroke-width="2.6" stroke-linejoin="round"/>
  <polygon points="38,108 118,142 118,176 38,142" fill="#ffffff" fill-opacity="0.34"/>
</svg>
'''


def make_globe_svg(accent: str = "#1686e4") -> str:
    """1:1 Windows 7 Aero Crystal Ocean Earth Globe with specular glass dome & luminous orbit ring."""
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">
  <defs>
    <filter id="gGround" x="-25%" y="-25%" width="150%" height="150%">
      <feGaussianBlur stdDeviation="6.5"/>
    </filter>
    <radialGradient id="gSphere" cx="38%" cy="30%" r="64%">
      <stop offset="0%" stop-color="#c6f8ff"/>
      <stop offset="36%" stop-color="{accent}"/>
      <stop offset="82%" stop-color="#0a4086"/>
      <stop offset="100%" stop-color="#041c44"/>
    </radialGradient>
    <linearGradient id="gGloss" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.92"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0.0"/>
    </linearGradient>
    <linearGradient id="orbitGold" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#fff4a8"/><stop offset="50%" stop-color="#60e2ff"/><stop offset="100%" stop-color="#ffffff"/>
    </linearGradient>
  </defs>
  <ellipse cx="128" cy="228" rx="76" ry="11" fill="#041426" fill-opacity="0.28" filter="url(#gGround)"/>
  <circle cx="128" cy="124" r="96" fill="url(#gSphere)" stroke="#124a8a" stroke-width="3.0"/>
  <!-- Sculpted translucent emerald continents -->
  <path d="M58,92 C82,58 118,64 124,96 C116,118 90,126 68,112 Z" fill="#6af09c" fill-opacity="0.62"/>
  <path d="M138,104 C166,86 198,106 188,148 C172,176 142,172 134,136 Z" fill="#6af09c" fill-opacity="0.62"/>
  <path d="M90,152 C108,144 126,158 122,184 C106,196 86,184 86,166 Z" fill="#5ce48e" fill-opacity="0.54"/>
  <!-- Delicate meridian & latitude glass arcs -->
  <ellipse cx="128" cy="124" rx="46" ry="96" fill="none" stroke="#ffffff" stroke-opacity="0.32" stroke-width="2.4"/>
  <ellipse cx="128" cy="124" rx="96" ry="34" fill="none" stroke="#ffffff" stroke-opacity="0.32" stroke-width="2.4"/>
  <!-- Specular glass dome -->
  <ellipse cx="128" cy="72" rx="68" ry="38" fill="url(#gGloss)"/>
  <!-- Dynamic translucent orbital ring -->
  <ellipse cx="128" cy="126" rx="112" ry="32" transform="rotate(-24 128 126)" fill="none" stroke="url(#orbitGold)" stroke-width="7.5" stroke-opacity="0.88"/>
  <circle cx="128" cy="124" r="93" fill="none" stroke="#ffffff" stroke-opacity="0.36" stroke-width="2.0"/>
</svg>
'''


def make_hdd_svg() -> str:
    """1:1 Windows 7 3D angled brushed-aluminum Hard Disk Drive with glowing capacity LED."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">
  <defs>
    <filter id="hGround" x="-25%" y="-25%" width="150%" height="150%">
      <feGaussianBlur stdDeviation="6.5"/>
    </filter>
    <linearGradient id="hddTop" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#ffffff"/><stop offset="48%" stop-color="#d2dce6"/><stop offset="100%" stop-color="#92a2b4"/>
    </linearGradient>
    <linearGradient id="hddFront" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#98a8b8"/><stop offset="48%" stop-color="#607080"/><stop offset="100%" stop-color="#3c4856"/>
    </linearGradient>
  </defs>
  <ellipse cx="128" cy="216" rx="98" ry="14" fill="#041426" fill-opacity="0.28" filter="url(#hGround)"/>
  <path d="M52,74 L204,74 L234,152 L22,152 Z" fill="url(#hddTop)" stroke="#5c6c7e" stroke-width="2.8" stroke-linejoin="round"/>
  <line x1="56" y1="78" x2="200" y2="78" stroke="#ffffff" stroke-opacity="0.92" stroke-width="2.8"/>
  <rect x="22" y="152" width="212" height="48" rx="6" fill="url(#hddFront)" stroke="#34404e" stroke-width="2.8"/>
  <rect x="40" y="168" width="122" height="16" rx="3" fill="#16202a" stroke="#2c3a48" stroke-width="1.6"/>
  <rect x="43" y="171" width="78" height="10" rx="2" fill="#22a8fa"/>
  <circle cx="206" cy="176" r="8" fill="#46f86c" stroke="#ffffff" stroke-width="2.0"/>
</svg>
'''


def make_doc_svg(accent: str, label: str) -> str:
    """1:1 Windows 7 porcelain Aero document page (256x256) with curled dog-ear fold, soft shadow & 3D ribbon tag."""
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">
  <defs>
    <filter id="dShadow" x="-25%" y="-25%" width="150%" height="150%">
      <feGaussianBlur stdDeviation="6"/>
    </filter>
    <linearGradient id="sheet" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#ffffff"/><stop offset="80%" stop-color="#f2f7fc"/><stop offset="100%" stop-color="#dae6f2"/>
    </linearGradient>
    <linearGradient id="fold" x1="0" y1="1" x2="1" y2="0">
      <stop offset="0%" stop-color="#ffffff"/><stop offset="100%" stop-color="#bdd2e8"/>
    </linearGradient>
  </defs>
  <ellipse cx="128" cy="232" rx="76" ry="10" fill="#041426" fill-opacity="0.26" filter="url(#dShadow)"/>
  <path d="M44,24 L158,24 L212,78 L212,228 C212,232 209,235 205,235 L51,235 C47,235 44,232 44,228 Z"
        fill="url(#sheet)" stroke="#7490ac" stroke-width="2.6" stroke-linejoin="round"/>
  <polygon points="158,24 158,78 212,78" fill="url(#fold)" stroke="#7490ac" stroke-width="2.2" stroke-linejoin="round"/>
  <line x1="66" y1="74" x2="142" y2="74" stroke="#8cb0d4" stroke-width="5.5" stroke-linecap="round"/>
  <line x1="66" y1="100" x2="190" y2="100" stroke="#aac4de" stroke-width="5.0" stroke-linecap="round"/>
  <line x1="66" y1="124" x2="178" y2="124" stroke="#aac4de" stroke-width="5.0" stroke-linecap="round"/>
  <!-- Glossy beveled color badge ribbon -->
  <rect x="64" y="156" width="128" height="46" rx="7" fill="{accent}" stroke="#0a2442" stroke-opacity="0.32" stroke-width="2.0"/>
  <rect x="66" y="158" width="124" height="20" rx="5" fill="#ffffff" fill-opacity="0.30"/>
  <text x="128" y="191" text-anchor="middle" fill="#ffffff" font-family="sans-serif" font-size="30" font-weight="bold">{label}</text>
</svg>
'''
