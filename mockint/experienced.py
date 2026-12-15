from typing import Any

from mockint.question_bank import BankQuestion

EXPERIENCED_BANK = [
    ("HR", "career", "Medium", "Why do you want to leave your current company?"),
    ("HR", "logistics", "Easy", "What is your notice period, and can it be bought out or negotiated?"),
    ("HR", "logistics", "Medium", "What is your current CTC, and what are you expecting? How did you arrive at that number?"),
    ("HR", "career", "Medium", "Where do you see your career in the next three years, and how does this role fit in?"),
    ("HR", "behavioural", "Medium", "Tell me about a time you disagreed with your manager. What did you do?"),
    ("HR", "behavioural", "Hard", "Tell me about a mistake you made at work that reached production or a client. What happened next?"),
    ("Managerial", "leadership", "Medium", "Have you mentored or led anyone? How did you help them grow?"),
    ("Managerial", "delivery", "Hard", "A client wants a feature in one week that your team estimated at three. What do you do?"),
    ("Managerial", "delivery", "Medium", "How do you estimate a task, and what do you do when your estimate turns out wrong?"),
    ("Managerial", "teamwork", "Medium", "How do you handle a teammate who keeps missing deadlines?"),
    ("Managerial", "stakeholders", "Hard", "Tell me about a time you had to say no to a stakeholder. How did you put it?"),
    ("Technical", "production", "Hard", "Tell me about the hardest production issue you debugged. How did you find the root cause?"),
    ("Technical", "system design", "Hard", "Design a URL shortener that handles a million requests a day. Walk me through the main parts."),
    ("Technical", "system design", "Hard", "How would you design a notification service that sends SMS, email and push messages reliably?"),
    ("Technical", "system design", "Medium", "How would you add caching to a slow API? What would you cache, and how would you keep it fresh?"),
    ("Technical", "databases", "Medium", "How do you find and fix a slow SQL query in production?"),
    ("Technical", "databases", "Hard", "When would you pick a NoSQL database over a relational one in a real project? Give an example from your work."),
    ("Technical", "code quality", "Medium", "What does a good code review look like to you? What do you look for first?"),
    ("Technical", "testing", "Medium", "How is testing done in your current team, and what would you improve?"),
    ("Technical", "devops", "Medium", "Walk me through how your code goes from a commit to production at your current company."),
    ("Technical", "architecture", "Hard", "Monolith or microservices: which does your current project use, and would you change it?"),
    ("Technical", "security", "Medium", "How do you store passwords and API keys safely in an application?"),
]


def experienced_bank() -> list[BankQuestion]:
    return [
        BankQuestion(company="Any", round=r, role="Experienced", difficulty=d, topic=t, text=q, source="handpicked", id=9000 + i)
        for i, (r, t, d, q) in enumerate(EXPERIENCED_BANK, start=1)
    ]


def bank_for_mode(bank: list[BankQuestion], mode: str) -> list[BankQuestion]:
    if mode != "Experienced":
        return [q for q in bank if q.role != "Experienced"]
    harder = [q for q in bank if q.difficulty != "Easy" and q.role != "Experienced"]
    return experienced_bank() + [q for q in bank if q.role == "Experienced"] + harder


def experience_questions(profile: dict[str, Any], limit: int = 2) -> list[dict[str, Any]]:
    out = []
    for job in profile.get("experience", [])[:limit]:
        title = job.get("title") or "your role"
        company = job.get("company") or "your last company"
        cross = [
            f"You mentioned: {h.rstrip('.')}. What exactly was your part in it, and how did you measure the result?"
            for h in job.get("highlights", [])[:2]
        ]
        cross.append(f"What would your manager at {company} say is your biggest area to improve?")
        out.append(
            {
                "text": f"Walk me through your work as {title} at {company}. What did you own end to end?",
                "kind": "project",
                "source": "resume",
                "topic": "work experience",
                "project": f"{title} at {company}",
                "cross_questions": cross,
                "asker": "",
            }
        )
    return out
