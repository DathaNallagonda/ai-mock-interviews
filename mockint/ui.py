import html
import re

INK = "#1D2B64"
INK_SOFT = "#4A5585"
PAPER = "#F7F9FD"
RULE = "#D5DEEE"
MARGIN = "#C8433A"
MARIGOLD = "#F4B73D"
GRAPHITE = "#23262E"

HESITATION = r"u+h+|u+m+|h+m+|e+r+m*|a+h+"

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Martel:wght@400;700;800&family=Mukta:wght@400;500;700&display=swap');

html, body, .stApp, .stMarkdown, .stMarkdown p, .stMarkdown li, label, button, input, textarea, .stCaption {{
    font-family: 'Mukta', system-ui, sans-serif;
}}
.stApp {{ background: {PAPER}; color: {GRAPHITE}; }}
.stMarkdown p, .stMarkdown li {{ font-size: 1.06rem; line-height: 1.55; max-width: 72ch; }}
h1, h2, h3 {{ font-family: 'Martel', Georgia, serif !important; color: {INK}; letter-spacing: -0.01em; }}
h1 {{ font-weight: 800 !important; font-size: 2.6rem !important; line-height: 1.15 !important; }}
h2 {{ font-weight: 700 !important; font-size: 1.6rem !important; }}
h3 {{ font-weight: 700 !important; font-size: 1.2rem !important; }}
[data-testid="stSidebar"] {{ background: #EDF1F9; border-right: 1px solid {RULE}; }}
.stButton button[kind="primary"] {{
    background: {INK}; border: 1px solid {INK}; border-radius: 6px; font-weight: 700; padding: 0.5rem 1.4rem;
}}
.stButton button[kind="primary"], .stButton button[kind="primary"] p {{ color: #fff; }}
.stButton button[kind="primary"]:hover {{ background: #273a85; border-color: #273a85; }}
.stButton button[kind="primary"]:disabled {{ background: {RULE}; border-color: {RULE}; }}
.stButton button[kind="primary"]:disabled p {{ color: {INK_SOFT}; }}
.stButton button:focus-visible, input:focus-visible {{ outline: 3px solid {MARIGOLD} !important; outline-offset: 2px; }}

.mi-lede {{ font-size: 1.15rem; color: {INK_SOFT}; max-width: 60ch; margin: -0.4rem 0 1.6rem; }}
.mi-status {{ color: {INK_SOFT}; font-size: 0.98rem; margin-bottom: 0.4rem; }}

.mi-question {{
    font-family: 'Martel', Georgia, serif; font-weight: 700; color: {INK};
    font-size: clamp(1.6rem, 3.2vw, 2.5rem); line-height: 1.3; max-width: 30ch;
    margin: 0.3rem 0 1.4rem; padding-left: 1.1rem; border-left: 5px solid {INK};
}}
.mi-question.mi-follow {{ border-left-color: {MARIGOLD}; }}

.mi-sheet {{
    position: relative; background-color: #fff;
    background-image: repeating-linear-gradient(to bottom, transparent 0, transparent 31px, {RULE} 31px, {RULE} 32px);
    border: 1px solid {RULE}; border-radius: 4px;
    padding: 6px 1.2rem 6px 3.4rem; line-height: 32px; font-size: 1.08rem; color: {GRAPHITE};
    max-width: 78ch; margin: 0.2rem 0 1rem;
}}
.mi-sheet::before {{ content: ""; position: absolute; top: 0; bottom: 0; left: 2.4rem; border-left: 2px solid {MARGIN}; opacity: 0.55; }}
.mi-sheet .mi-time {{ position: absolute; left: 0.35rem; width: 1.8rem; text-align: right; font-size: 0.82rem; color: {MARGIN}; }}
.mi-sheet mark {{
    background: linear-gradient(transparent 18%, {MARIGOLD}AA 18%, {MARIGOLD}AA 86%, transparent 86%);
    color: inherit; padding: 0 0.12em; border-radius: 2px;
}}

.mi-score {{ display: flex; align-items: baseline; gap: 0.6rem; margin: 0.4rem 0 0.2rem; }}
.mi-score b {{ font-family: 'Martel', Georgia, serif; font-size: 4.2rem; line-height: 1; color: {INK}; }}
.mi-score span {{ font-size: 1.4rem; color: {INK_SOFT}; }}
.mi-memo, .mi-memo tr, .mi-memo td {{ border: none; background: transparent; }}
.mi-memo {{ border-collapse: collapse; width: 100%; max-width: 560px; margin: 0.6rem 0 1.6rem; }}
.mi-memo td {{ padding: 0.45rem 0; border-bottom: 1px solid {RULE} !important; font-size: 1.02rem; vertical-align: middle; }}
.mi-memo td.n {{ text-align: right; width: 3.5rem; font-weight: 700; color: {INK}; }}
.mi-memo td.bar {{ width: 45%; padding-left: 1rem; }}
.mi-memo .track {{ height: 6px; background: {RULE}; border-radius: 3px; }}
.mi-memo .fill {{ height: 6px; background: {INK}; border-radius: 3px; }}
.mi-memo .fill.low {{ background: {MARGIN}; }}
.mi-history td.d {{ color: {INK_SOFT}; width: 7rem; }}
.mi-panel {{ display: flex; flex-wrap: wrap; gap: 0.6rem 1.6rem; margin: 0 0 1.2rem; }}
.mi-seat {{ padding: 0.2rem 0 0.2rem 0.7rem; border-left: 3px solid {RULE}; color: {INK_SOFT}; line-height: 1.3; }}
.mi-seat b {{ display: block; font-weight: 500; color: {GRAPHITE}; }}
.mi-seat.on {{ border-left-color: {INK}; }}
.mi-seat.on b {{ color: {INK}; font-weight: 700; }}
.mi-note {{ color: {INK_SOFT}; font-size: 0.95rem; }}

.mi-table {{ display: flex; flex-wrap: wrap; gap: 0.5rem; margin: 0 0 1.4rem; }}
.mi-plate {{
    min-width: 8.5rem; padding: 0.45rem 0.8rem; background: #fff; border: 1px solid {RULE};
    border-bottom: 4px solid {RULE}; border-radius: 4px; line-height: 1.25;
}}
.mi-plate b {{ display: block; font-family: 'Martel', Georgia, serif; font-weight: 700; color: {GRAPHITE}; font-size: 0.98rem; }}
.mi-plate span {{ color: {INK_SOFT}; font-size: 0.88rem; }}
.mi-plate.on {{ border-bottom-color: {INK}; }}
.mi-plate.on b {{ color: {INK}; }}
.mi-plate.you {{ border-bottom-color: {MARIGOLD}; }}
.mi-feed {{ max-width: 80ch; margin: 0 0 0.4rem; }}
.mi-line {{ display: grid; grid-template-columns: 8.5rem 1fr; gap: 0 1rem; padding: 0.5rem 0; border-top: 1px solid {RULE}; }}
.mi-line .who {{ font-weight: 700; color: {INK_SOFT}; font-size: 0.95rem; padding-top: 0.15rem; }}
.mi-line .said {{ font-size: 1.04rem; line-height: 1.55; color: {GRAPHITE}; }}
.mi-line.mod .said {{ color: {INK_SOFT}; font-style: italic; }}
.mi-line.me .who {{ color: {INK}; }}
.mi-line.me .mi-sheet {{ margin: 0; }}
.mi-feed.latest .mi-line {{ border-top: 2px solid {INK}; }}
.mi-feed.latest .said {{ font-size: 1.2rem; }}
.mi-queue-q {{ font-weight: 700; font-size: 1.06rem; color: {GRAPHITE}; margin: 0 0 0.2rem; }}
.mi-cue {{ font-weight: 700; color: {INK}; font-size: 1.06rem; margin: 1rem 0 0.2rem; }}
@media (max-width: 640px) {{ .mi-line {{ grid-template-columns: 1fr; }} }}

@media (prefers-reduced-motion: reduce) {{ * {{ transition: none !important; animation: none !important; }} }}
@media (max-width: 640px) {{ h1 {{ font-size: 2rem !important; }} .mi-score b {{ font-size: 3.2rem; }} }}
</style>
"""


def filler_pattern(fillers: list[str]) -> re.Pattern:
    words = sorted((re.escape(f) for f in fillers), key=len, reverse=True)
    words = [w.replace(r"\ ", r"\s+") for w in words]
    return re.compile(r"(?<![\w'])(" + "|".join(words + [HESITATION]) + r")(?![\w'])", re.IGNORECASE)


def highlight(text: str, fillers: list[str]) -> str:
    safe = html.escape(text)
    return filler_pattern(fillers).sub(lambda m: f"<mark>{m.group(0)}</mark>", safe)


def question(text: str, follow_up: bool = False) -> str:
    cls = "mi-question mi-follow" if follow_up else "mi-question"
    return f'<div class="{cls}" role="heading" aria-level="2">{html.escape(text)}</div>'


def answer_sheet(text: str, fillers: list[str], seconds: float | None = None) -> str:
    stamp = f'<span class="mi-time">{seconds:.0f}s</span>' if seconds is not None else ""
    body = highlight(text, fillers) if text else "<em>No answer recorded.</em>"
    return f'<div class="mi-sheet">{stamp}{body}</div>'


def overall(score: float) -> str:
    return f'<div class="mi-score"><b>{score:.1f}</b><span>out of 10</span></div>'


def marks_memo(rows: list[tuple[str, float | None]]) -> str:
    cells = []
    for label, value in rows:
        if value is None:
            continue
        pct = max(0.0, min(100.0, value * 10))
        low = " low" if value < 5 else ""
        cells.append(
            f'<tr><td>{html.escape(label)}</td><td class="bar"><div class="track">'
            f'<div class="fill{low}" style="width:{pct:.0f}%"></div></div></td><td class="n">{value:.1f}</td></tr>'
        )
    return f'<table class="mi-memo">{"".join(cells)}</table>'


def history_table(rows: list[tuple[str, str, float | None]]) -> str:
    cells = "".join(
        f'<tr><td class="d">{html.escape(day)}</td><td>{html.escape(label)}</td>'
        f'<td class="n">{"" if score is None else f"{score:.1f}"}</td></tr>'
        for day, label, score in rows
    )
    return f'<table class="mi-memo mi-history">{cells}</table>'


def panel_strip(panel: list[dict], active: str) -> str:
    seats = "".join(
        f'<div class="mi-seat{" on" if p["name"] == active else ""}"><b>{html.escape(p["name"])}</b>{html.escape(p["role"])}</div>'
        for p in panel
    )
    return f'<div class="mi-panel" aria-label="Interview panel">{seats}</div>'


def gd_table(seats: list[dict], candidate_name: str, active: str) -> str:
    plates = "".join(
        f'<div class="mi-plate{" on" if s["name"] == active else ""}"><b>{html.escape(s["name"])}</b>'
        f'<span>{html.escape(s["style"].capitalize())}</span></div>'
        for s in seats
    )
    me = "on you" if active == "candidate" else "you"
    plates += f'<div class="mi-plate {me}"><b>{html.escape(candidate_name)}</b><span>You</span></div>'
    return f'<div class="mi-table" aria-label="Participants">{plates}</div>'


def gd_feed(turns: list[dict], candidate_name: str, fillers: list[str], latest: bool = False) -> str:
    lines = []
    for turn in turns:
        if turn["speaker"] == "candidate":
            who, cls = candidate_name.split()[0], "me"
            said = answer_sheet(turn["text"], fillers)
        else:
            who = turn["speaker"].split()[0] if turn["kind"] != "moderator" else "Moderator"
            cls = "mod" if turn["kind"] == "moderator" else "seat"
            said = html.escape(turn["text"]) + (" —" if turn.get("cut_off") else "")
        lines.append(f'<div class="mi-line {cls}"><div class="who">{html.escape(who)}</div><div class="said">{said}</div></div>')
    if not lines:
        return ""
    return f'<div class="mi-feed{" latest" if latest else ""}">{"".join(lines)}</div>'
