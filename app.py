import html
from datetime import datetime, timezone

import numpy as np
import streamlit as st

from mockint import body as body_mod
from mockint import fluency as fluency_mod
from mockint import ui
from mockint.coach import focus_from_history, review_session
from mockint.config import get_settings
from mockint.controls import check_answer, format_seconds
from mockint import adaptive
from mockint import hosting
from mockint.experienced import bank_for_mode
from mockint.livemic import LiveMic, decode_to_pcm
from mockint.notes import NotesIndex, notes_questions
from mockint.store import clear_resume_cache
from mockint.gd import (
    CANDIDATE,
    MODERATOR_VOICE,
    cut_off,
    drop_unheard,
    interruptions,
    TOPICS as GD_TOPICS,
    build_gd_graph,
    coach_turns,
    continue_turn,
    default_seats,
    discussion_turns,
    pick_topic,
    review,
    score_gd,
    speak_turn,
    start_gd,
    talk_share,
)
from mockint.graph import build_graph, start_state, submit_answer
from groq import AuthenticationError, Groq, GroqError

from mockint.llm import GroqChat
from mockint.panel import default_panel, find_panelist, plan_panel, scores_by_panelist
from mockint.planner import plan_questions
from mockint.question_bank import DIFFICULTIES, ROUNDS, companies, load_bank
from mockint.resume import analyze_resume, extract_text, intro_benchmark
from mockint.scoring import session_score
from mockint.speech import speak, transcribe
from mockint.store import Store

st.set_page_config(page_title="AI Mock Interviews", page_icon="🎙️", layout="wide")

secrets = hosting.load_secrets()
hosting.export_to_env(secrets)
HOSTED = hosting.is_hosted(secrets)
settings = get_settings()
ss = st.session_state
ss.setdefault("stage", "setup")
st.markdown(ui.CSS, unsafe_allow_html=True)
if HOSTED:
    settings.groq_api_key = ss.get("groq_key", "")

KEEP_ON_RESET = {"tracker", "login", "groq_key"}

MODERATOR_PICKS = "Let the moderator pick"
GD_LENGTHS = {"Short, about 8 points": 8, "Standard, about 12 points": 12, "Long, about 16 points": 16}
TIME_LIMITS = {"No limit": 0, "1 minute": 60, "1.5 minutes": 90, "2 minutes": 120, "3 minutes": 180}


@st.cache_data
def bank_cached():
    return load_bank()


@st.cache_resource
def get_store():
    return Store()


def reset():
    for key in list(ss.keys()):
        if key not in KEEP_ON_RESET:
            del ss[key]
    ss.stage = "setup"


def get_llm():
    if "llm" not in ss:
        ss.llm = GroqChat(settings)
    return ss.llm


def get_tracker():
    if "tracker" not in ss:
        from mockint.camera import BodyTracker

        with st.spinner("Loading the body-language models. The first time takes about a minute..."):
            ss.tracker = BodyTracker()
    return ss.tracker


