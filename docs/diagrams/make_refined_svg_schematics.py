from __future__ import annotations

import hashlib
import html
import re
import textwrap
import xml.etree.ElementTree as ET
from pathlib import Path

import fitz


ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "refined_svg"

COLORS = {
    "paper": "#F7F8FA",
    "surface": "#FFFFFF",
    "ink": "#102033",
    "muted": "#475569",
    "line": "#94A3B8",
    "border": "#D9E0E8",
    "blue": "#2563EB",
    "blue_soft": "#EAF1FF",
    "teal": "#0D8A82",
    "teal_soft": "#E5F5F3",
    "green": "#095C56",
    "green_soft": "#D8ECEA",
    "amber": "#C27803",
    "amber_soft": "#FDF5E6",
    "slate_soft": "#EEF2F6",
}

FONT = "Inter, Segoe UI, Arial, sans-serif"


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def wrap(value: str, width: float, size: float) -> list[str]:
    chars = max(7, int(width / (size * 0.54)))
    return textwrap.wrap(value, width=chars, break_long_words=False) or [""]


class SVG:
    def __init__(self, width: int, height: int, title: str, description: str):
        self.width = width
        self.height = height
        self.parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">',
            f'<title id="title">{esc(title)}</title>',
            f'<desc id="desc">{esc(description)}</desc>',
            "<defs>",
            '<filter id="shadow" x="-15%" y="-20%" width="140%" height="155%">'
            '<feDropShadow dx="0" dy="5" stdDeviation="6" flood-color="#102033" flood-opacity="0.08"/>'
            "</filter>",
            "</defs>",
            f'<rect width="{width}" height="{height}" fill="{COLORS["paper"]}"/>',
        ]

    def raw(self, value: str) -> None:
        self.parts.append(value)

    def rect(self, x: float, y: float, w: float, h: float, *, fill: str = COLORS["surface"],
             stroke: str = COLORS["border"], sw: float = 1.5, rx: float = 14,
             shadow: bool = False, dashed: bool = False) -> None:
        attrs = []
        if shadow:
            attrs.append('filter="url(#shadow)"')
        if dashed:
            attrs.append('stroke-dasharray="7 7"')
        self.raw(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" '
                 f'stroke="{stroke}" stroke-width="{sw}" {" ".join(attrs)}/>' )

    def circle(self, x: float, y: float, r: float, *, fill: str, stroke: str = "none", sw: float = 1.5) -> None:
        self.raw(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')

    def text(self, x: float, y: float, value: str, *, size: float = 16, weight: int = 400,
             fill: str = COLORS["ink"], anchor: str = "start", max_width: float | None = None,
             line_height: float = 1.2) -> int:
        lines = wrap(value, max_width, size) if max_width else value.split("\n")
        self.raw(f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" font-weight="{weight}" '
                 f'fill="{fill}" text-anchor="{anchor}">')
        for i, line in enumerate(lines):
            dy = 0 if i == 0 else size * line_height
            self.raw(f'<tspan x="{x}" dy="{dy}">{esc(line)}</tspan>')
        self.raw("</text>")
        return len(lines)

    def line(self, x1: float, y1: float, x2: float, y2: float, *, color: str = COLORS["line"],
             sw: float = 2.5, arrow: bool = False, dashed: bool = False) -> None:
        dash = 'stroke-dasharray="7 7"' if dashed else ""
        end_x, end_y = x2, y2
        if arrow:
            dx, dy = x2 - x1, y2 - y1
            length = max((dx * dx + dy * dy) ** 0.5, 1)
            end_x, end_y = x2 - dx / length * 12, y2 - dy / length * 12
        self.raw(f'<line x1="{x1}" y1="{y1}" x2="{end_x}" y2="{end_y}" stroke="{color}" '
                 f'stroke-width="{sw}" stroke-linecap="round" {dash}/>' )
        if arrow:
            self.arrow(x2, y2, x1, y1, color)

    def path(self, d: str, *, color: str = COLORS["line"], sw: float = 2.5,
             dashed: bool = False) -> None:
        dash = 'stroke-dasharray="7 7"' if dashed else ""
        self.raw(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}" '
                 f'stroke-linecap="round" stroke-linejoin="round" {dash}/>' )

    def arrow(self, x: float, y: float, from_x: float, from_y: float, color: str) -> None:
        dx, dy = x - from_x, y - from_y
        length = max((dx * dx + dy * dy) ** 0.5, 1)
        ux, uy = dx / length, dy / length
        px, py = -uy, ux
        bx, by = x - ux * 13, y - uy * 13
        self.raw(f'<path d="M {x} {y} L {bx + px * 6} {by + py * 6} L {bx - px * 6} {by - py * 6} Z" fill="{color}"/>')

    def finish(self) -> str:
        return "\n".join(self.parts + ["</svg>", ""])


def heading(s: SVG, title: str, subtitle: str = "") -> None:
    s.text(48, 52, title, size=32, weight=700)


