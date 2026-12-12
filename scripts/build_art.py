"""Build the static README panels: header, career, how-I-work loop, footer.

    python scripts/build_art.py

The live ops board is drawn by ops_board.py with the same theme. Edit the
words here, rerun, and commit the SVGs in assets/.
"""
import math
import random
from pathlib import Path

from dive_theme import (ABYSS, AMBER, DEEP, FOAM, GLOW, INK, MIDNIGHT, MIST, SHALLOW, SILT, SURFACE_SKY,
                        TWILIGHT, W, font_css, gauge, svg, t, water)

ASSETS = Path(__file__).resolve().parent.parent / "assets"


def wave_path(y, amp, length, top):
    """A closed shape: a sine wave at height y, filled up to `top` (0 = sky, H = water)."""
    pts = []
    for x in range(-2 * length, W + 2 * length + 1, 10):
        pts.append(f"{x},{y + amp * math.sin(2 * math.pi * x / length):.1f}")
    return f"M{-2 * length},{top} L" + " L".join(pts) + f" L{W + 2 * length},{top} Z"


def header():
    H, sea = 300, 150
    defs = (water("sky", "#F3FBF8", SURFACE_SKY)
            + '<linearGradient id="sea" x1="0" y1="0" x2="0" y2="1">'
              f'<stop offset="0" stop-color="#5CC2C2"/><stop offset="0.33" stop-color="{SHALLOW}"/>'
              f'<stop offset="1" stop-color="{TWILIGHT}"/></linearGradient>'
            + f'<path id="seaShape" class="drift" d="{wave_path(sea, 5, 220, H + 20)}"/>'
            + f'<path id="skyShape" class="drift" d="{wave_path(sea, 5, 220, -20)}"/>'
            + '<clipPath id="below"><use href="#seaShape"/></clipPath>'
            + '<clipPath id="above"><use href="#skyShape"/></clipPath>'
            + f'<clipPath id="frame"><rect width="{W}" height="{H}"/></clipPath>')
    css = font_css("display", "text", "strong", "mono-medium") + (
        "\n.drift{animation:drift 7s linear infinite;}"
        "\n@keyframes drift{to{transform:translateX(-220px);}}"
        "\n@media (prefers-reduced-motion: reduce){.drift{animation:none;}}")
    name = "Michael Dallman"
    caustics = "\n".join(
        f'<path d="M{x},{y} q30,-6 60,0 t60,0" fill="none" stroke="#BFF3EC" stroke-opacity="{o}" stroke-width="1.2"/>'
        for x, y, o in [(120, 196, .18), (380, 178, .14), (610, 205, .12), (820, 186, .16), (250, 222, .08)])
    body = f"""<g clip-path="url(#frame)">
<rect width="{W}" height="{H}" fill="url(#sky)"/>
{t(58, 66, "computedocean", "strong", 20, TWILIGHT)}
<g clip-path="url(#above)">{t(52, 186, name, "display", 134, INK, extra='letter-spacing="-1"')}</g>
<use href="#seaShape" fill="url(#sea)"/>
<g clip-path="url(#below)" opacity="0.9">{t(55, 190, name, "display", 134, "#C9F3EC", extra='letter-spacing="-1" transform="skewX(-3) translate(9 0)"')}</g>
{caustics}
{t(58, 246, "Cloud and systems engineer in San Antonio, Texas.", "strong", 21, FOAM)}
{t(58, 274, "28 years in IT. Now building AI agents that inspect, act and verify their own work.", "text", 17, "#B9D8D8")}
{gauge(H, "0 m", "surface", top=sea - 10)}
</g>"""
    return svg(H, "Michael Dallman, computedocean. Cloud and systems engineer in San Antonio, Texas. "
                  "28 years in IT, now building AI agents.", css, body, defs)


def career():
    H = 250
    x0, x1, y0, y1 = 58, 880, 2007, 2027

    def x(year):
        return round(x0 + (year - y0) * (x1 - x0) / (y1 - y0), 1)

    defs = water("bg", "#0A2A40", MIDNIGHT) + (
        f'<linearGradient id="rack" x1="0" x2="1"><stop offset="0" stop-color="{SHALLOW}"/>'
        f'<stop offset="1" stop-color="#3FB5BE"/></linearGradient>')
    css = font_css("text", "strong", "mono")
    ticks = "\n".join(
        f'<line x1="{x(yr)}" y1="168" x2="{x(yr)}" y2="{176 if yr in (2007, 2012, 2017, 2023, 2026) else 172}" stroke="{SILT}"/>'
        for yr in range(y0, y1 + 1))
    years = "\n".join(t(x(yr), 194, str(yr), "mono", 12, MIST, "middle") for yr in (2007, 2012, 2017, 2023, 2026))
    body = f"""<rect width="{W}" height="{H}" fill="url(#bg)"/>
{t(x0, 62, "Rackspace", "strong", 19, FOAM)}
{t(x0, 86, "16+ years. Windows infrastructure, up to Windows Admin IV.", "text", 15, MIST)}
<rect x="{x(2007)}" y="112" width="{x(2023) - x(2007)}" height="16" rx="3" fill="url(#rack)"/>
{t(x0, 152, "Active Directory, identity, networking, migrations. Once: 5 firewalls in 1 weekend.", "text", 13, "#7FA6AE")}
{t(x(2026), 62, "Cavender Auto Group", "strong", 19, FOAM, "end")}
{t(x(2026), 86, "2024 to 2026. Ran the whole stack, solo.", "text", 15, MIST, "end")}
<rect x="{x(2024)}" y="112" width="{x(2026) - x(2024)}" height="16" rx="3" fill="#7FD8D2"/>
<line x1="{x0}" y1="168" x2="{x1}" y2="168" stroke="{SILT}"/>
{ticks}
{years}
<circle cx="{x(2026.6)}" cy="120" r="9" fill="{GLOW}" opacity="0.18"/>
<circle cx="{x(2026.6)}" cy="120" r="4" fill="{GLOW}"/>
{t(x1, 226, "Now: cloud automation and AI agents.", "strong", 15, GLOW, "end")}
{gauge(H, "1,000 m", "midnight zone")}"""
    return svg(H, "Career: Rackspace 2007 to 2023, 16+ years, Windows Admin IV. Cavender Auto Group 2024 to 2026, "
                  "ran the stack solo. Now cloud automation and AI agents.", css, body, defs)


