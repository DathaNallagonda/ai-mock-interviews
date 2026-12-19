# AI Mock Interviews

A voice mock interview coach for Indian placement rounds (TCS, Infosys, Accenture, Wipro, Cognizant). It reads your resume, grills you on your projects, listens to your spoken answers and scores both what you said and how you said it.

All five phases are built: resume agent, voice interview loop, filler-word analysis, webcam body language, a progress store with a coach agent, session controls, panel mode, group discussion, adaptive difficulty, experienced mode, a notes retriever, a question harvester with a review queue, and privacy controls.

## What it does

1. You upload your resume (PDF) and pick a company, round and difficulty.
2. The resume & project agent turns the resume into a profile and writes questions and cross-questions for each project.
3. The question planner opens with "Tell me about yourself", then mixes project deep-dives with questions from a 199-question bank of real Indian IT interviews.
4. Each question is read aloud in Indian English (edge-tts). You answer into your mic.
5. Groq Whisper transcribes the answer and keeps the "um", "basically" and "you know".
6. The fluency analyzer measures fillers per minute, filler clusters, speaking speed and long pauses.
7. The evaluator agent scores the content. The interviewer agent decides to follow up, dig deeper, move on or end.
8. If the webcam is on, MediaPipe tracks posture, eye contact and fidgeting while you answer. Video is analysed live and never saved.
9. Controls during the interview: repeat the question, say "I don't know", skip, a time limit per answer, and a warning when a recording has no speech.
10. The feedback screen shows scores out of 10, a model answer for each question and your worst filler moments, which you can replay.
11. Panel mode puts two or three interviewers in the room, each with their own voice and style: Priya Sharma (HR Manager), Rajesh Iyer (Technical Lead) and Anil Mehta (Delivery Manager). They take turns and cut in on each other's questions, and the marks sheet shows how each panelist rated you.
12. The coach agent reviews the session and plans the next one. If you tick the save option, sessions and weak areas go into a local SQLite file (`storage/mockint.db`) and the next interview targets your weak areas. You can delete your saved data from the setup screen.
13. Group discussion puts you in a GD with three or four AI students: Arjun Reddy (aggressive, for the topic), Kavya Nair (data-driven, against), Rohit Verma (interrupter, middle ground) and Sneha Kulkarni (quiet, balanced). Each seat has its own voice and can run on a different Groq model (`GD_MODELS`). A moderator agent picks who speaks next and leaves gaps for you. Your microphone stays open the whole discussion: start talking at any moment, even over someone else, and they stop mid-sentence (the marks sheet notes who you cut in on and whether it landed). If you stay quiet the group carries on. You can switch this off on the setup screen to record and send each point instead, and at the end you are asked to summarise. You are marked on when you entered, your share of the talking, how well you engaged with others' points, and fluency, with a note on each point you made.
14. Adaptive difficulty starts at Medium, moves up a level after a main question scored 7.5 or more, and down after one scored 4.5 or less. The marks sheet shows the path it took.
15. Experienced mode asks about each job on your resume (what you owned, the numbers behind your highlights) and draws from extra questions on system design, production issues, delivery, notice period and CTC. Easy starter questions are left out, and answers are judged as a working professional's.
16. Upload your own notes (PDF, TXT or Markdown) and some questions come from them. Answers to questions your notes cover are checked against your notes, and the model answer draws on them. Notes are searched with BM25 in memory and never saved.
17. The question bank screen lets you add questions you were asked in real interviews, and run the question harvester. Everything new waits in a review queue; only questions you approve are asked in interviews.
18. Privacy: delete your saved resume analysis, your answer transcripts, or everything about you from the setup screen, and delete a session's recordings from the marks sheet. Video is never saved and recordings never leave the browser tab.

## Setup (Windows)