def icon(s: SVG, name: str, x: float, y: float, color: str, scale: float = 1.0) -> None:
    """Small consistent 24-unit line icons, centered at x/y."""
    sw = 2.2 * scale
    def p(d: str, c: str = color) -> None:
        s.raw(f'<path d="{d}" fill="none" stroke="{c}" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round"/>')
    def l(x1: float, y1: float, x2: float, y2: float, c: str = color) -> None:
        s.line(x + x1 * scale, y + y1 * scale, x + x2 * scale, y + y2 * scale, color=c, sw=sw)
    if name in {"pdf", "file", "bundle", "export"}:
        p(f'M {x-8*scale} {y-11*scale} H {x+3*scale} L {x+9*scale} {y-5*scale} V {y+11*scale} H {x-8*scale} Z')
        l(-4, 3, 5, 3); l(-4, 7, 3, 7)
        if name == "export":
            l(-2, -3, 5, -3, COLORS["green"]); l(5, -3, 2, -6, COLORS["green"]); l(5, -3, 2, 0, COLORS["green"])
    elif name in {"table", "schema"}:
        s.rect(x-10*scale, y-9*scale, 20*scale, 18*scale, fill="none", stroke=color, sw=sw, rx=2*scale)
        l(-10, -3, 10, -3); l(-3, -9, -3, 9); l(4, -9, 4, 9); l(-10, 3, 10, 3)
    elif name in {"local", "model", "terminal"}:
        s.rect(x-11*scale, y-8*scale, 22*scale, 16*scale, fill="none", stroke=color, sw=sw, rx=3*scale)
        l(-7, -2, -3, 1); l(-3, 1, -7, 4); l(0, 4, 6, 4)
    elif name in {"evidence", "search", "eval"}:
        s.circle(x-2*scale, y-2*scale, 7*scale, fill="none", stroke=color, sw=sw)
        l(3, 3, 10, 10)
        if name == "evidence":
            l(-6, -2, 2, -2); l(-2, -6, -2, 2)
    elif name in {"review", "person"}:
        s.circle(x, y-6*scale, 4*scale, fill="none", stroke=color, sw=sw)
        p(f'M {x-8*scale} {y+10*scale} C {x-7*scale} {y+2*scale}, {x+7*scale} {y+2*scale}, {x+8*scale} {y+10*scale}')
    elif name in {"check", "accepted"}:
        s.circle(x, y, 10*scale, fill="none", stroke=color, sw=sw)
        p(f'M {x-5*scale} {y} L {x-1*scale} {y+4*scale} L {x+6*scale} {y-5*scale}')
    elif name in {"settings", "sliders"}:
        for yy, knob in [(-7, -3), (0, 4), (7, -5)]:
            l(-10, yy, 10, yy)
            s.circle(x+knob*scale, y+yy*scale, 2.2*scale, fill=COLORS["surface"], stroke=color, sw=sw)
    elif name == "loop":
        p(f'M {x-8*scale} {y-2*scale} A {9*scale} {9*scale} 0 0 1 {x+6*scale} {y-7*scale} L {x+9*scale} {y-7*scale} L {x+9*scale} {y-11*scale}')
        p(f'M {x+8*scale} {y+2*scale} A {9*scale} {9*scale} 0 0 1 {x-6*scale} {y+7*scale} L {x-9*scale} {y+7*scale} L {x-9*scale} {y+11*scale}')
    elif name == "report":
        s.rect(x-11*scale, y-9*scale, 22*scale, 18*scale, fill="none", stroke=color, sw=sw, rx=2*scale)
        l(-6, 5, -6, 0); l(0, 5, 0, -5); l(6, 5, 6, -1)
    else:
        s.circle(x, y, 9*scale, fill="none", stroke=color, sw=sw)


def icon_badge(s: SVG, x: float, y: float, name: str, color: str, soft: str, size: float = 46) -> None:
    s.circle(x, y, size/2, fill=soft)
    icon(s, name, x, y, color, scale=size/52)


def card(s: SVG, x: float, y: float, w: float, h: float, title: str, body: str,
         name: str, color: str, soft: str, *, step: str | None = None) -> None:
    s.rect(x, y, w, h, shadow=True)
    s.rect(x, y, 6, h, fill=color, stroke=color, sw=0, rx=3)
    icon_badge(s, x+39, y+h/2, name, color, soft)
    title_lines = s.text(x+76, y+37, title, size=18, weight=700, max_width=w-92)
    body_y = y + 65 + (title_lines - 1) * 21.6
    s.text(x+76, body_y, body, size=14, fill=COLORS["muted"], max_width=w-92)
    if step:
        s.circle(x+17, y-10, 18, fill=color, stroke=COLORS["paper"], sw=3)
        s.text(x+17, y-4, step, size=14, weight=700, fill="#FFFFFF", anchor="middle")


def pill(s: SVG, x: float, y: float, w: float, label: str, color: str, soft: str) -> None:
    s.rect(x, y, w, 30, fill=soft, stroke="none", sw=0, rx=15)
    s.text(x+w/2, y+20, label, size=13, weight=700, fill=color, anchor="middle")


