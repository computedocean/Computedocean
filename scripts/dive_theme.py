"""Shared look for every README panel: "the dive".

The README reads as one descent through the water column. Each panel is a
deeper band of the same ocean, and a depth gauge on its right edge says how
far down it sits. This module holds the palette, the embedded fonts and the
gauge so build_art.py and ops_board.py always draw in the same style.

Fonts are OFL-licensed subsets in assets/fonts (licenses alongside). SVGs
shown as <img> on GitHub cannot load outside files, so the fonts are inlined
as base64 data URIs.
"""
import base64
from pathlib import Path
from xml.sax.saxutils import escape

FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
W = 1000  # every panel shares one width so the column reads as one dive

# Water, from the surface down. Each panel's top colour matches the previous
# panel's bottom colour, so stacked panels read as one continuous gradient.
SURFACE_SKY = "#D8F1EC"
SURFACE = "#7FD8D2"
SHALLOW = "#1F7A8C"
TWILIGHT = "#0E3B53"
MIDNIGHT = "#08192B"
DEEP = "#06111F"
ABYSS = "#030914"

FOAM = "#E6F2EF"       # primary text in the water
MIST = "#8FB3B8"       # secondary text
SILT = "#4C6B76"       # tertiary text, ticks, rules
INK = "#04202E"        # text above the waterline
AMBER = "#FFB547"      # instrument readouts: depths, numbers, live data
ALARM = "#FF6B5B"      # a failed check
GLOW = "#6FE3FF"       # bioluminescence, used sparingly

FONTS = {
    "display": ("DiveDisplay", "dive-display.woff2"),
    "text": ("DiveText", "dive-text.woff2"),
    "strong": ("DiveStrong", "dive-strong.woff2"),
    "mono": ("DiveMono", "dive-mono-400.woff2"),
    "mono-medium": ("DiveMonoMedium", "dive-mono-500.woff2"),
}
FALLBACK = {
    "display": "'Arial Narrow','Roboto Condensed',sans-serif",
    "text": "'Segoe UI',Roboto,Helvetica,Arial,sans-serif",
    "strong": "'Segoe UI',Roboto,Helvetica,Arial,sans-serif",
    "mono": "Consolas,'SFMono-Regular',Menlo,monospace",
    "mono-medium": "Consolas,'SFMono-Regular',Menlo,monospace",
}


def font_css(*roles):
    """@font-face rules plus one class per role (.display, .text, ...)."""
    out = []
    for role in roles:
        family, file = FONTS[role]
        data = base64.b64encode((FONT_DIR / file).read_bytes()).decode()
        out.append(f"@font-face{{font-family:'{family}';src:url(data:font/woff2;base64,{data}) format('woff2');}}")
        out.append(f".{role}{{font-family:'{family}',{FALLBACK[role]};}}")
    out.append(".num{font-variant-numeric:tabular-nums lining-nums;}")
    return "\n".join(out)


def t(x, y, text, role="text", size=16, fill=FOAM, anchor="start", extra=""):
    """One line of text."""
    cls = f"{role} num" if role.startswith("mono") or "num" in extra else role
    return (f'<text x="{x}" y="{y}" class="{cls}" font-size="{size}" fill="{fill}" '
            f'text-anchor="{anchor}" {extra}>{escape(text)}</text>')


def gauge(h, depth, zone, top=0, light=False):
    """Depth gauge down the right edge: a ruler, the depth, and the zone name."""
    x = W - 44
    tick = SILT if not light else "#5E9AA3"
    out = [f'<line x1="{x}" y1="{top + 18}" x2="{x}" y2="{h - 18}" stroke="{tick}" stroke-width="1"/>']
    for i, y in enumerate(range(top + 24, h - 18, 12)):
        long = i % 5 == 0
        out.append(f'<line x1="{x - (10 if long else 5)}" y1="{y}" x2="{x}" y2="{y}" stroke="{tick}" stroke-width="1"/>')
    out.append(t(x - 18, top + 40, depth, "mono-medium", 13, AMBER, "end"))
    out.append(t(x - 18, top + 58, zone, "text", 12, MIST if not light else "#2C6470", "end"))
    return "\n".join(out)


def svg(h, label, css, body, defs=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" viewBox="0 0 {W} {h}" '
            f'role="img" aria-label="{escape(label)}">\n<title>{escape(label)}</title>\n'
            f'<defs>{defs}</defs>\n<style>\n{css}\n</style>\n{body}\n</svg>\n')


def water(id_, top, bottom):
    """A vertical gradient between two water colours."""
    return (f'<linearGradient id="{id_}" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0" stop-color="{top}"/><stop offset="1" stop-color="{bottom}"/></linearGradient>')
