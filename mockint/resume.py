import hashlib
import io
import json
from typing import Any

import pdfplumber

from mockint.config import CACHE_DIR
from mockint.llm import ChatModel

RESUME_SYSTEM = """You are the resume and project agent for an Indian placement mock interview coach.
Read every line of the resume and return strict JSON with these keys:
name: string
summary: one sentence about the candidate
education: list of strings, e.g. "B.Tech CSE, XYZ College, 2026, CGPA 8.4"
skills: list of strings
experience: list of {title, company, duration, highlights: list of strings}
projects: list of {name, stack: list of strings, role, results, questions: list of 2 strings, cross_questions: list of 2 strings}
achievements: list of strings
For each project, questions probe what was built and how. Cross questions challenge choices the way an Indian panel does, for example "Why did you pick MongoDB and not MySQL?" or "What would break first if users grew 10x?".
Use only facts in the resume. Use empty lists when a section is missing."""


def extract_text(pdf_bytes: bytes) -> str:
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        pages = [page.extract_text() or "" for page in pdf.pages]
    return "\n".join(pages).strip()


def _cache_path(text: str):
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    return CACHE_DIR / f"resume_{digest}.json"


def normalize_profile(raw: dict[str, Any]) -> dict[str, Any]:
    profile = {
        "name": str(raw.get("name") or "Candidate"),
        "summary": str(raw.get("summary") or ""),
        "education": [str(x) for x in raw.get("education") or []],
        "skills": [str(x) for x in raw.get("skills") or []],
        "experience": [],
        "projects": [],
        "achievements": [str(x) for x in raw.get("achievements") or []],
    }
    for item in raw.get("experience") or []:
        if isinstance(item, dict):
            profile["experience"].append(
                {
                    "title": str(item.get("title") or ""),
                    "company": str(item.get("company") or ""),
                    "duration": str(item.get("duration") or ""),
                    "highlights": [str(x) for x in item.get("highlights") or []],
                }
            )
    for item in raw.get("projects") or []:
        if isinstance(item, dict) and item.get("name"):
            profile["projects"].append(
                {
                    "name": str(item["name"]),
                    "stack": [str(x) for x in item.get("stack") or []],
                    "role": str(item.get("role") or ""),
                    "results": str(item.get("results") or ""),
                    "questions": [str(x) for x in item.get("questions") or []],
                    "cross_questions": [str(x) for x in item.get("cross_questions") or []],
                }
            )
    return profile


def analyze_resume(text: str, llm: ChatModel, use_cache: bool = True) -> dict[str, Any]:
    path = _cache_path(text)
    if use_cache and path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    raw = llm.json(RESUME_SYSTEM, f"Resume:\n{text[:12000]}", max_tokens=2500)
    profile = normalize_profile(raw)
    if use_cache:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(profile, indent=2), encoding="utf-8")
    return profile


def intro_benchmark(profile: dict[str, Any]) -> dict[str, Any]:
    points = []
    if profile["education"]:
        points.append(f"Education: {profile['education'][0]}")
    for exp in profile["experience"][:1]:
        label = " at ".join(x for x in [exp["title"], exp["company"]] if x)
        points.append(f"Experience: {label}")
    ranked = sorted(profile["projects"], key=lambda p: (bool(p["results"]), len(p["stack"])), reverse=True)
    for project in ranked[:2]:
        detail = project["results"] or ", ".join(project["stack"][:3])
        points.append(f"Project: {project['name']}" + (f" ({detail})" if detail else ""))
    if profile["skills"]:
        points.append("Core skills: " + ", ".join(profile["skills"][:5]))
    if profile["achievements"]:
        points.append(f"Achievement: {profile['achievements'][0]}")
    points.append("Close with why this role and company")
    return {"points": points, "target_seconds": [60, 120]}