def diagram_icon_library() -> str:
    s = SVG(1280, 760, "Diagram icon library v2", "Reusable normalized vector icons grouped by semantic role.")
    heading(s, "Diagram icon system", "A compact, consistent symbol set for the v2 documentation schematics.")
    groups = [
        ("Inputs", COLORS["blue"], COLORS["blue_soft"], [("PDF", "pdf"), ("Table", "table"), ("Schema", "schema"), ("Settings", "settings")]),
        ("Processing", COLORS["teal"], COLORS["teal_soft"], [("Local app", "local"), ("Model", "model"), ("Loop", "loop"), ("Search", "search")]),
        ("Evidence & review", COLORS["amber"], COLORS["amber_soft"], [("Evidence", "evidence"), ("Review", "review"), ("Accepted", "accepted"), ("Eval", "eval")]),
        ("Artifacts & tools", COLORS["green"], COLORS["green_soft"], [("Bundle", "bundle"), ("Export", "export"), ("Report", "report"), ("Terminal", "terminal")]),
    ]
    for gi, (title, color, soft, items) in enumerate(groups):
        x = 48 + (gi % 2) * 608
        y = 124 + (gi // 2) * 294
        s.rect(x, y, 560, 250, shadow=False)
        s.text(x+24, y+34, title, size=17, weight=700, fill=color)
        for i, (label, name) in enumerate(items):
            ix = x+72+(i%4)*134
            iy = y+112
            icon_badge(s, ix, iy, name, color, soft, 58)
            s.text(ix, iy+60, label, size=14, weight=600, anchor="middle")
            s.text(ix, iy+83, "24 px / 2.2", size=12, fill=COLORS["muted"], anchor="middle")
    return s.finish()


def diagram_readme() -> str:
    s = SVG(1440, 650, "papers-to-table overview v2", "Five-step local-first workflow from source inputs through accepted-only export.")
    heading(s, "papers-to-table", "Extract source-linked values from scientific PDFs, review every decision, and export an audited workbook.")
    y, w, h, gap = 205, 238, 138, 38
    nodes = [
        ("Inputs", "PDFs, table, schema, config", "pdf", COLORS["blue"], COLORS["blue_soft"]),
        ("Local processing", "parse, retrieve, extract", "local", COLORS["teal"], COLORS["teal_soft"]),
        ("Cell proposals", "value, quote, PDF highlight", "evidence", COLORS["blue"], COLORS["blue_soft"]),
        ("Human review", "accept, edit, reject, no data", "review", COLORS["amber"], COLORS["amber_soft"]),
        ("Accepted export", "new XLSX plus audit artifacts", "export", COLORS["green"], COLORS["green_soft"]),
    ]
    xs = [38+i*(w+gap) for i in range(5)]
    s.rect(xs[1]-18, 150, w*2+gap+36, 248, fill=COLORS["teal_soft"], stroke=COLORS["teal"], sw=1.5, rx=20, dashed=True)
    pill(s, xs[1]+68, 136, 378, "PRIVATE LOCAL PROCESSING · LM STUDIO DEFAULT", COLORS["teal"], COLORS["surface"])
    for i, ((title, body, name, color, soft), x) in enumerate(zip(nodes, xs), 1):
        card(s, x, y, w, h, title, body, name, color, soft, step=str(i))
        if i < 5:
            s.line(x+w, y+h/2, xs[i]-8, y+h/2, color=COLORS["line"], arrow=True)
    principles = [
        ("Everything stays local", "Documents and processing remain on your machine.", COLORS["teal"], COLORS["teal_soft"], "local"),
        ("Sources included", "Every proposal includes its source and evidence.", COLORS["blue"], COLORS["blue_soft"], "evidence"),
        ("Human-reviewed export", "Only human-reviewed values are exported.", COLORS["green"], COLORS["green_soft"], "accepted"),
    ]
    for i, (title, body, color, soft, name) in enumerate(principles):
        x = 148+i*390
        s.rect(x, 470, 356, 104, shadow=False)
        icon_badge(s, x+42, 522, name, color, soft, 44)
        s.text(x+76, 510, title, size=16, weight=700, fill=color)
        s.text(x+76, 536, body, size=13.5, fill=COLORS["muted"], max_width=252)
    return s.finish()


def diagram_readme_user_overview() -> str:
    s = SVG(1440, 620, "Simple evidence trail overview v2", "A continuous source-to-table evidence trail through local proposal generation and human review.")

    # Minimal stage labels.
    for x, label, color in [(176, "Source", COLORS["blue"]), (446, "Local LLM", COLORS["teal"]), (690, "Proposal", COLORS["blue"]), (944, "Review (optional)", COLORS["line"]), (1232, "Table", COLORS["green"])]:
        s.text(x, 72, label, size=20, weight=700, fill=COLORS["ink"], anchor="middle")
        s.line(x-20, 88, x+20, 88, color=color, sw=2)

    # Source: a paper stack with a magnifier over one highlighted sentence.
    for x, y in [(34, 160), (46, 148), (58, 136)]:
        s.rect(x, y, 250, 350, fill=COLORS["surface"], stroke=COLORS["border"], sw=1.2, rx=7, shadow=True)
    s.text(183, 178, "RESEARCH ARTICLE", size=10.5, weight=700, fill=COLORS["muted"], anchor="middle")
    for yy, ww in [(204, 174), (226, 190), (248, 158), (356, 184), (378, 150), (414, 178), (436, 126)]:
        s.rect(88, yy, ww, 6, fill=COLORS["slate_soft"], stroke="none", sw=0, rx=3)
    s.text(84, 282, "We discovered that PE efficiency in", size=12, weight=400)
    s.text(84, 306, "HEK293T cells was much higher than", size=12, weight=400)
    s.text(84, 330, "previously observed,", size=12, weight=400)
    s.rect(80, 340, 210, 52, fill=COLORS["amber_soft"], stroke="none", sw=0, rx=4)
    s.text(84, 361, "reaching up to 95%", size=12, weight=400)
    s.text(84, 384, "(mean 67%).", size=12, weight=400)

    # Neutral flow line keeps color emphasis on meaning, not connectors.
    s.path("M 286 366 C 340 366, 354 338, 386 338 C 486 338, 500 338, 548 338 C 650 338, 768 338, 856 352 S 1002 388, 1064 388 C 1130 388, 1190 388, 1300 388", color=COLORS["line"], sw=2.5)
    for cx, cy in [(286, 366), (386, 338), (548, 338), (856, 352), (1064, 388), (1300, 388)]:
        s.circle(cx, cy, 6, fill=COLORS["surface"], stroke=COLORS["line"], sw=2)

    # Local processing occupies the transition from source to proposal.
    s.circle(446, 338, 60, fill=COLORS["teal_soft"], stroke=COLORS["teal"], sw=1.4)
    icon(s, "local", 446, 312, COLORS["teal"], 1.45)
    s.text(446, 354, "retrieve · extract", size=11, weight=600, fill=COLORS["teal"], anchor="middle")
    s.text(446, 374, "local · LM Studio", size=10, fill=COLORS["muted"], anchor="middle")

    # Proposal: one large value with its source attached.
    s.rect(558, 176, 294, 340, fill=COLORS["surface"], stroke=COLORS["border"], sw=1.4, rx=14, shadow=True)
    s.text(584, 210, "FIELD", size=10.5, weight=600, fill=COLORS["muted"])
    s.text(584, 236, "Max editing efficiency", size=17, weight=600)
    s.line(584, 254, 826, 254, color=COLORS["border"], sw=1)
    s.text(584, 280, "PROPOSED VALUE", size=10.5, weight=600, fill=COLORS["muted"])
    s.text(584, 326, "95%", size=38, weight=700, fill=COLORS["blue"])
    s.rect(580, 352, 250, 138, fill=COLORS["slate_soft"], stroke="none", sw=0, rx=10)
    s.text(596, 376, "EVIDENCE", size=10.5, weight=600, fill=COLORS["muted"])
    s.text(596, 401, "“PE efficiency … reaching up to", size=12, weight=400, fill=COLORS["muted"])
    s.text(596, 422, "95% (mean 67%).”", size=12, weight=400, fill=COLORS["muted"])
    s.text(596, 452, "p. 10785 · Abstract · lines 4–6", size=10.5, weight=400, fill=COLORS["muted"])
    s.text(596, 472, "GE02_optimized_prime_editing_cells.pdf", size=10.5, weight=400, fill=COLORS["muted"])

    # Review: simplified human checkpoint, visually centered on the evidence line.
    s.circle(944, 330, 68, fill=COLORS["slate_soft"], stroke="none", sw=0)
    icon(s, "review", 934, 320, COLORS["ink"], 1.35)
    s.circle(970, 354, 18, fill=COLORS["green_soft"], stroke=COLORS["surface"], sw=3)
    icon(s, "check", 970, 354, COLORS["green"], .58)
    s.text(944, 424, "human decision or skip", size=12, weight=600, fill=COLORS["muted"], anchor="middle")

    # Table: the accepted value glows in its destination cell.
    tx, ty, tw, th = 1064, 174, 340, 306
    s.rect(tx, ty, tw, th, fill=COLORS["surface"], stroke=COLORS["green"], sw=1.5, rx=12, shadow=True)
    s.rect(tx, ty, tw, 45, fill=COLORS["ink"], stroke="none", sw=0, rx=12)
    cols = [tx, tx+94, tx+174, tx+252, tx+tw]
    for xx in cols[1:-1]:
        s.line(xx, ty, xx, ty+th, color=COLORS["border"], sw=1)
    for yy in [ty+45, ty+97, ty+149, ty+201, ty+253]:
        s.line(tx, yy, tx+tw, yy, color=COLORS["border"], sw=1)
    s.text(tx+10, ty+28, "Paper", size=10.5, weight=700, fill="#FFFFFF")
    s.text(tx+102, ty+20, "Editing", size=9.5, weight=700, fill="#FFFFFF")
    s.text(tx+102, ty+34, "modality", size=9.5, weight=700, fill="#FFFFFF")
    s.text(tx+182, ty+20, "Primary", size=9.5, weight=700, fill="#FFFFFF")
    s.text(tx+182, ty+34, "assay", size=9.5, weight=700, fill="#FFFFFF")
    s.text(tx+260, ty+20, "Max editing", size=9.2, weight=700, fill="#FFFFFF")
    s.text(tx+260, ty+34, "efficiency", size=9.2, weight=700, fill="#FFFFFF")
    target_y = ty + 151
    s.rect(tx+253, target_y, 86, 49, fill=COLORS["green_soft"], stroke=COLORS["green"], sw=1.5, rx=5)
    s.text(tx+10, target_y+24, "Adikusuma", size=10.2, weight=700)
    s.text(tx+10, target_y+39, "et al. (2021)", size=9.3, weight=600)
    s.text(tx+102, target_y+30, "prime editing", size=9.5, weight=600)
    s.text(tx+182, target_y+24, "HEK293T", size=9.2, weight=600)
    s.text(tx+182, target_y+39, "cells", size=9.2, weight=600)
    s.text(tx+279, target_y+32, "95%", size=17, weight=700, fill=COLORS["green"])
    for row_y in [ty+72, ty+124, ty+228, ty+280]:
        for xx, ww in [(tx+12, 54), (tx+105, 42), (tx+184, 42), (tx+274, 38)]:
            s.rect(xx, row_y, ww, 6, fill=COLORS["slate_soft"], stroke="none", sw=0, rx=3)
    pill(s, 1138, 500, 192, "ACCEPTED VALUES ONLY", COLORS["green"], COLORS["green_soft"])
    return s.finish()


def diagram_readme_user_overview_larger() -> str:
    """Create the refined README variant with larger, reflowed stages and text."""
    payload = diagram_readme_user_overview()

    # Reflow the paper excerpt so the larger type keeps comfortable side margins.
    source_copy = {
        "We discovered that PE efficiency in": "We discovered that",
        "HEK293T cells was much higher than": "PE efficiency in HEK293T cells",
        "previously observed,": "was much higher than previously",
        "reaching up to 95%": "observed, reaching up to 95%",
    }
    for old, new in source_copy.items():
        old_tspan = f'>{old}</tspan>'
        if payload.count(old_tspan) != 1:
            raise ValueError(f"Expected one README source-text match for {old!r}")
        payload = payload.replace(old_tspan, f'>{new}</tspan>')

    # Let the review decision read as a compact caption beneath its icon.
    old_review = '<tspan x="944" dy="0">human decision or skip</tspan>'
    new_review = (
        '<tspan x="944" dy="0">human decision</tspan>\n'
        '<tspan x="944" dy="16">or skip</tspan>'
    )
    if payload.count(old_review) != 1:
        raise ValueError("Expected one README review-caption match")
    payload = payload.replace('x="944" y="424"', 'x="944" y="414"', 1)
    payload = payload.replace(old_review, new_review)

    # Widen the accepted-values badge while keeping it centered under the table.
    old_pill = '<rect x="1138" y="500" width="192" height="30"'
    new_pill = '<rect x="1118" y="500" width="232" height="30"'
    if payload.count(old_pill) != 1:
        raise ValueError("Expected one README accepted-values badge match")
    payload = payload.replace(old_pill, new_pill)

    # Shift the two crowded middle stages apart and keep their headings aligned.
    heading_adjustments = {
        '<text x="176" y="72"': '<text x="171" y="72"',
        '<line x1="156" y1="88" x2="196"': '<line x1="151" y1="88" x2="191"',
        '<text x="446" y="72"': '<text x="428" y="72"',
        '<line x1="426" y1="88" x2="466"': '<line x1="408" y1="88" x2="448"',
        '<text x="690" y="72"': '<text x="695" y="72"',
        '<line x1="670" y1="88" x2="710"': '<line x1="675" y1="88" x2="715"',
        '<text x="944" y="72"': '<text x="954" y="72"',
        '<line x1="924" y1="88" x2="964"': '<line x1="934" y1="88" x2="974"',
        '<text x="1232" y="72"': '<text x="1234" y="72"',
        '<line x1="1212" y1="88" x2="1252"': '<line x1="1214" y1="88" x2="1254"',
    }
    for old, new in heading_adjustments.items():
        if payload.count(old) != 1:
            raise ValueError(f"Expected one README heading match for {old!r}")
        payload = payload.replace(old, new)

    # Connect the three manifested artifacts directly. The Local LLM and Review
    # circles sit on top of the route as transitional steps, without ports of
    # their own; only the paper, proposal, and table expose attachment points.
    lines = payload.splitlines()
    connector_index = next(
        (i for i, line in enumerate(lines) if line.startswith('<path d="M 286 366 ')),
        None,
    )
    if connector_index is None:
        raise ValueError("Expected the README overview connector path")
    connector_lines = [
        '<path d="M 317.6 339.1 C 355 339.1, 390 338, 428 338 '
        'S 500 337.4, 537.7 337.4" '
        'fill="none" stroke="#AAB6C4" stroke-width="2.5" stroke-linecap="round" '
        'stroke-linejoin="round" />',
        '<path d="M 852.3 337.4 C 890 337.4, 914 329, 954 329 '
        'C 990 329, 1018 390.7, 1052.1 390.7" fill="none" '
        'stroke="#AAB6C4" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" />',
    ]
    # The original path is followed by six endpoint circles.
    lines[connector_index:connector_index + 7] = connector_lines
    payload = "\n".join(lines) + "\n"

    stage_starts = {
        '<rect x="34" ': (171, 323, 0, "(mean 67%)."),
        '<circle cx="446" ': (446, 338, -18, "local · LM Studio"),
        '<rect x="558" ': (705, 346, -10, "GE02_optimized_prime_editing_cells.pdf"),
        '<circle cx="944" ': (944, 345, 10, "or skip"),
        '<rect x="1064" ': (1234, 350, 0, "ACCEPTED VALUES ONLY"),
    }
    component_scale = 1.07
    font_attribute_scale = 1.20 / component_scale
    font_pattern = re.compile(r'font-size="([0-9.]+)"')

    def scale_font(match: re.Match[str]) -> str:
        value = round(float(match.group(1)) * font_attribute_scale, 1)
        rendered = f"{value:.1f}".rstrip("0").rstrip(".")
        return f'font-size="{rendered}"'

    output: list[str] = []
    active_end_text: str | None = None
    close_after_text = False
    for line in payload.splitlines():
        if active_end_text is None:
            for prefix, (cx, cy, dx, end_text) in stage_starts.items():
                if line.startswith(prefix):
                    output.append(
                        f'<g transform="translate({dx} 0) translate({cx} {cy}) '
                        f'scale({component_scale}) translate(-{cx} -{cy})">'
                    )
                    active_end_text = end_text
                    break

        if active_end_text is not None:
            line = font_pattern.sub(scale_font, line)
        elif 'font-size="20"' in line:
            line = line.replace('font-size="20"', 'font-size="24"')

        output.append(line)
        if active_end_text is not None and active_end_text in line:
            close_after_text = True
        elif close_after_text and line == "</text>":
            output.append("</g>")
            active_end_text = None
            close_after_text = False

    rendered = "\n".join(output) + "\n"
    ports = "\n".join(
        f'<circle cx="{x}" cy="{y}" r="4.5" fill="#FFFFFF" stroke="#AAB6C4" stroke-width="2"/>'
        for x, y in [
            (317.6, 339.1),
            (537.7, 337.4), (852.3, 337.4),
            (1052.1, 390.7),
        ]
    )
    return rendered.replace("</svg>\n", f"{ports}\n</svg>\n")


def lane(s: SVG, x: float, y: float, w: float, h: float, title: str, color: str, soft: str) -> None:
    s.rect(x, y, w, h, fill=soft, stroke=COLORS["border"], sw=1.3, rx=18)
    s.text(x+22, y+34, title, size=17, weight=700, fill=color)
    s.line(x+20, y+48, x+w-20, y+48, color=color, sw=2)


def diagram_lifecycle() -> str:
    s = SVG(
        1680,
        980,
        "Main-app details",
        "Four-lane lifecycle from setup and isolated PDF parsing through zero-embedding retrieval, local LLM extraction, optional evidence-gated fallbacks, quote anchoring, explicit review, and accepted-only export.",
    )
    heading(s, "Main-app details")
    top, height = 128, 788
    specs = [
        (36, 264, "1  Setup", COLORS["blue"], COLORS["blue_soft"]),
        (324, 268, "2  Prepare documents", COLORS["teal"], COLORS["teal_soft"]),
        (616, 676, "3  Extract proposals", COLORS["blue"], COLORS["blue_soft"]),
        (1316, 328, "4  Review & export", COLORS["amber"], COLORS["amber_soft"]),
    ]
    for x, w, title, color, soft in specs:
        lane(s, x, top, w, height, title, color, soft)

    # Lane 1 (Setup) and Lane 2 (Prepare documents)
    for x, items, color, soft in [
        (
            58,
            [
                ("Config", "paths and overrides", "settings"),
                ("Preflight", "inputs, parser, provider", "check"),
                ("Ready", "run bundle starts", "bundle"),
            ],
            COLORS["blue"],
            COLORS["blue_soft"],
        ),
        (
            348,
            [
                ("Parse PDFs", "Docling + pypdfium2 worker", "pdf"),
                ("Metadata", "title, DOI, authors, year", "schema"),
                ("Match rows", "matched, staged new, row-scoped", "table"),
            ],
            COLORS["teal"],
            COLORS["teal_soft"],
        ),
    ]:
        for i, (title, body, name) in enumerate(items):
            y = 222 + i * 188
            card(s, x, y, 220, 104, title, body, name, color, soft)
            if i < 2:
                s.line(x + 110, y + 104, x + 110, y + 178, color=COLORS["line"], arrow=True)

    # Lane 1 (Ready) -> Lane 2 (Parse PDFs)
    s.path("M 278 650 H 312 V 274 H 338", color=COLORS["line"], sw=2.5)
    s.arrow(348, 274, 312, 274, COLORS["line"])

    # Lane 3 primary extraction rail
    primary = [
        ("Retrieve evidence", "BM25-lite + coverage, rerank (no embeddings)", "evidence"),
        ("Build prompt", "KV-cached paper prefix + schema + chunks", "schema"),
        ("Local model call", "LM Studio json_schema + concise guard", "model"),
        ("Anchor & persist", "PDF bbox highlights + 1 proposal/cell", "bundle"),
    ]
    primary_ys = [201, 353, 505, 665]
    for i, ((title, body, name), y) in enumerate(zip(primary, primary_ys)):
        card(s, 642, y, 338, 104, title, body, name, COLORS["blue"], COLORS["blue_soft"])
        if i < 3:
            s.line(811, y + 104, 811, primary_ys[i + 1] - 6, color=COLORS["line"], arrow=True)

    # Lane 2 (Match rows) -> Lane 3 (Retrieve evidence)
    s.path("M 568 650 H 604 V 253 H 632", color=COLORS["line"], sw=2.5)
    s.arrow(642, 253, 604, 253, COLORS["line"])

    # Lane 3 optional evidence-gated rail (branches after Local model call and merges back into Anchor & persist)
    s.rect(1030, 201, 244, 540, fill="#FFFDF9", stroke=COLORS["amber"], sw=1.3, rx=16, dashed=True)
    pill(s, 1052, 215, 200, "OPTIONAL · BOUNDED", COLORS["amber"], COLORS["amber_soft"])
    opts = [
        ("Recall rescue", "expanded top-k or whole-doc", "search", COLORS["amber"], COLORS["amber_soft"]),
        ("Figure review", "planner → targeted vision", "evidence", COLORS["amber"], COLORS["amber_soft"]),
        ("Candidate select", "1 bounded call if conflicts", "table", COLORS["amber"], COLORS["amber_soft"]),
    ]
    opt_ys = [265, 415, 565]
    for (title, body, name, color, soft), y in zip(opts, opt_ys):
        s.rect(1044, y, 196, 108, shadow=False)
        icon_badge(s, 1072, y + 54, name, color, soft, 38)
        s.text(1098, y + 40, title, size=14, weight=700, max_width=132)
        s.text(1098, y + 66, body, size=12.5, fill=COLORS["muted"], max_width=132)

    # Entry branches from Local model call (980, 557) -> optional steps
    s.path("M 980 557 H 1006", color=COLORS["amber"], sw=2.0, dashed=True)
    s.path("M 1006 319 V 619", color=COLORS["amber"], sw=2.0, dashed=True)
    for (_, _, _, color, _), y in zip(opts, opt_ys):
        cy = y + 54
        s.line(1006, cy, 1044, cy, color=color, sw=2.0, arrow=True, dashed=True)

    # Return bus from optional steps -> Anchor & persist (980, 717)
    s.path("M 1240 319 H 1258 V 717 H 990", color=COLORS["amber"], sw=2.0, dashed=True)
    s.path("M 1240 469 H 1258", color=COLORS["amber"], sw=2.0, dashed=True)
    s.path("M 1240 619 H 1258", color=COLORS["amber"], sw=2.0, dashed=True)
    s.arrow(980, 717, 1010, 717, COLORS["amber"])
    s.text(1142, 707, "if triggered, merge back", size=11.5, weight=600, fill=COLORS["amber"], anchor="middle")

    # Canonical handoff (persisted run bundle) & Lane 4 (Review & export)
    s.rect(642, 822, 626, 64, fill=COLORS["surface"], stroke=COLORS["teal"], sw=1.5, rx=12)
    s.text(666, 848, "PERSISTED RUN BUNDLE · CANONICAL HANDOFF", size=12, weight=700, fill=COLORS["teal"])
    s.text(666, 872, "value · evidence · diagnostics · review state · provenance", size=14, weight=600)
    s.line(811, 769, 811, 814, color=COLORS["teal"], arrow=True)

    review = [
        ("Review proposals", "inspect PDF highlights & decide", "review", COLORS["amber"], COLORS["amber_soft"]),
        ("Accepted decisions", "accepted or accepted with edit", "accepted", COLORS["green"], COLORS["green_soft"]),
        ("Export copy", "workbook + .raw.json + audit", "export", COLORS["green"], COLORS["green_soft"]),
    ]
    for i, (title, body, name, color, soft) in enumerate(review):
        y = 232 + i * 208
        card(s, 1340, y, 280, 112, title, body, name, color, soft)
        if i < 2:
            s.line(1480, y + 112, 1480, y + 198, color=COLORS["line"], arrow=True)
    s.path("M 1268 854 H 1304 V 288 H 1330", color=COLORS["line"], sw=2.5)
    s.arrow(1340, 288, 1304, 288, COLORS["line"])
    pill(s, 1373, 814, 214, "ACCEPTED CHANGES ONLY", COLORS["green"], COLORS["green_soft"])
    return s.finish()


def diagram_retrieval_and_anchoring() -> str:
    s = SVG(
        1640,
        664,
        "Zero-embedding retrieval, prompt assembly, and PDF highlight anchoring",
        "Zoomed-in view of Main-app Lane 2 (Prepare documents) and Lane 3 (Extract proposals), showing how papers-to-table parses PDFs, builds a prepared lexical index without neural embeddings or a vector database, scores and reranks chunks, reuses a KV-cached paper prefix, and anchors quotes to PDF bounding boxes.",
    )
    heading(s, "How information is found & anchored")
    pill(
        s,
        48,
        72,
        764,
        "ZOOMS INTO MAIN-APP LANES 2–3 · ZERO NEURAL EMBEDDINGS · NO VECTOR DATABASE",
        COLORS["ink"],
        COLORS["slate_soft"],
    )

    w, h, top_y = 280, 412, 206
    xs = [50, 382, 688, 994, 1300]

    # Top lane-correspondence backdrops matching Main-app details (Lane 2 = Teal, Lane 3 = Blue)
    lane2_x, lane2_w = xs[0] - 16, w + 32
    lane3_x, lane3_w = xs[1] - 16, (xs[4] + w) - xs[1] + 32
    lane_y, lane_h = 122, 514
    lane(s, lane2_x, lane_y, lane2_w, lane_h, "2  Prepare documents", COLORS["teal"], COLORS["teal_soft"])
    lane(s, lane3_x, lane_y, lane3_w, lane_h, "3  Extract proposals", COLORS["blue"], COLORS["blue_soft"])

    stages = [
        (
            "1",
            "Parse & structure",
            "↳ Parse PDFs",
            "pdf",
            COLORS["teal"],
            COLORS["teal_soft"],
            [
                ("Docling + pypdfium2", "Typed blocks, reading order, PDF bboxes"),
                ("Figures & metadata", "Captions, crops, front-matter title/DOI"),
                ("Lazy PNGs + cache", "On-demand page render; SHA-256 cache"),
            ],
        ),
        (
            "2",
            "Chunk & index",
            "↳ Retrieve evidence (1/2)",
            "table",
            COLORS["blue"],
            COLORS["blue_soft"],
            [
                ("2-level sections", "e.g. Experiment 2 > Participants"),
                ("8-row subtables", "Splits large tables; repeats headers"),
                ("Dual text + reuse", "display_text vs typed retrieval_text"),
            ],
        ),
        (
            "3",
            "Score & rerank",
            "↳ Retrieve evidence (2/2)",
            "search",
            COLORS["blue"],
            COLORS["blue_soft"],
            [
                ("Row-scoped query", "Column + schema + row scope + hints"),
                ("Hybrid lexical score", "0.7 BM25-lite + 0.3 term coverage"),
                ("evidence_aware_v1", "Boosts nums/tables/figs; demotes refs; ≤4 neighbors"),
            ],
        ),
        (
            "4",
            "Prompt & extract",
            "↳ Build prompt → Model call",
            "model",
            COLORS["blue"],
            COLORS["blue_soft"],
            [
                ("KV-cached prefix", "Title, Authors, Outline, Abstract"),
                ("Primary-first context", "Top-k hits before neighbors + style"),
                ("Structured output", "json_schema ladder + concise guard"),
            ],
        ),
        (
            "5",
            "Anchor & rank",
            "↳ Anchor & persist",
            "evidence",
            COLORS["blue"],
            COLORS["blue_soft"],
            [
                ("1. Exact highlight", "Normalized match → PDF bbox (1.0)"),
                ("2. Approx highlight", "Token overlap ≥30% → approx box"),
                ("3. Fallback + rank", "Quote + page backfill; ranked primary"),
            ],
        ),
    ]

    for i, ((step, title, step_ref, icon_name, color, soft, blocks), x) in enumerate(zip(stages, xs)):
        s.rect(x, top_y, w, h, shadow=True, rx=16)
        s.rect(x, top_y, w, 6, fill=color, stroke=color, sw=0, rx=3)
        s.circle(x + 20, top_y - 8, 16, fill=color, stroke=soft, sw=3)
        s.text(x + 20, top_y - 3, step, size=13.5, weight=700, fill="#FFFFFF", anchor="middle")
        icon_badge(s, x + 38, top_y + 48, icon_name, color, soft, 42)
        s.text(x + 68, top_y + 42, title, size=17.5, weight=700)
        s.text(x + 68, top_y + 64, step_ref, size=12, weight=600, fill=color, max_width=w - 80)
        s.line(x + 18, top_y + 86, x + w - 18, top_y + 86, color=COLORS["border"], sw=1.2)

        for bi, (btitle, bbody) in enumerate(blocks):
            by = top_y + 104 + bi * 96
            s.rect(x + 16, by, w - 32, 84, fill=COLORS["slate_soft"], stroke="none", sw=0, rx=10)
            s.text(x + 28, by + 26, btitle, size=13.5, weight=700, fill=color)
            s.text(x + 28, by + 48, bbody, size=12.5, fill=COLORS["muted"], max_width=w - 56)

        if i < 4:
            s.line(x + w, top_y + h / 2, xs[i + 1] - 4, top_y + h / 2, color=COLORS["line"], sw=2.5, arrow=True)

    return s.finish()


def diagram_optimizer() -> str:
    s=SVG(1500,760,"Optimizer tool v2","Repeated candidate by benchmark by replicate studies produce persisted bundles, Eval scores, aggregates, and reports.")
    heading(s,"Optimizer tool")
    s.rect(44,126,1070,568,fill=COLORS["blue_soft"],stroke=COLORS["blue"],sw=1.5,rx=20)
    icon_badge(s, 98, 163, "loop", COLORS["blue"], COLORS["surface"], 38)
    pill(s,124,148,354,"REPEAT: CANDIDATE × BENCHMARK × REPLICATE",COLORS["blue"],COLORS["surface"])
    sequence=[("Candidate settings","model, prompt, retrieval","settings",COLORS["blue"],COLORS["blue_soft"]),("Main-app run","headless eval mode","local",COLORS["teal"],COLORS["teal_soft"]),("Persisted run bundle","proposals, evidence, diagnostics","bundle",COLORS["teal"],COLORS["teal_soft"]),("Eval scoring","deterministic + LLM judges","eval",COLORS["blue"],COLORS["blue_soft"]),("Per-run result","metrics and caveats","table",COLORS["blue"],COLORS["blue_soft"])]
    xs=[72,278,492,720,930]
    widths=[174,184,196,184,154]
    for i,((title,body,name,color,soft),x,w) in enumerate(zip(sequence,xs,widths)):
        card(s,x,270,w,150,title,body,name,color,soft)
        if i<4:s.line(x+w,345,xs[i+1]-10,345,color=COLORS["line"],arrow=True)
    inputs=[("Benchmark","masked inputs and gold answers","table"),("Judge A","primary LLM judge","eval"),("Judge B","2nd judge (consensus)","eval")]
    for i,(title,body,name) in enumerate(inputs):
        x=566+i*170
        s.rect(x,500,152,98,shadow=False)
        icon_badge(s,x+28,549,name,COLORS["blue"],COLORS["blue_soft"],38)
        s.text(x+52,535,title,size=13.5,weight=700,max_width=92)
        s.text(x+52,562,body,size=11.5,fill=COLORS["muted"],max_width=92)
        target_x = 796 + i * 16
        s.path(f"M {x+76} 500 V 458 H {target_x} V 432", color=COLORS["line"], sw=2)
        s.arrow(target_x, 420, target_x, 458, COLORS["line"])
    # aggregation outside repeat boundary
    s.line(1114,345,1160,345,color=COLORS["amber"],arrow=True)
    card(s,1170,236,286,150,"Aggregate study","combine and rank candidates across completed runs","report",COLORS["amber"],COLORS["amber_soft"])
    s.line(1313,386,1313,442,color=COLORS["line"],arrow=True)
    card(s,1170,452,286,150,"HTML reports","recommendations, plots, caveats","report",COLORS["green"],COLORS["green_soft"])
    pill(s,1196,620,234,"AFTER ALL RUNS COMPLETE",COLORS["amber"],COLORS["amber_soft"])
    return s.finish()


def diagram_agents(active: str | None = None) -> str:
    active_label = active or "both"
    s = SVG(
        1440,
        450,
        f"Two agent skills: {active_label} highlighted",
        "Comparison of the local-app and agent-kit skills, showing each skill's workflow and highlighting the skill described on this page.",
    )
    heading(s, "Two agent skills")
    entries = [
        (
            48,
            '"local-app"',
            "Drives your locally installed papers-to-table app with LM Studio",
            ["Agent", "Local CLI + LM Studio", "Run bundle + review"],
            "repeatable local runs + full diagnostics + review/export",
            "terminal",
            COLORS["teal"],
            COLORS["teal_soft"],
        ),
        (
            744,
            '"agent-kit"',
            "Standalone and portable; works with cloud-based agents such as Codex and Claude",
            ["Agent reads PDFs", "review_input.json", "CSV + optional review"],
            "no local app install or LM Studio required",
            "bundle",
            COLORS["blue"],
            COLORS["blue_soft"],
        ),
    ]
    for x, title, body, steps, outcome, name, color, soft in entries:
        key = title.strip('"')
        highlighted = active is None or key == active
        card_color = color if highlighted else COLORS["line"]
        card_soft = soft if highlighted else COLORS["slate_soft"]
        ink = COLORS["ink"] if highlighted else COLORS["muted"]
        s.rect(x, 102, 648, 294, fill=card_soft, stroke=card_color, sw=1.6, rx=18, shadow=highlighted)
        icon_badge(s, x + 58, 174, name, card_color, COLORS["surface"], 54)
        s.text(x + 106, 158, title, size=26, weight=700, fill=ink)
        s.text(x + 106, 196, body, size=15.5, fill=COLORS["muted"], max_width=510)

        # Compact 3-chip architectural mini-flow
        chip_widths = [148, 192, 198]
        chip_gap = 22
        cx = x + 32
        cy = 254
        for si, (label, cw) in enumerate(zip(steps, chip_widths)):
            s.rect(cx, cy, cw, 44, fill=COLORS["surface"], stroke=card_color, sw=1.2, rx=10)
            s.text(cx + cw / 2, cy + 27, label, size=13, weight=600, fill=ink, anchor="middle")
            if si < 2:
                s.line(cx + cw + 2, cy + 22, cx + cw + chip_gap - 2, cy + 22, color=card_color, sw=1.8, arrow=True)
            cx += cw + chip_gap

        s.text(x + 32, 348, outcome, size=15.5, weight=700, fill=card_color, max_width=584)
    return s.finish()


def diagram_agents_neutral() -> str:
    return diagram_agents()


def diagram_agents_agent_kit() -> str:
    return diagram_agents("agent-kit")


def diagram_agents_local_app() -> str:
    return diagram_agents("local-app")


FIGURES = [
    ("00_icon_library", diagram_icon_library),
    ("01_readme_overview_refined", diagram_readme),
    ("01_readme_user_overview_refined", diagram_readme_user_overview),
    ("01_readme_user_overview_refined_larger", diagram_readme_user_overview_larger),
    ("02_main_app_lifecycle_refined", diagram_lifecycle),
    ("03_orchestrator_eval_benchmark_refined", diagram_optimizer),
    ("04_agent_skills_refined", diagram_agents_neutral),
    ("04_agent_skills_agent_kit_refined", diagram_agents_agent_kit),
    ("04_agent_skills_local_app_refined", diagram_agents_local_app),
    ("05_retrieval_and_anchoring_refined", diagram_retrieval_and_anchoring),
]


README = """# Refined SVG schematics

Generated by `docs/diagrams/make_refined_svg_schematics.py`. This is the canonical diagram source and output set used by the README and MkDocs manual.

## Included figures

- `00_icon_library`: normalized icons grouped by semantic role.
- `01_readme_overview_refined`: concise technical workflow for the MkDocs home page.
- `01_readme_user_overview_refined`: example-driven overview for first-time README visitors.
- `01_readme_user_overview_refined_larger`: README-approved larger-text variant; the original remains as a backup.
- `02_main_app_lifecycle_refined`: four-lane main-app lifecycle with an optional bounded-processing rail.
- `03_orchestrator_eval_benchmark_refined`: candidate × benchmark × replicate orchestration, persisted run bundles, Eval inputs, aggregation, and reporting.
- `04_agent_skills_refined`: neutral comparison of the app-backed and standalone agent workflows.
- `04_agent_skills_agent_kit_refined`: agent-kit page variant with the portable skill highlighted.
- `04_agent_skills_local_app_refined`: local-app page variant with the app-backed skill highlighted.
- `05_retrieval_and_anchoring_refined`: five-stage view of zero-embedding lexical retrieval, KV-cached prompt assembly, and deterministic PDF highlight anchoring.

Each figure is emitted as editable SVG and a high-resolution PNG preview.

## Visual system

- Off-white canvas and white surfaces with restrained borders and shadows.
- Dark navy text with a single consistent semantic color palette across all schematics:
  - **Teal** (`#078B83`): local runtime, PDF preparation, persisted run bundle, and the `local-app` skill.
  - **Blue** (`#2563EB`): core pipeline flow, setup, retrieval/prompting/extraction/anchoring, Eval scoring, and the standalone `agent-kit` workflow.
  - **Amber** (`#D97706`): human review decisions, optional bounded fallback gates, and cross-run study aggregation.
  - **Green** (`#168A4B`): accepted values and final deliverable outputs (exported workbooks, tables, reports).
- Standard font fallback: Inter, Segoe UI, Arial, sans-serif.
- Consistent card radius, spacing, icon optical size, connector weight, and body text sizing.
- Neutral primary connectors; dashed amber connectors indicate optional bounded processing.

## Accessibility and portability

SVGs contain descriptive `<title>` and `<desc>` elements, use `role="img"` with `aria-labelledby`, draw explicit vector arrowheads, and reference no external images, fonts, scripts, or stylesheets.

## Semantic boundaries

- The main app is local-first by default and never mutates source workbooks in place.
- Export includes accepted changes only.
- Optimizer orchestrates; the main app extracts; Eval scores persisted outputs.
- The local-app skill depends on the installed app. The portable agent kit does not require the app or LM Studio.

## Regeneration

From the repository root:

```bash
python docs/diagrams/make_refined_svg_schematics.py
```

The generator validates XML structure, accessible labeling, view boxes, unique IDs, and absence of external resource references after writing the figures.
"""


def render_png(svg_path: Path, png_path: Path) -> None:
    doc = fitz.open("svg", svg_path.read_bytes())
    page = doc[0]
    pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
    pix.save(png_path)
    doc.close()


def validate_svg(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    root = ET.fromstring(text)
    if root.attrib.get("viewBox") != f"0 0 {root.attrib.get('width')} {root.attrib.get('height')}":
        raise ValueError(f"invalid viewBox: {path}")
    ids = [node.attrib["id"] for node in root.iter() if "id" in node.attrib]
    if len(ids) != len(set(ids)):
        raise ValueError(f"duplicate SVG ids: {path}")
    if not any(node.tag.endswith("title") for node in root.iter()) or not any(node.tag.endswith("desc") for node in root.iter()):
        raise ValueError(f"missing title/desc: {path}")
    forbidden = ["http://", "https://", "<image", "<script", "@import"]
    body = text.replace('xmlns="http://www.w3.org/2000/svg"', "")
    if any(token in body for token in forbidden):
        raise ValueError(f"external or executable resource found: {path}")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    hashes: list[str] = []
    for name, builder in FIGURES:
        svg_path = OUT_DIR / f"{name}.svg"
        png_path = OUT_DIR / f"{name}.png"
        payload = builder()
        svg_path.write_text(payload, encoding="utf-8", newline="\n")
        validate_svg(svg_path)
        render_png(svg_path, png_path)
        hashes.append(f"{name}: {hashlib.sha256(payload.encode()).hexdigest()[:12]}")
    (OUT_DIR / "README.md").write_text(README, encoding="utf-8", newline="\n")
    print(f"Generated and validated {len(FIGURES)} SVG/PNG pairs in {OUT_DIR}")
    print("\n".join(hashes))


if __name__ == "__main__":
    main()
