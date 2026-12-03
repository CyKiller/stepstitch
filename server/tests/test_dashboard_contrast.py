"""The console reads in both themes: every text colour on every background meets 4.5:1.

The console follows the system theme (``prefers-color-scheme``). Its dark tokens come first in
``:root``; the light theme overrides them inside ``@media (prefers-color-scheme: light)``,
using the same values as ``web/`` (zinc neutrals, ``--accent`` #047857). These tests parse the
tokens out of the page the host serves, so a colour edit that breaks contrast fails here
rather than in front of someone squinting at it.
"""
from __future__ import annotations

import re

from stepstitch_service.host.dashboard import DASHBOARD_HTML

LIGHT_MEDIA = "@media (prefers-color-scheme: light)"
TEXT = ("fg", "muted", "faint", "accent", "ok", "bad", "warn", "info")
BACKGROUNDS = ("bg", "panel", "surface", "raised")


def _style() -> str:
    return DASHBOARD_HTML[DASHBOARD_HTML.index("<style>"):DASHBOARD_HTML.index("</style>")]


def _vars(block: str) -> dict[str, str]:
    return dict(re.findall(r"--([\w-]+)\s*:\s*([^;}]+?)\s*[;}]", block))


def _light_block(css: str) -> str:
    """The body of the light-theme media block (balanced braces)."""
    start = css.index(LIGHT_MEDIA)
    i = css.index("{", start) + 1
    depth = 1
    while depth:
        depth += {"{": 1, "}": -1}.get(css[i], 0)
        i += 1
    return css[css.index("{", start) + 1:i - 1]


def _themes() -> tuple[dict[str, str], dict[str, str]]:
    css = _style()
    light_body = _light_block(css)
    outside = css.replace(light_body, "")
    dark: dict[str, str] = {}
    for block in re.findall(r"(?<![\w-]):root\s*\{([^}]*)\}", outside):
        dark.update(_vars(block))
    light = dict(dark)
    for block in re.findall(r":root\s*\{([^}]*)\}", light_body):
        light.update(_vars(block))
    return dark, light


def _luminance(hex_colour: str) -> float:
    h = hex_colour.lstrip("#")
    assert len(h) == 6, f"text and background tokens must be opaque #rrggbb, got {hex_colour}"
    channels = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _ratio(a: str, b: str) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_light_and_dark_tokens_meet_contrast():
    dark, light = _themes()
    for name, theme in (("dark", dark), ("light", light)):
        for fg in TEXT:
            for bg in BACKGROUNDS:
                ratio = _ratio(theme[fg], theme[bg])
                assert ratio >= 4.5, (
                    f"{name}: --{fg} {theme[fg]} on --{bg} {theme[bg]} is {ratio:.2f}:1")
        # The primary button's label on its fill.
        ratio = _ratio(theme["accent-fg"], theme["accent-solid"])
        assert ratio >= 4.5, f"{name}: primary button text is {ratio:.2f}:1"


def _rgba(value: str) -> tuple[str, float]:
    """``rgba(r,g,b,a)`` -> (#rrggbb, a); a hex value is opaque."""
    m = re.fullmatch(r"rgba\((\d+),\s*(\d+),\s*(\d+),\s*([\d.]+)\)", value.replace(" ", ""))
    if not m:
        return value, 1.0
    r, g, b, a = m.groups()
    return "#%02x%02x%02x" % (int(r), int(g), int(b)), float(a)


def _over(colour: str, alpha: float, backdrop: str) -> str:
    """``colour`` at ``alpha`` composited over an opaque ``backdrop``."""
    fg = [int(colour.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    bg = [int(backdrop.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    return "#%02x%02x%02x" % tuple(round(f * alpha + b * (1 - alpha)) for f, b in zip(fg, bg))


# Status text on its own wash: the pills (.pill.ok/.bad/.warn/.acc), the diff lines and the
# accent notes. (text token, wash token, wash alpha; None = the token's own alpha)
TINTED = (("ok", "accent", 0.08), ("bad", "bad", 0.08), ("warn", "warn", 0.08),
          ("accent", "accent-dim", None), ("ok", "accent-dim", None),
          ("accent", "accent", 0.06), ("fg", "accent-dim", None))


def test_status_text_on_its_own_tint_meets_contrast():
    # A pill's text sits on an 8% wash of its colour over the page: the composite, not the
    # solid token, is what the reader sees.
    dark, light = _themes()
    for name, theme in (("dark", dark), ("light", light)):
        for fg, wash, alpha in TINTED:
            colour, own = _rgba(theme[wash])
            for bg in BACKGROUNDS:
                shown = _over(colour, alpha if alpha is not None else own, theme[bg])
                ratio = _ratio(theme[fg], shown)
                assert ratio >= 4.5, (f"{name}: --{fg} on {wash} wash over --{bg} is "
                                      f"{ratio:.2f}:1")


def test_light_theme_follows_the_system_and_matches_web():
    css = _style()
    assert LIGHT_MEDIA in css, "the console has no light theme"
    dark, light = _themes()
    # The same tokens as web/: emerald-700 accent and zinc neutrals on light.
    assert light["accent"].lower() == "#047857"
    assert light["fg"].lower() == "#18181b" and light["muted"].lower() == "#52525b"
    assert dark["bg"] != light["bg"] and dark["fg"] != light["fg"]
    # Native controls and scrollbars follow the theme too.
    assert "color-scheme:" in css


def test_no_dark_only_colours_outside_the_tokens():
    # White-alpha hovers and hard-coded hex colours vanish (or glare) on the other theme.
    # Every colour lives in the theme tokens, so the page itself never names one.
    css = _style()
    light_body = _light_block(css)
    outside_tokens = re.sub(r"(?<![\w-]):root\s*\{[^}]*\}", "", css.replace(light_body, ""))
    script = DASHBOARD_HTML[DASHBOARD_HTML.index("<script"):]
    raw_hex = re.compile(r"#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?(?:[0-9a-fA-F]{2})?(?![\w-])")
    for src, where in ((outside_tokens, "CSS"), (script, "script")):
        flat = src.replace(" ", "")
        assert "rgba(255,255,255" not in flat, f"white alpha hard-coded in the {where}"
        assert "rgb(255,255,255" not in flat, f"white hard-coded in the {where}"
    hexes = raw_hex.findall(outside_tokens)
    assert not hexes, f"raw hex colours outside the theme tokens: {hexes}"
    # In the script, a colour can only be a quoted literal ("#34d399"), never an id selector.
    quoted = re.findall(r"[\"'](#[0-9a-fA-F]{3,8})[\"']", script)
    assert not quoted, f"raw hex colours in the script: {quoted}"
