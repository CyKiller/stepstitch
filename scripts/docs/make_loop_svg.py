"""Write docs/images/red-to-green-{dark,light}.svg: the loop, left to right.

Hand-written SVG, no external fonts or scripts, so it renders the same through
GitHub's <img> sandbox. The one motion: the run marks fill in sequence once
(red, then green); prefers-reduced-motion shows the final state straight away.

    python scripts/docs/make_loop_svg.py
"""
from __future__ import annotations

from pathlib import Path

OUT = Path(__file__).resolve().parents[2] / "docs" / "images"

THEMES = {
    "dark": dict(ground="#09090b", line="#27272a", text="#fafafa", muted="#a1a1aa",
                 red="#f87171", green="#34d399"),
    "light": dict(ground="#fafafa", line="#e4e4e7", text="#18181b", muted="#52525b",
                  red="#b91c1c", green="#047857"),
}

W, H = 960, 300
PAD = 40
# Column widths follow the labels: step 5 carries the longest line.
WIDTHS = [138, 148, 140, 150, 180]
TRACK_Y = 134
BAR_W, BAR_H, BAR_GAP = 12, 44, 7
SANS = "Geist, system-ui, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
MONO = "'Geist Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"

# (first line, second line); a second line in a tuple is (text, is_mono)
STEPS = [
    ("A user reports", ("a bug", False)),
    ("StepStitch writes", ("a test", False)),
    ("It fails 5 of 5", None),
    ("Your fix lands", ("commit 9d6d584", True)),
    ("It passes 5 of 5,", ("plus a hidden check", False)),
    ("Signed proof,", ("checked offline", False)),
]


def col_x(i: int) -> float:
    return PAD + sum(WIDTHS[:i])


def bars(x0: float, cls: str, start: float) -> tuple[list[str], float]:
    out = []
    for k in range(5):
        x = x0 + k * (BAR_W + BAR_GAP)
        out.append(
            f'<rect class="mark {cls}" style="animation-delay:{start + k * 0.16:.2f}s" '
            f'x="{x:.1f}" y="{TRACK_Y - BAR_H / 2:.1f}" width="{BAR_W}" height="{BAR_H}" rx="2.5"/>'
        )
    return out, x0 + 5 * BAR_W + 4 * BAR_GAP


def svg(theme: str) -> str:
    c = THEMES[theme]
    parts: list[str] = []
    a = parts.append

    a(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
      f'role="img" aria-labelledby="t d">')
    a('<title id="t">The StepStitch loop, from a bug report to a signed proof</title>')
    a('<desc id="d">Six steps, left to right. A user reports a bug. StepStitch writes a test. '
      'It fails 5 of 5 runs. Your fix lands as commit 9d6d584. It passes 5 of 5 runs, plus a '
      'hidden check. A signed proof is checked offline.</desc>')
    a("<style>"
      f".mark{{stroke-width:1.5;animation:fill .42s cubic-bezier(.2,.7,.2,1) both}}"
      f".r{{fill:{c['red']};stroke:{c['red']}}}"
      f".g{{fill:{c['green']};stroke:{c['green']}}}"
      "@keyframes fill{from{fill-opacity:0}to{fill-opacity:1}}"
      "@media (prefers-reduced-motion:reduce){.mark{animation:none}}"
      "</style>")
    a(f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="12" fill="{c["ground"]}" '
      f'stroke="{c["line"]}"/>')
    a(f'<text x="{PAD}" y="60" font-family="{SANS}" font-size="19" font-weight="600" '
      f'letter-spacing="-0.2" fill="{c["text"]}">From a bug report to a signed proof</text>')

    # Marks: red at step 3, green (plus the hidden check) at step 5.
    red, red_end = bars(col_x(2), "r", 0.5)
    green, green_end = bars(col_x(4), "g", 1.9)
    hidden_cx = green_end + 14 + 5
    green.append(
        f'<circle class="mark g" style="animation-delay:2.80s" cx="{hidden_cx:.1f}" '
        f'cy="{TRACK_Y}" r="5.5"/>'
    )

    # The track, broken where the mark clusters sit so nothing crosses an unfilled mark.
    seal_x = col_x(5) + 8
    segments = [
        (col_x(0), col_x(2) - 12),
        (red_end + 12, col_x(4) - 12),
        (hidden_cx + 5.5 + 12, seal_x - 8 - 6),
    ]
    for x1, x2 in segments:
        a(f'<line x1="{x1:.1f}" y1="{TRACK_Y}" x2="{x2:.1f}" y2="{TRACK_Y}" '
          f'stroke="{c["line"]}" stroke-width="1.5"/>')

    # Quiet nodes on the track: the report, the written test, the commit, the proof.
    a(f'<circle cx="{col_x(0) + 4:.1f}" cy="{TRACK_Y}" r="4" fill="{c["muted"]}"/>')
    a(f'<circle cx="{col_x(1) + 4:.1f}" cy="{TRACK_Y}" r="4" fill="{c["muted"]}"/>')
    a(f'<circle cx="{col_x(3) + 7:.1f}" cy="{TRACK_Y}" r="6" fill="{c["ground"]}" '
      f'stroke="{c["text"]}" stroke-width="1.75"/>')
    a(f'<circle cx="{seal_x:.1f}" cy="{TRACK_Y}" r="8" fill="none" stroke="{c["green"]}" '
      f'stroke-width="1.75"/>')
    a(f'<path d="M{seal_x - 3.6:.1f} {TRACK_Y + 0.2} l2.5 2.5 l4.8 -5" fill="none" '
      f'stroke="{c["green"]}" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>')

    parts.extend(red)
    parts.extend(green)

    # Step numbers and labels, left-aligned under each column.
    for i, (first, second) in enumerate(STEPS):
        x = col_x(i)
        a(f'<text x="{x:.1f}" y="202" font-family="{SANS}" font-size="12.5" '
          f'font-variant-numeric="tabular-nums" fill="{c["muted"]}">{i + 1}</text>')
        a(f'<text x="{x:.1f}" y="228" font-family="{SANS}" font-size="15" '
          f'fill="{c["text"]}">{first}</text>')
        if second:
            text, mono = second
            if mono:
                word, ref = text.split(" ", 1)
                a(f'<text x="{x:.1f}" y="249" font-family="{SANS}" font-size="15" '
                  f'fill="{c["text"]}">{word} <tspan font-family="{MONO}" font-size="14" '
                  f'fill="{c["muted"]}">{ref}</tspan></text>')
            else:
                a(f'<text x="{x:.1f}" y="249" font-family="{SANS}" font-size="15" '
                  f'fill="{c["text"]}">{text}</text>')

    a("</svg>")
    return "\n".join(parts) + "\n"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for theme in THEMES:
        (OUT / f"red-to-green-{theme}.svg").write_text(svg(theme), encoding="utf-8", newline="\n")
        print(f"wrote docs/images/red-to-green-{theme}.svg")


if __name__ == "__main__":
    main()
