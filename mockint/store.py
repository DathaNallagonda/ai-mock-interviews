import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mockint.config import CACHE_DIR, ROOT
from mockint.question_bank import BankQuestion

DEFAULT_DB = ROOT / "storage" / "mockint.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    mode TEXT NOT NULL DEFAULT 'Fresher',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS resumes (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    file_path TEXT,
    profile_json TEXT NOT NULL,
    intro_benchmark_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    format TEXT NOT NULL,
    company TEXT NOT NULL,
    round TEXT NOT NULL,
    difficulty TEXT NOT NULL,
    started_at TEXT NOT NULL,
    overall_score REAL,
    scores_json TEXT,
    coach_json TEXT
);
CREATE TABLE IF NOT EXISTS answers (
    id INTEGER PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    question_text TEXT NOT NULL,
    question_kind TEXT,
    topic TEXT,
    transcript TEXT,
    audio_path TEXT,
    video_path TEXT,
    evaluator_json TEXT,
    fluency_json TEXT,
    body_json TEXT,
    score REAL
);
CREATE TABLE IF NOT EXISTS weak_areas (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    topic TEXT NOT NULL,
    severity INTEGER NOT NULL,
    note TEXT,
    last_seen_session_id INTEGER REFERENCES sessions(id) ON DELETE SET NULL,
    UNIQUE (user_id, topic)
);
CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY,
    company TEXT NOT NULL,
    round TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'Fresher',
    difficulty TEXT NOT NULL DEFAULT 'Medium',
    topic TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL,
    text_key TEXT NOT NULL UNIQUE,
    source TEXT NOT NULL,
    source_url TEXT NOT NULL DEFAULT '',
    review_status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL
);
"""

QUESTION_SOURCES = {"harvested", "user-submitted", "generated", "handpicked"}
REVIEW_STATUSES = {"pending", "approved", "rejected"}


def text_key(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path | str = DEFAULT_DB):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)

    def user(self, name: str, mode: str = "Fresher") -> int:
        key = " ".join(name.split()).title() or "Candidate"
        row = self.db.execute("SELECT id FROM users WHERE name = ?", (key,)).fetchone()
        if row:
            self.db.execute("UPDATE users SET mode = ? WHERE id = ?", (mode, row["id"]))
            self.db.commit()
            return row["id"]
        cur = self.db.execute("INSERT INTO users (name, mode, created_at) VALUES (?, ?, ?)", (key, mode, _now()))
        self.db.commit()
        return cur.lastrowid

    def users(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.db.execute("SELECT * FROM users ORDER BY name")]

    def save_resume(self, user_id: int, profile: dict[str, Any], benchmark: dict[str, Any]) -> int:
        cur = self.db.execute(
            "INSERT INTO resumes (user_id, file_path, profile_json, intro_benchmark_json, created_at) VALUES (?, NULL, ?, ?, ?)",
            (user_id, json.dumps(profile), json.dumps(benchmark), _now()),
        )
        self.db.commit()
        return cur.lastrowid

    def save_session(
        self,
        user_id: int,
        config: dict[str, Any],
        turns: list[dict[str, Any]],
        totals: dict[str, Any],
        coach: dict[str, Any] | None = None,
    ) -> int:
        cur = self.db.execute(
            "INSERT INTO sessions (user_id, format, company, round, difficulty, started_at, overall_score, scores_json, coach_json)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                user_id,
                config.get("format", "1-on-1"),
                config["company"],
                config["round"],
                config["difficulty"],
                config.get("started_at") or _now(),
                totals.get("overall"),
                json.dumps(totals),
                json.dumps(coach) if coach else None,
            ),
        )
        session_id = cur.lastrowid
        for turn in turns:
            self.db.execute(
                "INSERT INTO answers (session_id, question_text, question_kind, topic, transcript, evaluator_json, fluency_json, body_json, score)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    session_id,
                    turn["question"]["text"],
                    turn["question"].get("kind"),
                    turn["question"].get("topic"),
                    turn.get("transcript"),
                    json.dumps(turn.get("evaluation")),
                    json.dumps(turn.get("fluency")),
                    json.dumps(turn.get("body")),
                    turn["score"]["overall"],
                ),
            )
        self.db.commit()
        if coach:
            self.apply_coach(user_id, session_id, coach)
        return session_id

    def apply_coach(self, user_id: int, session_id: int, coach: dict[str, Any]) -> None:
        for area in coach.get("weak_areas", []):
            self.db.execute(
                "INSERT INTO weak_areas (user_id, topic, severity, note, last_seen_session_id) VALUES (?, ?, ?, ?, ?)"
                " ON CONFLICT (user_id, topic) DO UPDATE SET severity = excluded.severity, note = excluded.note,"
                " last_seen_session_id = excluded.last_seen_session_id",
                (user_id, area["topic"].lower(), int(area["severity"]), area.get("note", ""), session_id),
            )
        for topic in coach.get("improved", []):
            self.db.execute(
                "UPDATE weak_areas SET severity = MAX(severity - 1, 0) WHERE user_id = ? AND topic = ?",
                (user_id, topic.lower()),
            )
        self.db.execute("DELETE FROM weak_areas WHERE user_id = ? AND severity <= 0", (user_id,))
        self.db.commit()

    def weak_areas(self, user_id: int) -> list[dict[str, Any]]:
        rows = self.db.execute(
            "SELECT topic, severity, note FROM weak_areas WHERE user_id = ? ORDER BY severity DESC, topic", (user_id,)
        )
        return [dict(r) for r in rows]

    def history(self, user_id: int, limit: int = 10) -> list[dict[str, Any]]:
        rows = self.db.execute(
            "SELECT id, company, round, difficulty, started_at, overall_score, scores_json, coach_json"
            " FROM sessions WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        )
        out = []
        for r in rows:
            item = dict(r)
            item["scores"] = json.loads(item.pop("scores_json") or "{}")
            item["coach"] = json.loads(item.pop("coach_json") or "null")
            out.append(item)
        return out

    def latest_coach_plan(self, user_id: int) -> dict[str, Any] | None:
        row = self.db.execute(
            "SELECT coach_json FROM sessions WHERE user_id = ? AND coach_json IS NOT NULL ORDER BY id DESC LIMIT 1",
            (user_id,),
        ).fetchone()
        return json.loads(row["coach_json"]) if row else None

    def delete_user_data(self, user_id: int) -> None:
        self.db.execute("DELETE FROM users WHERE id = ?", (user_id,))
        self.db.commit()

    def delete_resumes(self, user_id: int) -> int:
        cur = self.db.execute("DELETE FROM resumes WHERE user_id = ?", (user_id,))
        self.db.commit()
        clear_resume_cache()
        return cur.rowcount

    def delete_answers(self, user_id: int) -> int:
        cur = self.db.execute(
            "UPDATE answers SET transcript = NULL, audio_path = NULL, video_path = NULL"
            " WHERE session_id IN (SELECT id FROM sessions WHERE user_id = ?)",
            (user_id,),
        )
        self.db.commit()
        return cur.rowcount

    def saved_counts(self, user_id: int) -> dict[str, int]:
        one = lambda sql: self.db.execute(sql, (user_id,)).fetchone()[0]
        return {
            "resumes": one("SELECT COUNT(*) FROM resumes WHERE user_id = ?"),
            "sessions": one("SELECT COUNT(*) FROM sessions WHERE user_id = ?"),
            "transcripts": one(
                "SELECT COUNT(*) FROM answers WHERE transcript IS NOT NULL AND transcript != ''"
                " AND session_id IN (SELECT id FROM sessions WHERE user_id = ?)"
            ),
        }

    def add_question(
        self,
        text: str,
        company: str = "Any",
        round_name: str = "Technical",
        topic: str = "",
        difficulty: str = "Medium",
        source: str = "user-submitted",
        source_url: str = "",
        role: str = "Fresher",
        status: str = "pending",
    ) -> int | None:
        key = text_key(text)
        if not key or source not in QUESTION_SOURCES or status not in REVIEW_STATUSES:
            return None
        cur = self.db.execute(
            "INSERT OR IGNORE INTO questions (company, round, role, difficulty, topic, text, text_key, source, source_url,"
            " review_status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (company or "Any", round_name, role, difficulty.capitalize(), topic.lower(), text.strip(), key, source, source_url, status, _now()),
        )
        self.db.commit()
        return cur.lastrowid if cur.rowcount else None

    def questions(self, status: str | None = None) -> list[dict[str, Any]]:
        if status:
            rows = self.db.execute("SELECT * FROM questions WHERE review_status = ? ORDER BY id", (status,))
        else:
            rows = self.db.execute("SELECT * FROM questions ORDER BY id")
        return [dict(r) for r in rows]

    def review_question(self, question_id: int, status: str, **changes: str) -> None:
        if status not in REVIEW_STATUSES:
            raise ValueError(status)
        allowed = {k: v for k, v in changes.items() if k in {"company", "round", "difficulty", "topic", "text"} and v}
        if "text" in allowed:
            allowed["text_key"] = text_key(allowed["text"])
        sets = ", ".join([f"{k} = ?" for k in allowed] + ["review_status = ?"])
        self.db.execute(f"UPDATE questions SET {sets} WHERE id = ?", (*allowed.values(), status, question_id))
        self.db.commit()

    def approved_bank(self) -> list[BankQuestion]:
        return [
            BankQuestion(
                company=r["company"],
                round=r["round"],
                role=r["role"],
                difficulty=r["difficulty"],
                topic=r["topic"],
                text=r["text"],
                source=r["source"],
                source_url=r["source_url"],
                id=100000 + r["id"],
            )
            for r in self.questions("approved")
        ]


def clear_resume_cache() -> int:
    removed = 0
    for path in CACHE_DIR.glob("resume_*.json"):
        path.unlink(missing_ok=True)
        removed += 1
    return removed
