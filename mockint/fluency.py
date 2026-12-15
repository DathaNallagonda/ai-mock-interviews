import re
from dataclasses import dataclass, field
from typing import Any

from mockint.config import Settings

HESITATION = re.compile(r"^(u+h+|u+m+|h+m+|e+r+m*|a+h+|m+)$")
PUNCT = re.compile(r"[^\w']+")
SENTENCE_END = re.compile(r"[.?!]$")


@dataclass
class Word:
    text: str
    start: float
    end: float


@dataclass
class FluencyReport:
    word_count: int
    duration_seconds: float
    wpm: float
    filler_count: int
    fillers_per_minute: float
    filler_breakdown: dict[str, int]
    clusters: list[dict[str, Any]]
    worst_moments: list[dict[str, Any]]
    long_pauses: list[dict[str, float]]
    flags: list[str] = field(default_factory=list)
    score: float = 10.0

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


def normalize(token: str) -> str:
    return PUNCT.sub("", token.lower())


def to_words(raw_words: list[dict[str, Any]]) -> list[Word]:
    words = []
    for item in raw_words:
        text = str(item.get("word") or item.get("text") or "").strip()
        if text:
            words.append(Word(text=text, start=float(item["start"]), end=float(item["end"])))
    return words


def _canonical_filler(token: str, singles: set[str]) -> str | None:
    if HESITATION.match(token):
        return "um" if "m" in token else "uh"
    return token if token in singles else None


def find_fillers(words: list[Word], fillers: list[str]) -> list[tuple[int, int, str]]:
    singles = {f for f in fillers if " " not in f}
    phrases = sorted((f.split() for f in fillers if " " in f), key=len, reverse=True)
    tokens = [normalize(w.text) for w in words]
    hits = []
    i = 0
    while i < len(tokens):
        matched = False
        for phrase in phrases:
            if tokens[i : i + len(phrase)] == phrase:
                hits.append((i, i + len(phrase) - 1, " ".join(phrase)))
                i += len(phrase)
                matched = True
                break
        if matched:
            continue
        label = _canonical_filler(tokens[i], singles) if tokens[i] else None
        if label:
            hits.append((i, i, label))
        i += 1
    return hits


def split_sentences(words: list[Word], gap: float) -> list[tuple[int, int]]:
    spans = []
    start = 0
    for i, word in enumerate(words):
        last = i == len(words) - 1
        boundary = SENTENCE_END.search(word.text) is not None
        if not last and words[i + 1].start - word.end >= gap:
            boundary = True
        if boundary or last:
            spans.append((start, i))
            start = i + 1
    return spans


def _score(report: FluencyReport, settings: Settings) -> float:
    score = 10.0
    excess = max(0.0, report.fillers_per_minute - settings.filler_flag_per_minute / 2)
    score -= min(4.0, excess * 0.6)
    score -= min(2.0, 0.5 * len(report.clusters))
    score -= min(2.0, 0.5 * len(report.long_pauses))
    if report.word_count and not settings.slow_wpm <= report.wpm <= settings.fast_wpm:
        score -= 1.0
    return round(max(0.0, score), 1)


def analyze(raw_words: list[dict[str, Any]], settings: Settings) -> FluencyReport:
    words = to_words(raw_words)
    if not words:
        report = FluencyReport(0, 0.0, 0.0, 0, 0.0, {}, [], [], [], ["No speech detected"], 0.0)
        return report
    duration = max(words[-1].end - words[0].start, 1.0)
    minutes = duration / 60
    hits = find_fillers(words, settings.fillers)
    breakdown: dict[str, int] = {}
    for _, _, label in hits:
        breakdown[label] = breakdown.get(label, 0) + 1
    clusters = []
    for first, last in split_sentences(words, settings.sentence_gap_seconds):
        inside = [h for h in hits if first <= h[0] <= last]
        if len(inside) >= settings.cluster_min_fillers:
            clusters.append(
                {
                    "start": round(words[first].start, 2),
                    "end": round(words[last].end, 2),
                    "filler_count": len(inside),
                    "fillers": [h[2] for h in inside],
                    "text": " ".join(w.text for w in words[first : last + 1]),
                }
            )
    worst = sorted(clusters, key=lambda c: (-c["filler_count"], c["start"]))[:3]
    pauses = [
        {"after_word": words[i].text, "start": round(words[i].end, 2), "seconds": round(words[i + 1].start - words[i].end, 2)}
        for i in range(len(words) - 1)
        if words[i + 1].start - words[i].end >= settings.long_pause_seconds
    ]
    wpm = len(words) / minutes
    fpm = len(hits) / minutes
    flags = []
    if fpm > settings.filler_flag_per_minute:
        flags.append(f"High filler rate: {fpm:.1f} per minute")
    if clusters:
        flags.append(f"{len(clusters)} filler cluster(s)")
    if wpm < settings.slow_wpm:
        flags.append(f"Speaking slowly: {wpm:.0f} words per minute")
    elif wpm > settings.fast_wpm:
        flags.append(f"Speaking fast: {wpm:.0f} words per minute")
    if pauses:
        flags.append(f"{len(pauses)} long pause(s)")
    report = FluencyReport(
        word_count=len(words),
        duration_seconds=round(duration, 1),
        wpm=round(wpm, 1),
        filler_count=len(hits),
        fillers_per_minute=round(fpm, 1),
        filler_breakdown=breakdown,
        clusters=clusters,
        worst_moments=worst,
        long_pauses=pauses,
        flags=flags,
    )
    report.score = _score(report, settings)
    return report


def session_summary(reports: list[dict[str, Any] | None]) -> dict[str, Any]:
    indexed = [(i, r) for i, r in enumerate(reports) if r]
    total_fillers = sum(r["filler_count"] for _, r in indexed)
    total_minutes = sum(r["duration_seconds"] for _, r in indexed) / 60
    moments = []
    for index, report in indexed:
        for moment in report["worst_moments"]:
            moments.append({**moment, "answer_index": index})
    moments.sort(key=lambda m: -m["filler_count"])
    return {
        "fillers_per_minute": round(total_fillers / total_minutes, 1) if total_minutes else 0.0,
        "total_fillers": total_fillers,
        "worst_moments": moments[:3],
    }