```powershell
cd ai-mock-interviews
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Open `.env` and paste your free Groq key from https://console.groq.com/keys.

```powershell
streamlit run app.py
```

Allow microphone and camera access when the browser asks. The first camera start downloads two small MediaPipe models (about 10 MB) into `.cache/models`.

## Question harvester

The harvester reads the past week's interview-experience posts, asks the LLM to pull out the questions people were actually asked, drops duplicates of questions already in the bank or queue, and adds the rest to the review queue with a link to the post. It only uses sources that allow it:

- Reddit, through the official API. Reddit now approves API access case by case: request access at https://www.reddit.com/prefs/apps, create a "script" app, and put `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET` and `REDDIT_USER_AGENT` in `.env`. `HARVEST_SUBREDDITS` sets the subreddits.
- RSS or Atom feeds you list in `HARVEST_FEEDS` (comma separated), for sites whose terms allow it.

Run it from the question bank screen, or from a terminal:

```powershell
python -m mockint.harvester
```

To run it every Sunday at 10 AM with Windows Task Scheduler:

```powershell
schtasks /create /tn "Mock interview harvester" /sc weekly /d SUN /st 10:00 /tr "\"D:\MOCK INTERVIEW SYSTEM\.venv\Scripts\python.exe\" -m mockint.harvester"
```

Set the task's "Start in" folder to `D:\MOCK INTERVIEW SYSTEM` in Task Scheduler so it finds `.env`.

## Tests

```powershell
pytest
```

## Layout

| Path | What it is |
| --- | --- |
| `app.py` | Streamlit app: setup, interview and feedback screens |
| `mockint/resume.py` | PDF text extraction, resume & project agent, intro benchmark |
| `mockint/question_bank.py` | Loads and filters `data/question_bank.json` |
| `mockint/planner.py` | Orders the interview: intro, projects, bank questions |
| `mockint/speech.py` | edge-tts voice and Groq Whisper transcription |
| `mockint/fluency.py` | Fillers per minute, clusters, pace, pauses |
| `mockint/agents.py` | Evaluator and interviewer agents |
| `mockint/graph.py` | LangGraph loop for one answer turn |
| `mockint/scoring.py` | Rubric score per answer and per session |
| `mockint/body.py` | Posture, eye contact and fidgeting from landmarks |
| `mockint/camera.py` | MediaPipe pose and face landmarkers on webcam frames |
| `mockint/store.py` | SQLite progress store |
| `mockint/coach.py` | Coach agent that plans the next session |
| `mockint/controls.py` | Silence detection and the answer time limit |
| `mockint/panel.py` | Panel personas, panel planner and panel turn-taking agent |
| `mockint/gd.py` | Group discussion seats, moderator agent, contribution judge and GD scoring |
| `mockint/adaptive.py` | Adaptive difficulty: level rules and the question pool |
| `mockint/experienced.py` | Experienced-candidate questions and job deep-dives |
| `mockint/notes.py` | Notes reader, BM25 retriever and questions from notes |
| `mockint/harvester.py` | Question harvester agent (Reddit API and RSS feeds) |
| `mockint/hosting.py` | Sign-in, admin list and TURN settings for the hosted app |
| `mockint/ui.py` | Styles and HTML pieces for the screens |

## Hosting on Streamlit Community Cloud

The hosted app asks everyone to sign in, then to paste their own free Groq key. The key stays in that browser tab and is never saved, so no shared key is ever on the server.

1. On https://share.streamlit.io, sign in with GitHub and click Create app, then Deploy a public app from GitHub.
2. Repository `DathaNallagonda/ai-mock-interviews`, branch `main`, main file `app.py`. Pick a short app URL.
3. Open Advanced settings, choose Python 3.12, and paste your secrets (see `.streamlit/secrets.toml.example`):

```toml
HOSTED = true
ADMIN_USERS = ["datha"]
CLOUDFLARE_TURN_KEY_ID = "..."
CLOUDFLARE_TURN_KEY_API_TOKEN = "..."

[users]
datha = "a-long-password"
```

4. Click Deploy. The first build takes several minutes because MediaPipe is large. `packages.txt` installs the system libraries MediaPipe needs.

`[users]` lists who can sign in, as username = password. Only `ADMIN_USERS` see the question bank screen. Each person sees only their own saved progress.

The webcam and the open microphone in group discussion use WebRTC, which needs a TURN relay on most networks. Create a free TURN key in the Cloudflare dashboard under Realtime, TURN Server, and put its key ID and API token in the secrets. Twilio works too, with `TWILIO_ACCOUNT_SID` and `TWILIO_AUTH_TOKEN`. Without a TURN key the camera may not connect; the record-and-send answer flow still works.

Community Cloud wipes the app's disk when it restarts or sleeps, so saved progress on the hosted app is not permanent.

## Settings

`.env` can override `LLM_MODEL` (default `openai/gpt-oss-120b`; Groq retired the Llama 3.x models in August 2026, and the app falls back to `openai/gpt-oss-120b` if a configured model is gone), `STT_MODEL` (default `whisper-large-v3`) and `TTS_VOICE` (default `en-IN-NeerjaNeural`; `en-IN-PrabhatNeural` is the male voice) `GD_MODELS` (comma-separated Groq models, one per GD seat in turn), and the harvester settings above. Filler words and thresholds are in `mockint/config.py`.

## Next

- First live run with Groq, edge-tts and the webcam on a real laptop, then tune the filler and body-language thresholds on real recordings.
- Compare Groq Whisper with Sarvam AI on Indian-accented recordings.