def login_screen():
    st.title("AI Mock Interviews")
    users = hosting.accounts(secrets)
    if not users:
        st.error("Sign-in is not set up yet. The app owner needs to add a [users] table to the app's secrets.")
        st.stop()
    with st.form("login_form"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign in", type="primary")
    if submitted:
        name = hosting.check_login(username, password, users)
        if name:
            ss.login = name
            st.rerun()
        st.error("That username and password don't match.")
    st.stop()


def verify_groq_key(key):
    try:
        Groq(api_key=key).models.list()
    except AuthenticationError:
        return "Groq didn't accept that key. Copy it again from console.groq.com/keys."
    except GroqError:
        return "Couldn't reach Groq to check the key. Try again in a moment."
    return None


def forget_llms():
    for key in ("llm", "seat_llms"):
        ss.pop(key, None)


def account_sidebar():
    with st.sidebar:
        st.markdown(f"Signed in as **{html.escape(ss.login)}**")
        if ss.get("groq_key"):
            st.caption("Your Groq key is set for this browser tab only. It is never saved.")
            if st.button("Change my Groq key"):
                ss.pop("groq_key")
                forget_llms()
                st.rerun()
        if st.button("Sign out"):
            ss.clear()
            st.rerun()


def groq_key_screen():
    st.title("Add your Groq key")
    st.markdown(
        '<p class="mi-lede">Each person uses their own free Groq key. It stays in this browser tab while you '
        "practise and is never saved. Get one at console.groq.com/keys.</p>",
        unsafe_allow_html=True,
    )
    with st.form("groq_key_form"):
        key = st.text_input("Groq API key", type="password", placeholder="gsk_...")
        submitted = st.form_submit_button("Use this key", type="primary")
    if submitted:
        key = key.strip()
        error = None if hosting.looks_like_groq_key(key) else "Groq keys start with gsk_. Paste the whole key."
        if not error:
            with st.spinner("Checking the key with Groq..."):
                error = verify_groq_key(key)
        if error:
            st.error(error)
        else:
            ss.groq_key = key
            forget_llms()
            st.rerun()
    st.stop()


def candidate_key(name):
    return ss.login if HOSTED else name


def memo_rows(scores):
    rows = [
        ("Technical accuracy", scores["technical_accuracy"]),
        ("Communication", scores["communication"]),
        ("Structure", scores["structure"]),
        ("Fluency and fillers", scores["fluency"]),
    ]
    if scores.get("body_language") is not None:
        rows.append(("Body language", scores["body_language"]))
    return rows


def progress_section(store):
    users = store.users()
    if HOSTED:
        users = [u for u in users if u["name"] == " ".join(ss.login.split()).title()]
    if not users:
        return
    with st.expander("Your progress so far"):
        names = [u["name"] for u in users]
        name = st.selectbox("Candidate", names, key="progress_user")
        user_id = next(u["id"] for u in users if u["name"] == name)
        history = store.history(user_id)
        if history:
            st.markdown(
                ui.history_table(
                    [
                        (h["started_at"][:10], f"{h['company']} {h['round']}", h["overall_score"])
                        for h in history
                    ]
                ),
                unsafe_allow_html=True,
            )
        weak = store.weak_areas(user_id)
        if weak:
            st.markdown("**Weak areas the coach is tracking.** " + ", ".join(w["topic"] for w in weak))
        plan = store.latest_coach_plan(user_id)
        if plan and plan.get("plan"):
            st.markdown(f"**Next session.** {plan['plan']}")
        counts = store.saved_counts(user_id)
        st.markdown(
            f'<p class="mi-note">Saved {"on the server" if HOSTED else "on this computer"}: {counts["resumes"]} resume analysis'
            f'{"" if counts["resumes"] == 1 else "es"}, {counts["sessions"]} session'
            f'{"" if counts["sessions"] == 1 else "s"}, {counts["transcripts"]} answer transcript'
            f'{"" if counts["transcripts"] == 1 else "s"}. Recordings and video are never saved.</p>',
            unsafe_allow_html=True,
        )
        resume_col, answers_col, all_col = st.columns(3)
        if resume_col.button("Delete my resume", key="delete_resume", disabled=not counts["resumes"]):
            store.delete_resumes(user_id)
            ss.privacy_notice = "Deleted your saved resume analysis."
            st.rerun()
        if answers_col.button("Delete my answer transcripts", key="delete_answers", disabled=not counts["transcripts"]):
            store.delete_answers(user_id)
            ss.privacy_notice = "Deleted your answer transcripts. Your scores and weak areas are kept."
            st.rerun()
        if all_col.button("Delete everything about me", key="delete_user"):
            store.delete_user_data(user_id)
            clear_resume_cache()
            ss.privacy_notice = f"Deleted everything saved for {name}."
            st.rerun()


def setup_screen():
    st.title("Practise your placement interview out loud")
    st.markdown(
        '<p class="mi-lede">Upload your resume and pick a company. You get a spoken interview that '
        "asks about your own projects, then a marks sheet with your filler words highlighted.</p>",
        unsafe_allow_html=True,
    )
    if not settings.groq_api_key and not HOSTED:
        st.error("Add your Groq key to start. Copy .env.example to .env, then paste the key from console.groq.com/keys.")
        return
    store = get_store()
    if ss.get("privacy_notice"):
        st.success(ss.pop("privacy_notice"))
    progress_section(store)
    if (not HOSTED or ss.login in hosting.admins(secrets)) and st.button("Question bank: add questions and review new ones"):
        ss.stage = "bank"
        st.rerun()
    left, right = st.columns(2)
    with left:
        resume_file = st.file_uploader("Upload your resume (PDF)", type=["pdf"])
        mode = st.radio(
            "Mode",
            ["Fresher", "Experienced"],
            horizontal=True,
            help="Experienced mode asks about your jobs, system design, production issues and notice period.",
        )
        bank = bank_for_mode(bank_cached() + store.approved_bank(), mode)
        interview_format = st.radio("Format", ["1-on-1", "Panel", "Group discussion"])
        company = st.selectbox("Target company", companies(bank))
        if interview_format == "Group discussion":
            round_name = "Group discussion"
            panel_size = 0
        elif interview_format == "Panel":
            panel_size = st.radio(
                "Panel",
                [2, 3],
                format_func=lambda n: "HR and Technical" if n == 2 else "HR, Technical and Managerial",
                horizontal=True,
            )
            round_name = "Panel"
        else:
            panel_size = 0
            round_name = st.selectbox("Round", ROUNDS, index=1)
    if interview_format == "Group discussion":
        with right:
            gd_setup(store, resume_file, company, mode)
        return
    with right:
        difficulty = st.selectbox(
            "Difficulty",
            [*DIFFICULTIES, "Adaptive"],
            index=3,
            help="Adaptive starts at Medium, moves up after a strong answer and down after a weak one.",
        )
        total = st.slider("Number of main questions", 3, 10, settings.max_main_questions)
        limit_label = st.selectbox("Time limit per answer", list(TIME_LIMITS), index=3)
        topics = st.text_input("Topics to practise (comma separated)", placeholder="SQL, OOP, Java")
        weak = st.text_input("Known weak areas (comma separated)", placeholder="DBMS, system design")
        note_files = st.file_uploader(
            "Your own notes (optional)",
            type=["pdf", "txt", "md"],
            accept_multiple_files=True,
            help="Some questions come from your notes, and answers are checked against them. Notes stay in this tab only.",
        )
        camera = st.checkbox("Use my webcam to check posture and eye contact", value=True)
        consent = st.checkbox("Save my resume analysis, scores and weak areas on this computer")
        st.caption(
            "Video is analysed live and never saved. Recordings stay in this browser tab. "
            "Answers are sent to Groq only to transcribe and score them."
        )
    ready = resume_file is not None
    if st.button("Start interview", type="primary", disabled=not ready):
        with st.spinner("Reading your resume and planning your questions..."):
            text = extract_text(resume_file.getvalue())
            if not text:
                st.error("No text found in that PDF. Try a text-based resume, not a scanned image.")
                return
            profile = {**analyze_resume(text, get_llm(), use_cache=consent), "mode": mode}
            benchmark = intro_benchmark(profile)
            user_id = None
            remembered: list[str] = []
            if consent:
                user_id = store.user(candidate_key(profile["name"]), mode)
                store.save_resume(user_id, profile, benchmark)
                remembered = focus_from_history(store.weak_areas(user_id), store.latest_coach_plan(user_id))
            panel = default_panel(panel_size) if panel_size else []
            if panel:
                plan = plan_panel(
                    profile,
                    bank,
                    company,
                    difficulty,
                    panel,
                    total=total,
                    focus_topics=topics.split(","),
                    weak_areas=weak.split(",") + remembered,
                )
            else:
                plan = plan_questions(
                    profile,
                    bank,
                    company,
                    round_name,
                    difficulty,
                    total=total,
                    focus_topics=topics.split(","),
                    weak_areas=weak.split(",") + remembered,
                )
            focus = topics.split(",") + weak.split(",") + remembered
            notes_index = NotesIndex.from_files([(f.name, f.getvalue()) for f in note_files or []])
            items = [q.to_dict() for q in plan]
            if len(notes_index):
                extra = notes_questions(get_llm(), notes_index, focus, max(1, total // 3))
                asker = next((p.name for p in panel if p.round == "Technical"), "")
                for offset, item in enumerate(extra):
                    slot = min(len(items) - 1, 2 + offset * 2)
                    if items[slot]["kind"] == "bank":
                        items[slot] = {**item, "asker": items[slot].get("asker") or asker}
                    else:
                        items.insert(slot, {**item, "asker": asker})
                items = items[:total]
            pool = None
            if difficulty == "Adaptive":
                rounds = sorted({p.round for p in panel}) if panel else [round_name]
                pool = adaptive.build_pool(
                    bank,
                    company,
                    rounds,
                    {t.strip().lower() for t in focus if t.strip()},
                    skip_resume_topics=bool(profile.get("projects")),
                )
        ss.notes_index = notes_index if len(notes_index) else None
        ss.profile = profile
        ss.benchmark = benchmark
        ss.user_id = user_id
        ss.remembered = remembered
        ss.panel = [p.to_dict() for p in panel]
        ss.config = {
            "company": company,
            "round": round_name,
            "difficulty": difficulty,
            "mode": mode,
            "format": interview_format,
            "camera": camera,
            "consent": consent,
            "time_limit": TIME_LIMITS[limit_label],
            "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        ss.plan = items
        ss.state = start_state(ss.plan, pool, adaptive.START_LEVEL)
        ss.audio = []
        ss.played = set()
        ss.stage = "interview"
        st.rerun()


def gd_setup(store, resume_file, company, mode):
    seats = st.radio(
        "Other participants",
        [3, 4],
        index=1,
        format_func=lambda n: f"{n} AI students, {n + 1} people in all",
        horizontal=True,
    )
    topic_choice = st.selectbox("Topic", [MODERATOR_PICKS, *GD_TOPICS])
    custom = st.text_input("Or type your own topic", placeholder="Should exams be open book?")
    length = st.radio("Length", list(GD_LENGTHS), index=1, horizontal=True)
    name = st.text_input("Your name, as the moderator will call you", placeholder="Ananya Rao")
    live = st.checkbox(
        "Keep my microphone open so I can cut in anytime",
        value=True,
        help="Like a real GD: speak whenever you want, even over someone else. Turn this off to record each point and send it.",
    )
    consent = st.checkbox("Save my scores and weak areas on this computer")
    st.caption(
        "Your resume is optional here; the moderator only needs your name. "
        "Your recordings are sent to Groq only to transcribe them."
    )
    if mode == "Experienced":
        st.info("Experienced mode is coming in a later phase. The discussion runs at campus level for now.")
    if st.button("Start the discussion", type="primary", disabled=not (name.strip() or resume_file)):
        candidate = name.strip()
        if not candidate:
            with st.spinner("Reading your name from the resume..."):
                text = extract_text(resume_file.getvalue())
                candidate = analyze_resume(text, get_llm(), use_cache=consent)["name"] if text else "Candidate"
        topic = custom.strip() or (pick_topic() if topic_choice == MODERATOR_PICKS else topic_choice)
        ss.user_id = store.user(candidate_key(candidate), mode) if consent else None
        ss.profile = {"name": candidate}
        ss.config = {
            "company": company,
            "round": "Group discussion",
            "difficulty": "campus",
            "mode": mode,
            "format": "Group discussion",
            "camera": False,
            "consent": consent,
            "time_limit": 0,
            "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        ss.gd = start_gd(topic, default_seats(seats), candidate, max_turns=GD_LENGTHS[length])
        ss.gd_live = live
        ss.gd_heard = -1
        ss.audio = []
        ss.played = set()
        ss.stage = "gd"
        st.rerun()


def seat_llm(index):
    models = settings.gd_models or [settings.llm_model]
    model = models[index % len(models)]
    cache = ss.setdefault("seat_llms", {})
    if model not in cache:
        cache[model] = GroqChat(settings, model=model)
    return cache[model]


def gd_voice(turn, seats):
    if turn["kind"] == "moderator":
        return MODERATOR_VOICE
    seat = next((s for s in seats if s["name"] == turn["speaker"]), None)
    return {"voice": seat["voice"], "rate": seat["rate"], "pitch": seat["pitch"]} if seat else None


def gd_screen():
    gd = ss.gd
    name = gd["candidate_name"]
    app = build_gd_graph(get_llm(), seat_llm, settings)
    spoken = len(gd["turns"])
    with st.sidebar:
        st.subheader("Group discussion")
        st.write(name)
        done = len(discussion_turns(gd["turns"]))
        st.progress(min(1.0, done / gd["max_turns"]), text=f"{done} of {gd['max_turns']} points made")
        share = talk_share(gd["turns"])
        ideal = 1 / (len(gd["seats"]) + 1)
        st.metric("Your share of the talking", f"{share:.0%}", help=f"A fair share in this group is about {ideal:.0%}.")
        if any(t["speaker"] == CANDIDATE for t in gd["turns"]):
            if share < ideal * 0.6:
                st.caption("You're under your fair share. Come in on the next point.")
            elif share > ideal * 1.8:
                st.caption("You're well over your share. Let someone else in, then build on them.")
        if st.button("End discussion"):
            if "livemic" in ss:
                ss.livemic.stop()
            ss.stage = "gd_feedback"
            st.rerun()
    st.markdown('<p class="mi-status">Topic</p>', unsafe_allow_html=True)
    st.markdown(ui.question(gd["topic"]), unsafe_allow_html=True)
    latest = gd["turns"][-1]
    st.markdown(
        ui.gd_table(gd["seats"], name, latest["speaker"] if latest["kind"] != "moderator" else ""),
        unsafe_allow_html=True,
    )
    st.markdown(ui.gd_feed(gd["turns"][:-1], name, settings.fillers), unsafe_allow_html=True)
    st.markdown(ui.gd_feed([latest], name, settings.fillers, latest=True), unsafe_allow_html=True)
    if ss.get("gd_live"):
        gd_live_panel()
        return
    voice = gd_voice(latest, gd["seats"])
    key = f"gd:{spoken}"
    if voice:
        try:
            audio = speak(latest["text"], voice["voice"], voice["rate"], voice["pitch"])
            first_play = key not in ss.played
            ss.played.add(key)
            st.audio(audio, format="audio/mp3", autoplay=first_play)
        except Exception:
            st.warning("The voice service didn't respond, so read the last point above.")
    if ss.get("notice"):
        st.warning(ss.pop("notice"))
    if gd["phase"] == "summary":
        prompt = "Summarise the discussion: the main points for and against, and where the group landed."
    elif gd["awaiting"]:
        prompt = "The floor is open to you. Make your point, or let the others go on."
    else:
        prompt = "Jump in now if you have something to add, or let the discussion go on."
    st.markdown(f'<p class="mi-cue">{prompt}</p>', unsafe_allow_html=True)
    recording = st.audio_input("Record your point", key=f"gd_point_{spoken}")
    add, cont, _ = st.columns([3, 3, 4])
    moved = False
    if add.button("Add my point", type="primary", disabled=recording is None, use_container_width=True):
        audio_bytes = recording.getvalue()
        with st.spinner("Listening back to your point..."):
            stt = transcribe(audio_bytes, settings)
            checked = check_answer(stt, 0)
            if checked["status"] == "silent":
                ss.notice = "I didn't hear anything in that recording. Record your point again."
            else:
                ss.audio.append(audio_bytes)
                ss.gd = speak_turn(app, gd, checked["transcript"], checked["words"], len(ss.audio) - 1)
                moved = True
    label = "Finish" if gd["phase"] == "summary" else "Let them go on"
    if cont.button(label, use_container_width=True):
        with st.spinner("The group is talking..."):
            ss.gd = continue_turn(app, gd)
        moved = True
    if moved or ss.get("notice"):
        if ss.gd.get("finished"):
            ss.stage = "gd_feedback"
        st.rerun()


LIVE_GAP = {"seat": 1.4, "invited": 8.0, "summary": 25.0}


def get_livemic():
    if "livemic" not in ss:
        ss.livemic = LiveMic()
    return ss.livemic


def gd_live_panel():
    try:
        from streamlit_webrtc import WebRtcMode, webrtc_streamer
    except ImportError:
        st.warning(
            "The live microphone needs one more package. Stop the app, run "
            "`pip install -r requirements.txt`, and start it again. Until then, record each point and send it."
        )
        ss.gd_live = False
        st.button("Record and send instead", type="primary")
        return
    mic = get_livemic()
    ctx = webrtc_streamer(
        key="gd_live_mic",
        mode=WebRtcMode.SENDRECV,
        audio_frame_callback=mic,
        async_processing=False,
        media_stream_constraints={
            "video": False,
            "audio": {"echoCancellation": True, "noiseSuppression": True, "autoGainControl": True},
        },
        translations={"start": "Join the discussion", "stop": "Leave", "select_device": "Choose microphone"},
    )
    if not ctx.state.playing:
        st.markdown(
            '<p class="mi-cue">Click Join the discussion and allow the microphone.</p>'
            '<p class="mi-note">Your microphone stays open the whole time. Start talking whenever you want, '
            "even while someone else is speaking, and they will stop for you. Headphones help the app tell "
            "your voice apart from the speakers.</p>",
            unsafe_allow_html=True,
        )
        return
    gd_live_loop()


def synth_pcm(turn, seats):
    voice = gd_voice(turn, seats)
    try:
        audio = speak(turn["text"], voice["voice"], voice["rate"], voice["pitch"])
        return decode_to_pcm(audio)
    except Exception:
        ss.notice = "The voice service didn't respond, so read each point on screen."
        seconds = max(2.0, 0.33 * len(turn["text"].split()))
        return np.zeros(int(48000 * seconds), np.int16)


def take_utterance(app, gd, mic, utterances):
    heard = ss.get("gd_heard", -1)
    texts, words, offset = [], [], 0.0
    with st.spinner("Listening back to your point..."):
        for utt in utterances:
            stt = transcribe(utt["wav"], settings)
            checked = check_answer(stt, 0)
            if checked["status"] == "silent":
                continue
            texts.append(checked["transcript"])
            words += [{**w, "start": w["start"] + offset, "end": w["end"] + offset} for w in checked["words"]]
            offset += utt["seconds"] + 0.5
            ss.audio.append(utt["wav"])
    if not texts:
        return False
    cut = next((u["cut"] for u in utterances if u.get("cut")), None)
    state = drop_unheard(gd, heard)
    interrupted = ""
    if cut and cut.get("play_id") is not None:
        state, interrupted = cut_off(state, cut["play_id"], cut["fraction"])
    with st.spinner("The group is responding..."):
        ss.gd = speak_turn(app, state, " ".join(texts), words, len(ss.audio) - 1, interrupted)
    ss.gd_heard = len(state["turns"])
    return True


@st.fragment(run_every=0.4)
def gd_live_loop():
    gd = ss.gd
    mic = get_livemic()
    app = build_gd_graph(get_llm(), seat_llm, settings)
    status = mic.poll()
    if status["utterances"]:
        if take_utterance(app, gd, mic, status["utterances"]):
            if ss.gd.get("finished"):
                mic.stop()
                ss.stage = "gd_feedback"
            st.rerun(scope="app")
        return
    latest = len(gd["turns"]) - 1
    heard = ss.get("gd_heard", -1)
    if heard < latest and not status["speaking"]:
        turn = gd["turns"][latest]
        ss.gd_heard = latest
        if turn["speaker"] != CANDIDATE:
            mic.play(synth_pcm(turn, gd["seats"]), latest)
            status = mic.poll()
    if status["speaking"]:
        cue = "You're speaking. Take your time; I'll wait until you pause."
    elif status["playing"]:
        speaker = gd["turns"][latest]["speaker"]
        who = "The moderator" if speaker == "Moderator" else speaker.split()[0]
        cue = f"{who} is speaking. Start talking to cut in."
    elif gd["phase"] == "summary":
        cue = "Summarise the discussion now: the main points for and against, and where the group landed."
    elif gd["awaiting"]:
        cue = "The floor is yours. Speak whenever you're ready."
    else:
        cue = "Jump in now, or the discussion goes on."
    st.markdown(f'<p class="mi-cue" aria-live="polite">{cue}</p>', unsafe_allow_html=True)
    if ss.get("notice"):
        st.caption(ss.notice)
    if status["playing"] or status["speaking"] or heard < latest:
        return
    kind = "summary" if gd["phase"] == "summary" else ("invited" if gd["awaiting"] else "seat")
    if status["quiet_for"] >= LIVE_GAP[kind]:
        with st.spinner("The group is talking..."):
            ss.gd = continue_turn(app, gd)
        if ss.gd.get("finished"):
            mic.stop()
            ss.stage = "gd_feedback"
        st.rerun(scope="app")


def gd_feedback_screen():
    gd = ss.gd
    name = gd["candidate_name"]
    st.title("Your group discussion marks")
    mine = [t for t in gd["turns"] if t["speaker"] == CANDIDATE and t["text"]]
    if not mine:
        st.info("You didn't make a point in this discussion, so there's nothing to mark. In a real GD, silence is the one sure way to be screened out.")
        st.button("Start again", type="primary", on_click=reset)
        return
    scores = score_gd(gd)
    if "gd_review" not in ss:
        with st.spinner("The moderator is writing up your review..."):
            ss.gd_review = review(get_llm(), gd)
    rev = ss.gd_review
    left, right = st.columns([2, 3], gap="large")
    with left:
        st.markdown(ui.overall(scores["overall"]), unsafe_allow_html=True)
        first = scores["first_position"]
        entry = "You opened the discussion" if first == 0 else f"You first spoke after {first} point{'s' if first != 1 else ''}"
        st.markdown(
            f'<p class="mi-note">{entry}. You made {scores["contributions"]} point{"s" if scores["contributions"] != 1 else ""} '
            f'and took {scores["share"]:.0%} of the talking, against a fair share of {scores["ideal_share"]:.0%}.</p>',
            unsafe_allow_html=True,
        )
        cuts = interruptions(gd)
        if cuts:
            names = sorted({c.split()[0] for c in cuts})
            times = "once" if len(cuts) == 1 else f"{len(cuts)} times"
            st.markdown(
                f'<p class="mi-note">You cut in {times}, on {" and ".join(names)}. The note on each point says whether it landed.</p>',
                unsafe_allow_html=True,
            )
    with right:
        st.markdown(
            ui.marks_memo(
                [
                    ("Entry", scores["entry"]),
                    ("Talk share", scores["talk_share"]),
                    ("Engaging with others", scores["interaction"]),
                    ("Fluency and fillers", scores["fluency"]),
                ]
            ),
            unsafe_allow_html=True,
        )
    if rev["summary"]:
        st.markdown(rev["summary"])
    good, better = st.columns(2, gap="large")
    with good:
        if rev["strengths"]:
            st.subheader("What worked")
            for item in rev["strengths"]:
                st.markdown(f"- {item}")
    with better:
        if rev["improve"]:
            st.subheader("What to change")
            for item in rev["improve"]:
                st.markdown(f"- {item}")
    turns = coach_turns(gd, scores)
    coach = coach_and_save(turns, {"overall": scores["overall"], **{k: scores[k] for k in ("entry", "talk_share", "interaction", "fluency")}})
    if coach:
        st.subheader("Your next session")
        if coach["plan"]:
            st.markdown(coach["plan"])
        for tip in coach["tips"]:
            st.markdown(f"- {tip}")
    st.subheader("Point by point")
    moves = {
        "builds_on": "built on",
        "counters": "countered",
        "new_point": "new point",
        "summary": "summary",
        "repeat": "repeated an earlier point",
        "off_topic": "off topic",
    }
    for i, turn in enumerate(mine):
        j = turn["judgment"]
        how = moves.get(j["move"], j["move"])
        if j["refers_to"] and j["move"] in {"builds_on", "counters"}:
            how = f"{how} {j['refers_to']}"
        with st.expander(f"Point {i + 1}, {how}   {j['quality']:g}/10"):
            st.markdown(ui.answer_sheet(turn["text"], settings.fillers), unsafe_allow_html=True)
            index = turn.get("audio_index")
            if index is not None and index < len(ss.audio):
                st.audio(ss.audio[index], format="audio/wav")
            if j["note"]:
                st.markdown(f"**Moderator's note.** {j['note']}")
            flu = turn.get("fluency")
            if flu:
                st.markdown(
                    f'<p class="mi-note">{flu["filler_count"]} filler words, {flu["wpm"]:.0f} words a minute.</p>',
                    unsafe_allow_html=True,
                )
    if rev["model_point"]:
        st.subheader("A point you could have made")
        st.info(rev["model_point"])
    with st.expander("The full discussion"):
        st.markdown(ui.gd_feed(gd["turns"], name, settings.fillers), unsafe_allow_html=True)
    recordings_controls()
    st.button("Start a new session", type="primary", on_click=reset)


def camera_panel(key):
    try:
        from streamlit_webrtc import WebRtcMode, webrtc_streamer
    except ImportError:
        st.warning("The camera needs one more package. Run `pip install -r requirements.txt` and restart the app.")
        return None

    try:
        tracker = get_tracker()
    except Exception:
        st.warning("The body-language models could not load, so this interview runs without the camera.")
        return None
    tracker.mark(key)
    if HOSTED and not hosting.turn_configured():
        st.caption("The camera may not connect on some networks until the app owner adds a TURN server.")
    ctx = webrtc_streamer(
        key="camera",
        mode=WebRtcMode.SENDRECV,
        media_stream_constraints={"video": True, "audio": False},
        video_frame_callback=tracker,
        async_processing=True,
        translations={"start": "Turn on camera", "stop": "Turn off camera", "select_device": "Choose camera"},
    )
    if ctx.state.playing:
        st.caption("Sit so your head and shoulders are in the frame, and look at the camera when you answer.")
        return tracker
    st.caption("Turn on your camera so the coach can check posture and eye contact.")
    return None


def run_turn(app, state, audio_bytes, tracker, control=""):
    samples = tracker.collect() if tracker else []
    if control == "skip":
        ss.state = submit_answer(app, state, "", [], samples, control="skip")
        ss.audio.append(None)
        return True
    with st.spinner("Listening back to your answer..."):
        stt = transcribe(audio_bytes, settings) if audio_bytes else {"text": "", "words": []}
        checked = check_answer(stt, ss.config["time_limit"])
        if checked["status"] == "silent" and control != "dont_know":
            ss.notice = "I didn't hear an answer in that recording. Record it again, or use Skip."
            return False
        ss.state = submit_answer(
            app, state, checked["transcript"], checked["words"], samples, control=control, notes=checked["notes"]
        )
    ss.audio.append(audio_bytes)
    return True


def interview_screen():
    state = ss.state
    config = ss.config
    panel = ss.get("panel") or []
    app = build_graph(
        get_llm(), settings, ss.profile, config["round"], ss.benchmark, panel or None, ss.get("notes_index")
    )
    current = state["current"]
    speaker = find_panelist(panel, current.get("asker", "")) if panel else None
    turn_no = len(state["turns"])
    key = f"{turn_no}:{current['text']}"
    with st.sidebar:
        st.subheader(f"{config['company']} panel" if panel else f"{config['company']} {config['round']} round")
        st.write(ss.profile["name"])
        st.progress((state["index"] + 1) / len(state["plan"]), text=f"Question {state['index'] + 1} of {len(state['plan'])}")
        if state.get("level"):
            st.caption(f"Adaptive difficulty: now at {state['level']}")
        if ss.get("remembered"):
            st.caption("Targeting your weak areas: " + ", ".join(ss.remembered[:4]))
        with st.expander("Intro benchmark"):
            for point in ss.benchmark["points"]:
                st.write(f"- {point}")
        if state["turns"]:
            last = state["turns"][-1]
            st.metric("Last answer", f"{last['score']['overall']}/10")
            if last["fluency"]:
                st.caption(
                    f"{last['fluency']['fillers_per_minute']} fillers a minute, {last['fluency']['wpm']:.0f} words a minute"
                )
        if st.button("End interview"):
            ss.stage = "feedback"
            st.rerun()
    main, side = st.columns([3, 2], gap="large") if config["camera"] else (st.container(), None)
    tracker = None
    if side is not None:
        with side:
            tracker = camera_panel(key)
    with main:
        follow = current["kind"] == "follow_up"
        about = f" about {current['project']}" if current.get("project") else ""
        if current.get("source") == "notes":
            about = " from your notes"
        status = f"Follow-up{about}" if follow else f"Question {state['index'] + 1} of {len(state['plan'])}{about}"
        if speaker:
            st.markdown(ui.panel_strip(panel, speaker["name"]), unsafe_allow_html=True)
            verb = "cuts in" if current.get("cut_in") else ("follows up" if follow else "asks")
            status = f"{speaker['name']}, {speaker['role']}, {verb}" + ("" if follow else f". {status}")
        st.markdown(f'<p class="mi-status">{status}</p>', unsafe_allow_html=True)
        st.markdown(ui.question(current["text"], follow), unsafe_allow_html=True)
        try:
            if speaker:
                audio = speak(current["text"], speaker["voice"], speaker["rate"], speaker["pitch"])
            else:
                audio = speak(current["text"], settings.tts_voice)
            first_play = key not in ss.played
            ss.played.add(key)
            st.audio(audio, format="audio/mp3", autoplay=first_play)
        except Exception:
            st.warning("The voice service didn't respond, so read the question above and answer it.")
        if config["time_limit"]:
            st.caption(f"You have {format_seconds(config['time_limit'])} for this answer.")
        if ss.get("notice"):
            st.warning(ss.pop("notice"))
        recording = st.audio_input("Record your answer", key=f"answer_{turn_no}")
        audio_bytes = recording.getvalue() if recording is not None else None
        submit, repeat, dont_know, skip = st.columns([3, 2, 3, 2])
        advanced = False
        if submit.button("Submit", type="primary", disabled=recording is None, use_container_width=True):
            advanced = run_turn(app, state, audio_bytes, tracker)
        if repeat.button("Repeat", use_container_width=True, help="Hear the question again"):
            ss.played.discard(key)
            st.rerun()
        if dont_know.button("I don't know", use_container_width=True):
            advanced = run_turn(app, state, audio_bytes, tracker, control="dont_know")
        if skip.button("Skip", use_container_width=True):
            advanced = run_turn(app, state, None, tracker, control="skip")
        if advanced or ss.get("notice"):
            if ss.state.get("finished"):
                ss.stage = "feedback"
            st.rerun()


def coach_and_save(turns, totals):
    if "coach" in ss:
        return ss.coach
    store = get_store()
    previous = store.weak_areas(ss.user_id) if ss.get("user_id") else []
    try:
        with st.spinner("Your coach is reviewing the session..."):
            ss.coach = review_session(get_llm(), turns, ss.config, previous)
    except Exception:
        ss.coach = None
    if ss.config.get("consent") and ss.get("user_id") and not ss.get("saved"):
        store.save_session(ss.user_id, ss.config, turns, totals, ss.coach)
        ss.saved = True
    return ss.coach


def feedback_screen():
    turns = ss.state["turns"]
    st.title("Your marks sheet")
    if not turns:
        st.info("You ended before answering any questions. Start a new interview to get marks.")
        st.button("Start a new interview", on_click=reset)
        return
    totals = session_score(turns)
    summary = fluency_mod.session_summary([t["fluency"] for t in turns])
    body_summary = body_mod.session_summary([t.get("body") for t in turns])
    fillers = settings.fillers
    answered = sum(1 for t in turns if t.get("status", "answered") == "answered")
    left, right = st.columns([2, 3], gap="large")
    with left:
        st.markdown(ui.overall(totals["overall"]), unsafe_allow_html=True)
        st.markdown(
            f'<p class="mi-note">{answered} of {len(turns)} questions answered for {ss.config["company"]} '
            f'{"panel" if ss.get("panel") else ss.config["round"]}. '
            f'{summary["fillers_per_minute"]} filler words a minute overall.</p>',
            unsafe_allow_html=True,
        )
        path = ss.state.get("levels")
        if path:
            st.markdown(
                f'<p class="mi-note">Adaptive difficulty went {" to ".join([adaptive.START_LEVEL, *path])}.</p>',
                unsafe_allow_html=True,
            )
    with right:
        st.markdown(ui.marks_memo(memo_rows(totals)), unsafe_allow_html=True)
    if ss.get("panel"):
        ratings = scores_by_panelist(turns)
        if ratings:
            st.subheader("How each panelist rated you")
            roles = {p["name"]: p["role"] for p in ss.panel}
            st.markdown(
                ui.marks_memo([(f"{name}, {roles.get(name, '')}", score) for name, score in ratings]),
                unsafe_allow_html=True,
            )
    coach = coach_and_save(turns, totals)
    if coach:
        st.subheader("Your next session")
        if coach["plan"]:
            st.markdown(coach["plan"])
        for tip in coach["tips"]:
            st.markdown(f"- {tip}")
        if not ss.config.get("consent"):
            st.caption("Tick the save option on the setup screen next time, and the coach will remember this plan.")
    if body_summary:
        st.subheader("How you came across on camera")
        fidgets = body_summary["fidget_events"]
        fidget_text = "no fidgeting" if not fidgets else f"{fidgets} burst{'s' if fidgets != 1 else ''} of fidgeting"
        st.markdown(
            f"You looked at the camera {body_summary['eye_contact_pct']:.0f}% of the time. "
            f"Posture scored {body_summary['posture_score']:g} out of 10, with {fidget_text} across the interview."
        )
    st.subheader("Where the fillers piled up")
    if not summary["worst_moments"]:
        st.success("No sentence had three or more filler words.")
    for moment in summary["worst_moments"]:
        st.markdown(f"Answer {moment['answer_index'] + 1}, at {moment['start']:.0f} seconds")
        st.markdown(ui.answer_sheet(moment["text"], fillers, moment["start"]), unsafe_allow_html=True)
        clip = ss.audio[moment["answer_index"]] if moment["answer_index"] < len(ss.audio) else None
        if clip:
            st.audio(clip, format="audio/wav", start_time=int(moment["start"]))
    st.subheader("Question by question")
    for i, turn in enumerate(turns):
        score = turn["score"]
        evaluation = turn["evaluation"]
        flu = turn["fluency"]
        status = turn.get("status", "answered")
        label = {"skipped": "skipped", "dont_know": "said I don't know"}.get(status, f"{score['overall']}/10")
        asker = turn["question"].get("asker")
        prefix = f"{asker}: " if asker else ""
        with st.expander(f"{i + 1}. {prefix}{turn['question']['text']}   {label}"):
            if status == "skipped":
                st.markdown("You skipped this question.")
                continue
            st.markdown(ui.answer_sheet(turn["transcript"], fillers), unsafe_allow_html=True)
            clip = ss.audio[i] if i < len(ss.audio) else None
            if clip:
                st.audio(clip, format="audio/wav")
            for note in turn.get("notes", []):
                st.markdown(f"- {note}")
            if flu:
                st.markdown(
                    f'<p class="mi-note">{flu["filler_count"]} filler words ({flu["fillers_per_minute"]} a minute), '
                    f'{flu["wpm"]:.0f} words a minute, {len(flu["long_pauses"])} long pauses.</p>',
                    unsafe_allow_html=True,
                )
            if evaluation["summary"]:
                st.markdown(f"**Verdict.** {evaluation['summary']}")
            st.markdown(ui.marks_memo(memo_rows(score)), unsafe_allow_html=True)
            if evaluation.get("intro"):
                intro = evaluation["intro"]
                st.markdown(f"**Your intro.** Structure {intro['structure']}/10, length {intro['length']}/10.")
                if intro["points_missed"]:
                    st.markdown("You left out: " + "; ".join(intro["points_missed"]))
            if evaluation["weak_points"]:
                st.markdown("**Vague or weak.** " + "; ".join(evaluation["weak_points"]))
            if evaluation["missing"]:
                st.markdown("**A strong answer would add.** " + "; ".join(evaluation["missing"]))
            if evaluation["model_answer"]:
                st.markdown("**A model answer, checked against your notes**" if evaluation.get("from_notes") else "**A model answer**")
                st.info(evaluation["model_answer"])
            for flag in (flu["flags"] if flu else []) + ((turn.get("body") or {}).get("flags") or []):
                st.markdown(f"- {flag}")
    recordings_controls()
    st.button("Start a new interview", type="primary", on_click=reset)


def recordings_controls():
    if any(ss.get("audio") or []):
        if st.button("Delete this session's recordings"):
            ss.audio = [None] * len(ss.audio)
            st.rerun()
        st.caption("Recordings live only in this browser tab and are gone when you close it.")
    elif ss.get("audio"):
        st.caption("This session's recordings are deleted.")


QUESTION_ROUNDS = ["HR", "Technical", "Managerial"]


def bank_screen():
    store = get_store()
    st.title("Question bank")
    st.markdown(
        '<p class="mi-lede">Add questions you were asked in real interviews, collect new ones from interview-experience '
        "posts, and approve what goes into your mock interviews.</p>",
        unsafe_allow_html=True,
    )
    if st.button("Back to setup"):
        ss.stage = "setup"
        st.rerun()
    if ss.get("bank_notice"):
        st.success(ss.pop("bank_notice"))
    seed = bank_cached()
    pending = store.questions("pending")
    approved = store.questions("approved")
    st.markdown(
        f'<p class="mi-note">{len(seed)} questions in the starter bank, {len(approved)} approved by you, '
        f"{len(pending)} waiting for review.</p>",
        unsafe_allow_html=True,
    )
    add, harvest_col = st.columns(2, gap="large")
    with add:
        st.subheader("Add a question you were asked")
        with st.form("submit_question", clear_on_submit=True):
            text = st.text_area("Question", placeholder="Why did you choose Flask over Django for your project?")
            a, b, c = st.columns(3)
            company = a.selectbox("Company", ["Any", *companies(seed)])
            round_name = b.selectbox("Round", QUESTION_ROUNDS, index=1)
            difficulty = c.selectbox("Difficulty", DIFFICULTIES, index=1)
            topic = st.text_input("Topic", placeholder="project")
            if st.form_submit_button("Add to review queue", type="primary"):
                if not text.strip():
                    ss.bank_notice = "Type the question first, then add it."
                    st.rerun()
                added = store.add_question(
                    text, company=company, round_name=round_name, topic=topic, difficulty=difficulty
                )
                ss.bank_notice = "Added to the review queue." if added else "That question is already in the queue."
                st.rerun()
    with harvest_col:
        st.subheader("Collect new questions")
        st.markdown(
            "The harvester reads this week's interview-experience posts from Reddit and the feeds you list in "
            "`.env`, pulls out the questions people were asked, drops duplicates and adds the rest here for review."
        )
        if st.button("Collect now"):
            from mockint.harvester import run

            with st.spinner("Reading this week's posts..."):
                result = run()
            message = f"Read {result['posts']} posts, found {result['found']} questions, {result['queued']} new."
            ss.bank_notice = " ".join([message, *result["notes"]])
            st.rerun()
        st.caption("To run it every week, see the README section on the question harvester.")
    st.subheader("Waiting for review")
    if not pending:
        st.markdown("Nothing to review. New questions you add or collect show up here.")
    for q in pending:
        with st.container(border=True):
            st.markdown(f"<p class=\"mi-queue-q\">{html.escape(q['text'])}</p>", unsafe_allow_html=True)
            meta = f"{q['company']}, {q['round']}, {q['difficulty']}" + (f", {q['topic']}" if q["topic"] else "")
            origin = "you added it" if q["source"] == "user-submitted" else "collected"
            url = q["source_url"] if q["source_url"].startswith("https://") else ""
            link = f' from <a href="{html.escape(url)}" target="_blank" rel="noopener">this post</a>' if url else ""
            st.markdown(f'<p class="mi-note">{html.escape(meta)}. {origin.capitalize()}{link}.</p>', unsafe_allow_html=True)
            a, b, c, ok, no = st.columns([2, 2, 2, 1.4, 1.4])
            company = a.text_input("Company", q["company"], key=f"qc{q['id']}")
            round_name = b.selectbox("Round", QUESTION_ROUNDS, index=QUESTION_ROUNDS.index(q["round"]) if q["round"] in QUESTION_ROUNDS else 1, key=f"qr{q['id']}")
            difficulty = c.selectbox("Difficulty", DIFFICULTIES, index=DIFFICULTIES.index(q["difficulty"]) if q["difficulty"] in DIFFICULTIES else 1, key=f"qd{q['id']}")
            if ok.button("Approve", key=f"qa{q['id']}", type="primary", use_container_width=True):
                store.review_question(q["id"], "approved", company=company, round=round_name, difficulty=difficulty)
                st.rerun()
            if no.button("Reject", key=f"qx{q['id']}", use_container_width=True):
                store.review_question(q["id"], "rejected")
                st.rerun()


if HOSTED:
    if not ss.get("login"):
        login_screen()
    account_sidebar()
    if not ss.get("groq_key"):
        groq_key_screen()
    if ss.stage == "bank" and ss.login not in hosting.admins(secrets):
        ss.stage = "setup"

{
    "setup": setup_screen,
    "interview": interview_screen,
    "feedback": feedback_screen,
    "gd": gd_screen,
    "gd_feedback": gd_feedback_screen,
    "bank": bank_screen,
}[ss.stage]()
