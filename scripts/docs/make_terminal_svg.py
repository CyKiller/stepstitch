"""Write docs/images/demo-terminal.svg from scripts/docs/demo-terminal.txt.

The text file is a real capture of the guided demo (secrets and local paths cut out).
Lines appear one after another through CSS keyframes and the last frame holds; with
prefers-reduced-motion every line is shown at once. No fonts or scripts are loaded, so it
renders the same through GitHub's <img> sandbox.

    python scripts/docs/make_terminal_svg.py
"""
from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
SRC = HERE / "demo-terminal.txt"
OUT = HERE.parents[1] / "docs" / "images" / "demo-terminal.svg"

C = dict(ground="#09090b", surface="#101013", line="#27272a", text="#fafafa",
         muted="#a1a1aa", red="#f87171", green="#34d399")
MONO = "'Geist Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"
SANS = "Geist, system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif"

W = 960
PAD_X = 28
TOP = 44            # below the title bar
LINE_H = 21
FONT = 13.5
STEP = 0.11         # seconds between output lines
PAUSE = 0.9         # extra pause before each new command


def spans(line: str) -> str:
    """One line, coloured by what it is: a command, a comment, a check, a verdict."""
    if line.startswith("$ "):
        return (f'<tspan fill="{C["muted"]}">$ </tspan>'
                f'<tspan fill="{C["text"]}">{escape(line[2:])}</tspan>')
    if line.startswith("#"):
        # The guide's own words, quoted: a red result in red, a green one in green.
        body = line.lstrip("# ")
        tone = (C["red"] if body.startswith("Failed") else
                C["green"] if body.startswith("Passed") else None)
        if tone and body != line:
            head = line[: len(line) - len(body)]
            return (f'<tspan fill="{C["muted"]}">{escape(head)}</tspan>'
                    f'<tspan fill="{tone}">{escape(body)}</tspan>')
        return f'<tspan fill="{C["muted"]}">{escape(line)}</tspan>'
    stripped = line.lstrip()
    lead = line[: len(line) - len(stripped)]
    for mark, colour in (("PASS", C["green"]), ("FAIL", C["red"])):
        if stripped.startswith(mark):
            return (f'{escape(lead)}<tspan fill="{colour}">{mark}</tspan>'
                    f'<tspan fill="{C["text"]}">{escape(stripped[len(mark):])}</tspan>')
    if stripped.startswith("proof verified"):
        return f'<tspan fill="{C["green"]}">{escape(line)}</tspan>'
    if "REJECTED" in stripped:
        return f'<tspan fill="{C["red"]}">{escape(line)}</tspan>'
    return f'<tspan fill="{C["text"]}">{escape(line)}</tspan>'


def build(lines: list[str]) -> str:
    height = TOP + 18 + LINE_H * (len(lines) - 1) + 26
    out: list[str] = []
    a = out.append
    a(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" width="{W}" '
      f'height="{height}" role="img" aria-labelledby="t d">')
    a('<title id="t">The StepStitch guided demo in a terminal</title>')
    a('<desc id="d">' + escape(" ".join(l for l in lines if l.strip())) + "</desc>")
    a("<style>"
      ".l{opacity:0;animation:in .28s cubic-bezier(.2,.7,.2,1) forwards}"
      "@keyframes in{from{opacity:0;transform:translateY(3px)}to{opacity:1;transform:none}}"
      "@media (prefers-reduced-motion:reduce){.l{opacity:1;animation:none}}"
      "</style>")
    a(f'<rect x=".5" y=".5" width="{W - 1}" height="{height - 1}" rx="12" '
      f'fill="{C["surface"]}" stroke="{C["line"]}"/>')
    a(f'<path d="M.5 {TOP - 12}H{W - .5}" stroke="{C["line"]}"/>')
    a(f'<text x="{PAD_X}" y="21" font-family="{SANS}" font-size="12.5" '
      f'fill="{C["muted"]}">Terminal</text>')

    t = 0.4
    y = TOP + 18
    for i, line in enumerate(lines):
        if line.startswith("$ ") and i > 0:
            t += PAUSE
        if line.strip():
            a(f'<text class="l" style="animation-delay:{t:.2f}s" x="{PAD_X}" y="{y}" '
              f'font-family="{MONO}" font-size="{FONT}" xml:space="preserve">{spans(line)}</text>')
        t += STEP if not line.startswith("$ ") else 0.5
        y += LINE_H
    a("</svg>")
    return "\n".join(out) + "\n"


def main() -> None:
    lines = SRC.read_text(encoding="utf-8").rstrip("\n").split("\n")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(build(lines), encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(HERE.parents[1]).as_posix()} ({len(lines)} lines)")


if __name__ == "__main__":
    main()
