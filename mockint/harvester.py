import argparse
import difflib
import json
import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Any, Callable

from mockint.llm import ChatModel
from mockint.question_bank import DIFFICULTIES, ROUNDS, BankQuestion
from mockint.store import Store, text_key

USER_AGENT = "ai-mock-interviews-harvester/1.0"
COMPANIES = ["TCS", "Infosys", "Wipro", "Accenture", "Cognizant", "Capgemini", "HCL", "Tech Mahindra", "Deloitte"]
DEFAULT_SUBREDDITS = ["developersIndia", "cscareerquestionsIN"]
DEFAULT_QUERY = '"interview experience" OR "interview questions"'

EXTRACT_SYSTEM = """You pull interview questions out of posts where people describe Indian placement and job interviews.
Return strict JSON: {"questions": [{"question": the question as the interviewer asked it, one sentence,
"company": company name or "Any", "round": "HR", "Technical" or "Managerial",
"topic": short lowercase topic such as "sql", "oop", "java", "behavioural", "project",
"difficulty": "Easy", "Medium" or "Hard", "role": "Fresher" or "Experienced"}]}
Include only questions the post says were actually asked. Leave out aptitude test items, coding problem statements longer than two sentences, and anything about salary of the poster.
Return {"questions": []} if the post has none."""


@dataclass
class Post:
    title: str
    body: str
    url: str


Fetch = Callable[..., Any]


def _client():
    import httpx

    return httpx.Client(headers={"User-Agent": os.getenv("REDDIT_USER_AGENT", USER_AGENT)}, timeout=20, follow_redirects=True)


def reddit_posts(
    client_id: str,
    client_secret: str,
    subreddits: list[str],
    query: str = DEFAULT_QUERY,
    limit: int = 25,
    client=None,
) -> list[Post]:
    client = client or _client()
    token = client.post(
        "https://www.reddit.com/api/v1/access_token",
        data={"grant_type": "client_credentials"},
        auth=(client_id, client_secret),
    ).json()["access_token"]
    headers = {"Authorization": f"bearer {token}"}
    posts = []
    for sub in subreddits:
        data = client.get(
            f"https://oauth.reddit.com/r/{sub}/search",
            params={"q": query, "restrict_sr": 1, "sort": "new", "t": "week", "limit": limit},
            headers=headers,
        ).json()
        for child in data.get("data", {}).get("children", []):
            item = child.get("data", {})
            posts.append(
                Post(
                    title=str(item.get("title") or ""),
                    body=str(item.get("selftext") or ""),
                    url="https://www.reddit.com" + str(item.get("permalink") or ""),
                )
            )
    return posts


def _strip_html(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text or "")).strip()


def parse_feed(xml_text: str) -> list[Post]:
    root = ET.fromstring(xml_text)
    posts = []
    for item in root.iter():
        tag = item.tag.split("}")[-1]
        if tag not in {"item", "entry"}:
            continue
        fields: dict[str, str] = {}
        for child in item:
            name = child.tag.split("}")[-1]
            if name == "link" and child.get("href"):
                fields.setdefault("link", child.get("href", ""))
            elif child.text:
                fields.setdefault(name, child.text)
        body = fields.get("description") or fields.get("content") or fields.get("summary") or ""
        posts.append(Post(title=fields.get("title", ""), body=_strip_html(body), url=fields.get("link", "")))
    return posts


def feed_posts(urls: list[str], client=None) -> list[Post]:
    client = client or _client()
    posts = []
    for url in urls:
        try:
            posts += parse_feed(client.get(url).text)
        except Exception:
            continue
    return posts


def _clean(item: dict[str, Any], url: str) -> dict[str, str] | None:
    text = str(item.get("question") or "").strip()
    if len(text.split()) < 4 or len(text) > 300:
        return None
    company = str(item.get("company") or "Any").strip()
    match = next((c for c in COMPANIES if c.lower() == company.lower()), None)
    round_name = str(item.get("round") or "Technical").strip().title()
    difficulty = str(item.get("difficulty") or "Medium").strip().capitalize()
    role = "Experienced" if str(item.get("role") or "").lower().startswith("exp") else "Fresher"
    return {
        "text": text,
        "company": match or ("Any" if company.lower() in {"", "any", "unknown"} else company),
        "round_name": round_name if round_name in ROUNDS else "Technical",
        "topic": str(item.get("topic") or "").lower()[:40],
        "difficulty": difficulty if difficulty in DIFFICULTIES else "Medium",
        "role": role,
        "source_url": url,
    }


def extract_questions(llm: ChatModel, post: Post) -> list[dict[str, str]]:
    text = f"{post.title}\n\n{post.body}"[:6000]
    if len(text.split()) < 20:
        return []
    try:
        raw = llm.json(EXTRACT_SYSTEM, text, max_tokens=900)
    except Exception:
        return []
    return [q for q in (_clean(i, post.url) for i in raw.get("questions") or [] if isinstance(i, dict)) if q]


def is_duplicate(text: str, known: list[str], threshold: float = 0.85) -> bool:
    key = text_key(text)
    for other in known:
        if key == other or difflib.SequenceMatcher(None, key, other).ratio() >= threshold:
            return True
    return False


def harvest(llm: ChatModel, store: Store, bank: list[BankQuestion], posts: list[Post]) -> dict[str, int]:
    known = [text_key(q.text) for q in bank] + [q["text_key"] for q in store.questions()]
    found = queued = 0
    for post in posts:
        for item in extract_questions(llm, post):
            found += 1
            if is_duplicate(item["text"], known):
                continue
            if store.add_question(source="harvested", **item):
                known.append(text_key(item["text"]))
                queued += 1
    return {"posts": len(posts), "found": found, "queued": queued}


def collect_posts() -> tuple[list[Post], list[str]]:
    notes = []
    posts: list[Post] = []
    client_id = os.getenv("REDDIT_CLIENT_ID", "")
    secret = os.getenv("REDDIT_CLIENT_SECRET", "")
    subs = [s.strip() for s in os.getenv("HARVEST_SUBREDDITS", ",".join(DEFAULT_SUBREDDITS)).split(",") if s.strip()]
    if client_id and secret:
        try:
            posts += reddit_posts(client_id, secret, subs)
        except Exception as exc:
            notes.append(f"Reddit failed: {type(exc).__name__}")
    else:
        notes.append("Reddit skipped: add REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET to .env")
    feeds = [u.strip() for u in os.getenv("HARVEST_FEEDS", "").split(",") if u.strip()]
    if feeds:
        posts += feed_posts(feeds)
    else:
        notes.append("Feeds skipped: add HARVEST_FEEDS to .env")
    return posts, notes


def run() -> dict[str, Any]:
    from mockint.config import get_settings
    from mockint.llm import GroqChat
    from mockint.question_bank import load_bank

    posts, notes = collect_posts()
    result = harvest(GroqChat(get_settings()), Store(), load_bank(), posts) if posts else {"posts": 0, "found": 0, "queued": 0}
    return {**result, "notes": notes}


def main() -> None:
    argparse.ArgumentParser(description="Collect new interview questions into the review queue.").parse_args()
    print(json.dumps(run(), indent=2))


if __name__ == "__main__":
    main()
