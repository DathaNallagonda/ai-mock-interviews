import io
import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from mockint.llm import ChatModel

STOPWORDS = set(
    "a an the and or but if of to in on for with by at from as is are was were be been it its this that these those "
    "what which who how why when where do does did can could should would will you your i we they he she them our "
    "not no so than then there here about into over under also more most very just".split()
)

NOTES_SYSTEM = """You write interview questions from a candidate's own study notes, for an Indian campus placement mock interview.
Return strict JSON: {"questions": [{"text": one spoken question in one or two sentences, "topic": short lowercase topic}]}
Ask only about what the notes cover, the way a TCS or Infosys technical panel would. Mix definitions, comparisons and "how would you use this" questions."""


def tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9+#]+", text.lower()) if t not in STOPWORDS and len(t) > 1]


def read_note_file(name: str, data: bytes) -> str:
    if name.lower().endswith(".pdf"):
        import pdfplumber

        with pdfplumber.open(io.BytesIO(data)) as pdf:
            return "\n".join(page.extract_text() or "" for page in pdf.pages)
    return data.decode("utf-8", errors="ignore")


def chunk_text(text: str, source: str, size: int = 120, overlap: int = 30) -> list[dict[str, str]]:
    words = text.split()
    chunks = []
    step = max(1, size - overlap)
    for start in range(0, len(words), step):
        piece = " ".join(words[start : start + size])
        if len(piece.split()) >= 12:
            chunks.append({"source": source, "text": piece})
        if start + size >= len(words):
            break
    return chunks


@dataclass
class NotesIndex:
    chunks: list[dict[str, str]] = field(default_factory=list)
    k1: float = 1.5
    b: float = 0.75

    def __post_init__(self):
        self._docs = [Counter(tokens(c["text"])) for c in self.chunks]
        self._lengths = [sum(d.values()) for d in self._docs]
        self._avg = (sum(self._lengths) / len(self._lengths)) if self._lengths else 0.0
        df: Counter = Counter()
        for doc in self._docs:
            df.update(doc.keys())
        n = len(self._docs)
        self._idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    @classmethod
    def from_files(cls, files: list[tuple[str, bytes]]) -> "NotesIndex":
        chunks = []
        for name, data in files:
            chunks += chunk_text(read_note_file(name, data), name)
        return cls(chunks)

    def __len__(self) -> int:
        return len(self.chunks)

    def search(self, query: str, k: int = 3, min_score: float = 1.0, min_coverage: float = 0.0) -> list[dict[str, Any]]:
        terms = list(dict.fromkeys(tokens(query)))
        scored = []
        for i, doc in enumerate(self._docs):
            score = 0.0
            if terms and sum(1 for t in terms if t in doc) / len(terms) < min_coverage:
                continue
            for term in terms:
                tf = doc.get(term, 0)
                if not tf:
                    continue
                norm = tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * self._lengths[i] / (self._avg or 1)))
                score += self._idf.get(term, 0.0) * norm
            if score >= min_score:
                scored.append((score, i))
        scored.sort(reverse=True)
        return [{**self.chunks[i], "score": round(s, 2)} for s, i in scored[:k]]

    def key_terms(self, n: int = 8) -> list[str]:
        totals: Counter = Counter()
        for doc in self._docs:
            for term, tf in doc.items():
                totals[term] += tf * self._idf.get(term, 0.0)
        return [t for t, _ in totals.most_common(n)]


def notes_questions(llm: ChatModel, index: NotesIndex, focus: list[str], count: int = 3) -> list[dict[str, Any]]:
    if not len(index) or count <= 0:
        return []
    queries = [f for f in focus if f.strip()] or index.key_terms(4)
    picked: list[dict[str, str]] = []
    for query in queries:
        for hit in index.search(query, k=2, min_score=0.0):
            if hit["text"] not in [p["text"] for p in picked]:
                picked.append(hit)
    picked = picked[:5] or index.chunks[:3]
    payload = {"count": count, "notes": [p["text"] for p in picked]}
    try:
        raw = llm.json(NOTES_SYSTEM, json.dumps(payload), max_tokens=500)
    except Exception:
        return []
    out = []
    for item in raw.get("questions") or []:
        if isinstance(item, dict) and str(item.get("text") or "").strip():
            out.append(
                {
                    "text": str(item["text"]).strip(),
                    "kind": "bank",
                    "source": "notes",
                    "topic": str(item.get("topic") or "notes"),
                    "project": "",
                    "cross_questions": [],
                    "asker": "",
                }
            )
    return out[:count]


def reference_for(index: NotesIndex | None, question: str, k: int = 2) -> list[str]:
    if not index or not len(index):
        return []
    return [hit["text"] for hit in index.search(question, k=k, min_score=0.5, min_coverage=0.5)]
