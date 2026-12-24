"""Tray icon, in one of three styles.

"taskbar" and "fluent" use Windows 11's own battery glyphs, from the font its
taskbar draws the laptop battery with and from Segoe Fluent Icons. The glyphs
are read from the fonts installed on the PC, never shipped (Microsoft's license
doesn't allow it); without them the icon falls back to "drawn".

"drawn" is design variant A ("level bar"): a battery outline with a fill bar,
a bolt while charging, a check when full, dimmed when the pad is off. It sits on
a 16-unit grid so it lands on whole pixels at 16 px (100 % scaling) and 32 px
(200 %), supersampled for anti-aliased edges at other sizes.
"""
import os
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SUPERSAMPLE = 8
CLEAR = (0, 0, 0, 0)

DARK = {"fg": "#FFFFFF", "dim": "#9E9E9E", "ghost": "#6E6E6E", "accent": "#4CC2FF", "low": "#FFB454"}
LIGHT = {"fg": "#1A1A1A", "dim": "#6B6B6B", "ghost": "#9A9A9A", "accent": "#005FB8", "low": "#B35900"}

# Geometry in 16 units, boxes as [x0, y0, x1, y1) like pixels
BODY, BODY_R = (1, 4, 14, 12), 2
NUB = (14, 6, 15, 10)
FILL = (3, 6, 12, 10)
BOLT = [(8.4, 1.8), (4.6, 8.6), (7.3, 8.6), (6.4, 14.2), (10.4, 7.2), (7.6, 7.2)]
CHECK = [(5.2, 8.0), (6.9, 9.6), (10.0, 6.4)]
DASH_X = (4, 7, 10)

NORMAL, LOW, CHARGING, FULL, DOCK, OFF = "normal", "low", "charging", "full", "dock", "off"

TASKBAR, FLUENT, DRAWN = STYLES = "taskbar", "fluent", "drawn"

WINDOWS = Path(os.environ.get("WINDIR") or r"C:\Windows")
FONTS = {
    TASKBAR: WINDOWS / "SystemApps/MicrosoftWindows.Client.Core_cw5n1h2txyewy/SystemTray/Assets/Sysbatt.ttf",
    FLUENT: WINDOWS / "Fonts/SegoeIcons.ttf",
}
NATIVE_DARK = {"fg": "#FFFFFF", "dim": "#8A8A8A", "charge": "#6CCB5F", "low": "#FF6B6B"}
NATIVE_LIGHT = {"fg": "#1A1A1A", "dim": "#8A8A8A", "charge": "#0F7B0F", "low": "#C42B1C"}


def kind_of(st, low_threshold):
    if not st.connected:
        return DOCK if st.docked else OFF
    if st.charged:
        return FULL
    if st.charging:
        return CHARGING
    if 0 <= st.battery_pct <= low_threshold:
        return LOW
    return NORMAL


def glyphs(style, kind, pct):
    """(outline, fill) code points of a state in a native font; fill None for no level."""
    tenths = min(10, max(1, round(pct / 10)))
    if kind == OFF:
        return (0xE317 if style == TASKBAR else 0xEC02), None
    if style == TASKBAR:                # outlines, and fills of 10 to 100 %
        outline = {CHARGING: 0xF8DB, DOCK: 0xF8DB, FULL: 0xF8E4}.get(kind, 0xF8D0)
        fill = 0xF8D0 + tenths
        if tenths >= 3 and kind in (CHARGING, FULL):    # notched around the bolt or the plug
            fill = (0xF8DC if kind == CHARGING else 0xF8E5) + tenths - 3
    else:                               # whole batteries, 0 to 100 %: the empty one is the outline
        outline = 0xEBAB if kind in (CHARGING, DOCK, FULL) else 0xEBA0
        fill = outline + tenths
    return outline, None if kind == DOCK or pct < 0 else fill


@lru_cache
def _native_font(style, size):
    """The style's font, or None where Windows lacks it or its battery glyphs."""
    try:
        font = ImageFont.truetype(FONTS[style], size)
    except OSError:
        return None
    missing = bytes(font.getmask("\uffff"))
    needed = {g for kind in (NORMAL, CHARGING, FULL, OFF) for pct in range(10, 101, 10)
              for g in glyphs(style, kind, pct) if g}
    return None if any(bytes(font.getmask(chr(g))) == missing for g in needed) else font


