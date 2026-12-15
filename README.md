# AI Mock Interviews

A voice mock interview coach for Indian placement rounds (TCS, Infosys, Accenture, Wipro, Cognizant). It reads your resume, grills you on your projects, listens to your spoken answers and scores both what you said and how you said it.

Phases 1 to 4 are built: resume agent, voice interview loop, filler-word analysis, webcam body language, a progress store with a coach agent, session controls, panel mode and group discussion.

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
13. Group discussion puts you in a GD with three or four AI students: Arjun Reddy (aggressive, for the topic), Kavya Nair (data-driven, against), Rohit Verma (interrupter, middle ground) and Sneha Kulkarni (quiet, balanced). Each seat has its own voice and can run on a different Groq model (`GD_MODELS`). A moderator agent picks who speaks next and leaves gaps for you. You can jump in with a point at any time or let the group go on, and at the end you are asked to summarise. You are marked on when you entered, your share of the talking, how well you engaged with others' points, and fluency, with a note on each point you made.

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
| `mockint/ui.py` | Styles and HTML pieces for the screens |

## Settings

`.env` can override `LLM_MODEL` (default `llama-3.3-70b-versatile`), `STT_MODEL` (default `whisper-large-v3`) and `TTS_VOICE` (default `en-IN-NeerjaNeural`; `en-IN-PrabhatNeural` is the male voice) and `GD_MODELS` (comma-separated Groq models, one per GD seat in turn). Filler words and thresholds are in `mockint/config.py`.

## Roadmap

- Phase 5: question harvester, experienced mode, notes retriever, adaptive difficulty, privacy controls