def loop():
    H = 360
    cx, cy, r = 700, 182, 118
    steps = ["Inspect", "Plan", "Implement", "Verify", "Review", "Iterate"]
    defs = water("bg", MIDNIGHT, DEEP) + (
        f'<radialGradient id="ping"><stop offset="0" stop-color="{GLOW}" stop-opacity="0.22"/>'
        f'<stop offset="1" stop-color="{GLOW}" stop-opacity="0"/></radialGradient>')
    css = font_css("text", "strong", "mono")
    rings = "\n".join(f'<circle cx="{cx}" cy="{cy}" r="{rr}" fill="none" stroke="#1B4560" stroke-opacity="{o}"/>'
                      for rr, o in [(40, .9), (80, .7), (160, .35)])
    parts = [rings, f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#2A6A86" stroke-width="1.5"/>',
             f'<circle cx="{cx}" cy="{cy}" r="70" fill="url(#ping)"/>',
             f'<circle cx="{cx}" cy="{cy}" r="3.5" fill="{GLOW}"/>']
    for i, step in enumerate(steps):
        a = math.radians(-90 + 60 * i)
        px, py = cx + r * math.cos(a), cy + r * math.sin(a)
        lx, ly = cx + (r + 22) * math.cos(a), cy + (r + 22) * math.sin(a)
        anchor = "middle" if abs(math.cos(a)) < 0.2 else ("start" if math.cos(a) > 0 else "end")
        dy = -6 if math.sin(a) < -0.9 else (16 if math.sin(a) > 0.9 else 5)
        parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="6" fill="{DEEP}" stroke="{AMBER}" stroke-width="2"/>')
        parts.append(t(round(lx, 1), round(ly + dy, 1), step, "strong", 16, FOAM, anchor))
        parts.append(t(round(lx, 1), round(ly + dy + (-17 if dy < 0 else 15), 1), str(i + 1), "mono", 11, SILT, anchor))
        # direction chevron halfway to the next step
        m = math.radians(-60 + 60 * i)
        mx, my = cx + r * math.cos(m), cy + r * math.sin(m)
        rot = math.degrees(m) + 90
        parts.append(f'<path d="M-4,-4 L1,0 L-4,4" fill="none" stroke="#5BA3BC" stroke-width="1.6" '
                     f'transform="translate({mx:.1f} {my:.1f}) rotate({rot:.1f})"/>')
    lines = [("I don't believe in one-shot fixes.", FOAM, "strong", 19),
             ("Every change goes round the same loop,", MIST, "text", 16),
             ("the way I ran production for 28 years.", MIST, "text", 16),
             ("Done means verified,", FOAM, "text", 16),
             ("not just deployed.", FOAM, "text", 16)]
    ys = [116, 156, 180, 222, 246]
    text = "\n".join(t(58, y, s, role, size, c) for (s, c, role, size), y in zip(lines, ys))
    body = f"""<rect width="{W}" height="{H}" fill="url(#bg)"/>
{text}
{chr(10).join(parts)}
{gauge(H, "4,000 m", "abyssal zone")}"""
    return svg(H, "How I work: inspect, plan, implement, verify, review, iterate, then round again. "
                  "Done means verified, not just deployed.", css, body, defs)


def footer():
    H = 240
    rnd = random.Random(7)
    defs = water("bg", DEEP, ABYSS)
    css = font_css("display", "text", "strong")
    specks = "\n".join(
        f'<circle cx="{rnd.uniform(470, 920):.0f}" cy="{rnd.uniform(30, 190):.0f}" r="{rnd.choice([1, 1, 1.5, 2])}" '
        f'fill="{GLOW}" opacity="{rnd.uniform(.15, .6):.2f}"/>' for _ in range(26))
    pts = [(0, 212)]
    xx = 0
    while xx < W:
        xx += rnd.randint(40, 90)
        pts.append((xx, rnd.randint(196, 222)))
    seabed = "M0,240 L" + " L".join(f"{a},{b}" for a, b in pts) + f" L{W},240 Z"
    body = f"""<rect width="{W}" height="{H}" fill="url(#bg)"/>
{specks}
<path d="{seabed}" fill="#0A1A2C"/>
{t(56, 88, "Infrastructure roots.", "display", 50, FOAM)}
{t(56, 140, "AI-agent future.", "display", 50, FOAM)}
{t(58, 178, "Hiring for infrastructure, cloud or systems work? Let's talk on LinkedIn.", "text", 16, MIST)}
{gauge(H, "6,000 m", "hadal zone")}"""
    return svg(H, "Infrastructure roots. AI-agent future. Hiring for infrastructure, cloud or systems work? "
                  "Let's talk on LinkedIn.", css, body, defs)


def main():
    for name, build in [("header", header), ("career", career), ("build-loop", loop), ("footer", footer)]:
        (ASSETS / f"{name}.svg").write_text(build(), encoding="utf-8", newline="\n")
        print("wrote", name)


if __name__ == "__main__":
    main()