def available():
    """The styles this PC can draw."""
    return [s for s in STYLES if s == DRAWN or _native_font(s, 16)]


def _ink(font, glyph, size):
    """A glyph's drawn box; font.getbbox() reaches below what these fonts draw."""
    mask = Image.new("L", (size * 2, size * 2))
    ImageDraw.Draw(mask).text((0, 0), chr(glyph), font=font, fill=255)
    return mask.getbbox()


def _render_native(style, kind, pct, light, size):
    big = size * SUPERSAMPLE
    # The taskbar's battery is 1.25 em wide, Fluent's fills the em
    font = _native_font(style, int(big / 1.25) if style == TASKBAR else big)
    if font is None:
        return None
    pal = NATIVE_LIGHT if light else NATIVE_DARK
    outline, fill = glyphs(style, kind, pct)
    fg = pal["dim"] if kind in (DOCK, OFF) else pal["fg"]
    level = {LOW: pal["low"], CHARGING: pal["charge"], FULL: pal["charge"]}.get(kind, fg)

    # Every state is placed like the empty battery: centred, its top edge on a whole pixel
    x0, y0, x1, y1 = _ink(font, glyphs(style, NORMAL, 0)[0], big)
    top = (size - round((y1 - y0) / SUPERSAMPLE)) // 2 * SUPERSAMPLE
    at = (big - (x1 - x0)) // 2 - x0, top - y0
    img = Image.new("RGBA", (big, big), CLEAR)
    for glyph, colour in ((fill, level), (outline, fg)):
        if glyph:
            mask = Image.new("L", img.size)
            ImageDraw.Draw(mask).text(at, chr(glyph), font=font, fill=255)
            layer = Image.new("RGBA", img.size, colour)
            layer.putalpha(mask)
            img.alpha_composite(layer)
    return img.resize((size, size), Image.BOX)


def render(kind, pct, light, size, style=DRAWN):
    native = _render_native(style, kind, pct, light, size) if style in FONTS else None
    return native or _render_drawn(kind, pct, light, size)


def _render_drawn(kind, pct, light, size):
    pal = LIGHT if light else DARK
    big = size * SUPERSAMPLE
    k = big / 16
    img = Image.new("RGBA", (big, big), CLEAR)
    d = ImageDraw.Draw(img)

    def box(b):
        return [b[0] * k, b[1] * k, b[2] * k - 1, b[3] * k - 1]

    def pts(ps):
        return [(x * k, y * k) for x, y in ps]

    fg, fill, bolt = pal["fg"], pal["fg"], pal["accent"]
    if kind == LOW:
        fill = pal["low"]
    elif kind in (CHARGING, FULL):
        fill = pal["accent"]
    elif kind == DOCK:
        fg, bolt = pal["dim"], pal["low"]
    elif kind == OFF:
        fg, fill = pal["dim"], pal["ghost"]

    d.rounded_rectangle(box(BODY), radius=BODY_R * k, outline=fg, width=round(k))
    d.rectangle(box(NUB), fill=fg)
    if kind == OFF:                     # dashed outline
        for x in DASH_X:
            d.rectangle(box((x, BODY[1], x + 1, BODY[1] + 1)), fill=CLEAR)
            d.rectangle(box((x, BODY[3] - 1, x + 1, BODY[3])), fill=CLEAR)

    if kind != DOCK and pct >= 0:
        w = max(1, (FILL[2] - FILL[0]) * min(pct, 100) / 100)
        d.rounded_rectangle(box((FILL[0], FILL[1], FILL[0] + w, FILL[3])), radius=0.6 * k, fill=fill)

    if kind in (CHARGING, DOCK):        # bolt, cut out of what lies beneath
        outline = pts(BOLT)
        d.line(outline + outline[:1], fill=CLEAR, width=round(1.2 * k), joint="curve")
        d.polygon(outline, fill=bolt)
    elif kind == FULL:
        d.line(pts(CHECK), fill=CLEAR, width=round(1.3 * k), joint="curve")

    return img.resize((size, size), Image.BOX)
