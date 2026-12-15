from datetime import datetime, timezone

import streamlit as st

from mockint import body as body_mod
from mockint import fluency as fluency_mod
from mockint import ui
from mockint.coach import focus_from_history, review_session
from mockint.config import get_settings
from mockint.controls import check_answer, format_seconds
from mockint.graph import build_graph, start_state, submit_answer
from mockint.llm import GroqChat
from mockint.panel import default_panel, find_panelist, plan_panel, scores_by_panelist
from mockint.planner import plan_questions
from mockint.question_bank import DIFFICULTIES, ROUNDS, companies, load_bank
from mockint.resume import analyze_resume, extract_text, intro_benchmark
from mockint.scoring import session_score
from mockint.speech import speak, transcribe
from mockint.store import Store

st.set_page_config(page_title="AI Mock Interviews", page_icon="🎙️", layout="wide")

settings = get_settings()
ss = st.session_state
ss.setdefault("stage", "setup")
st.markdown(ui.CSS, unsafe_allow_html=True)

TIME_LIMITS = {"No limit": 0, "1 minute": 60, "1.5 minutes": 90, "2 minutes": 120, "3 minutes": 180}


@st.cache_data
def bank_cached():
    return load_bank()


@st.cache_resource
def get_store():
    return Store()


def reset():
    for key in list(ss.keys()):
        if key != "tracker":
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
        if st.button("Delete my saved data", key="delete_user"):
            store.delete_user_data(user_id)
            st.rerun()


def setup_screen():
    st.title("Practise your placement interview out loud")
    st.markdown(
        '<p class="mi-lede">Upload your resume and pick a company. You get a spoken interview that '
        "asks about your own projects, then a marks sheet with your filler words highlighted.</p>",
        unsafe_allow_html=True,
    )
    if not settings.groq_api_key:
        st.error("Add your Groq key to start. Copy .env.example to .env, then paste the key from console.groq.com/keys.")
        return
    store = get_store()
    progress_section(store)
    bank = bank_cached()
    left, right = st.columns(2)
    with left:
        resume_file = st.file_uploader("Upload your resume (PDF)", type=["pdf"])
        mode = st.radio("Mode", ["Fresher", "Experienced"], horizontal=True)
        interview_format = st.radio("Format", ["1-on-1", "Panel", "Group discussion (coming soon)"])
        company = st.selectbox("Target company", companies(bank))
        if interview_format == "Panel":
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
    with right:
        difficulty = st.selectbox("Difficulty", [*DIFFICULTIES, "Adaptive"], index=1)
        total = st.slider("Number of main questions", 3, 10, settings.max_main_questions)
        limit_label = st.selectbox("Time limit per answer", list(TIME_LIMITS), index=3)
        topics = st.text_input("Topics to practise (comma separated)", placeholder="SQL, OOP, Java")
        weak = st.text_input("Known weak areas (comma separated)", placeholder="DBMS, system design")
        camera = st.checkbox("Use my webcam to check posture and eye contact", value=True)
        consent = st.checkbox("Save my resume analysis, scores and weak areas on this computer")
        st.caption(
            "Video is analysed live and never saved. Recordings stay in this browser tab. "
            "Answers are sent to Groq only to transcribe and score them."
        )
    if mode == "Experienced":
        st.info("Experienced mode is coming in a later phase. For now you get fresher-level questions.")
    ready = resume_file is not None and interview_format in {"1-on-1", "Panel"}
    if st.button("Start interview", type="primary", disabled=not ready):
        with st.spinner("Reading your resume and planning your questions..."):
            text = extract_text(resume_file.getvalue())
            if not text:
                st.error("No text found in that PDF. Try a text-based resume, not a scanned image.")
                return
            profile = analyze_resume(text, get_llm(), use_cache=consent)
            benchmark = intro_benchmark(profile)
            user_id = None
            remembered: list[str] = []
            if consent:
                user_id = store.user(profile["name"], mode)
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
        ss.plan = [q.to_dict() for q in plan]
        ss.state = start_state(ss.plan)
        ss.audio = []
        ss.played = set()
        ss.stage = "interview"
        st.rerun()


def camera_panel(key):
    from streamlit_webrtc import WebRtcMode, webrtc_streamer

    try:
        tracker = get_tracker()
    except Exception:
        st.warning("The body-language models could not load, so this interview runs without the camera.")
        return None
    tracker.mark(key)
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
    app = build_graph(get_llm(), settings, ss.profile, config["round"], ss.benchmark, panel or None)
    current = state["current"]
    speaker = find_panelist(panel, current.get("asker", "")) if panel else None
    turn_no = len(state["turns"])
    key = f"{turn_no}:{current['text']}"
    with st.sidebar:
        st.subheader(f"{config['company']} panel" if panel else f"{config['company']} {config['round']} round")
        st.write(ss.profile["name"])
        st.progress((state["index"] + 1) / len(state["plan"]), text=f"Question {state['index'] + 1} of {len(state['plan'])}")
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
                st.markdown("**A model answer**")
                st.info(evaluation["model_answer"])
            for flag in (flu["flags"] if flu else []) + ((turn.get("body") or {}).get("flags") or []):
                st.markdown(f"- {flag}")
    st.button("Start a new interview", type="primary", on_click=reset)


{"setup": setup_screen, "interview": interview_screen, "feedback": feedback_screen}[ss.stage]()
