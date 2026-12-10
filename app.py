import streamlit as st

from mockint import fluency as fluency_mod
from mockint.config import get_settings
from mockint.graph import build_graph, start_state, submit_answer
from mockint.llm import GroqChat
from mockint.planner import plan_questions
from mockint.question_bank import DIFFICULTIES, ROUNDS, companies, load_bank
from mockint.resume import analyze_resume, extract_text, intro_benchmark
from mockint.scoring import session_score
from mockint import ui
from mockint.speech import speak, transcribe

st.set_page_config(page_title="AI Mock Interviews", page_icon="🎙️", layout="wide")

settings = get_settings()
ss = st.session_state
ss.setdefault("stage", "setup")
st.markdown(ui.CSS, unsafe_allow_html=True)


@st.cache_data
def bank_cached():
    return load_bank()


def reset():
    for key in list(ss.keys()):
        del ss[key]
    ss.stage = "setup"


def get_llm():
    if "llm" not in ss:
        ss.llm = GroqChat(settings)
    return ss.llm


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
    bank = bank_cached()
    left, right = st.columns(2)
    with left:
        resume_file = st.file_uploader("Upload your resume (PDF)", type=["pdf"])
        mode = st.radio("Mode", ["Fresher", "Experienced"], horizontal=True)
        interview_format = st.radio("Format", ["1-on-1", "Panel (coming soon)", "Group discussion (coming soon)"])
        company = st.selectbox("Target company", companies(bank))
        round_name = st.selectbox("Round", ROUNDS, index=1)
    with right:
        difficulty = st.selectbox("Difficulty", [*DIFFICULTIES, "Adaptive"], index=1)
        total = st.slider("Number of main questions", 3, 10, settings.max_main_questions)
        topics = st.text_input("Topics to practise (comma separated)", placeholder="SQL, OOP, Java")
        weak = st.text_input("Known weak areas (comma separated)", placeholder="DBMS, system design")
        consent = st.checkbox("Save my resume analysis on this computer so the next session starts faster")
        st.caption("Your recordings stay in this browser tab. Answers are sent to Groq only to transcribe and score them.")
    if mode == "Experienced":
        st.info("Experienced mode is coming in a later phase. For now you get fresher-level questions.")
    ready = resume_file is not None and interview_format == "1-on-1"
    if st.button("Start interview", type="primary", disabled=not ready):
        with st.spinner("Reading your resume and planning your questions..."):
            text = extract_text(resume_file.getvalue())
            if not text:
                st.error("No text found in that PDF. Try a text-based resume, not a scanned image.")
                return
            profile = analyze_resume(text, get_llm(), use_cache=consent)
            benchmark = intro_benchmark(profile)
            plan = plan_questions(
                profile,
                bank,
                company,
                round_name,
                difficulty,
                total=total,
                focus_topics=topics.split(","),
                weak_areas=weak.split(","),
            )
        ss.profile = profile
        ss.benchmark = benchmark
        ss.config = {"company": company, "round": round_name, "difficulty": difficulty, "mode": mode}
        ss.plan = [q.to_dict() for q in plan]
        ss.state = start_state(ss.plan)
        ss.audio = []
        ss.played = set()
        ss.stage = "interview"
        st.rerun()


def interview_screen():
    state = ss.state
    config = ss.config
    app = build_graph(get_llm(), settings, ss.profile, config["round"], ss.benchmark)
    current = state["current"]
    turn_no = len(state["turns"])
    with st.sidebar:
        st.subheader(f"{config['company']} {config['round']} round")
        st.write(ss.profile["name"])
        st.progress((state["index"] + 1) / len(state["plan"]), text=f"Question {state['index'] + 1} of {len(state['plan'])}")
        with st.expander("Intro benchmark"):
            for point in ss.benchmark["points"]:
                st.write(f"- {point}")
        if state["turns"]:
            last = state["turns"][-1]
            st.metric("Last answer", f"{last['score']['overall']}/10")
            st.caption(f"{last['fluency']['fillers_per_minute']} fillers a minute, {last['fluency']['wpm']:.0f} words a minute")
        if st.button("End interview"):
            ss.stage = "feedback"
            st.rerun()
    follow = current["kind"] == "follow_up"
    about = f" about {current['project']}" if current.get("project") else ""
    status = f"Follow-up{about}" if follow else f"Question {state['index'] + 1} of {len(state['plan'])}{about}"
    st.markdown(f'<p class="mi-status">{status}</p>', unsafe_allow_html=True)
    st.markdown(ui.question(current["text"], follow), unsafe_allow_html=True)
    key = f"{turn_no}:{current['text']}"
    try:
        audio = speak(current["text"], settings.tts_voice)
        first_play = key not in ss.played
        ss.played.add(key)
        st.audio(audio, format="audio/mp3", autoplay=first_play)
    except Exception:
        st.warning("The voice service didn't respond, so read the question above and answer it.")
    recording = st.audio_input("Record your answer", key=f"answer_{turn_no}")
    if st.button("Submit answer", type="primary", disabled=recording is None):
        audio_bytes = recording.getvalue()
        with st.spinner("Listening back to your answer..."):
            stt = transcribe(audio_bytes, settings)
            ss.state = submit_answer(app, state, stt["text"], stt["words"])
        ss.audio.append(audio_bytes)
        if ss.state.get("finished"):
            ss.stage = "feedback"
        st.rerun()


def feedback_screen():
    turns = ss.state["turns"]
    st.title("Your marks sheet")
    if not turns:
        st.info("You ended before answering any questions. Start a new interview to get marks.")
        st.button("Start a new interview", on_click=reset)
        return
    totals = session_score(turns)
    summary = fluency_mod.session_summary([t["fluency"] for t in turns])
    fillers = settings.fillers
    left, right = st.columns([2, 3], gap="large")
    with left:
        st.markdown(ui.overall(totals["overall"]), unsafe_allow_html=True)
        st.markdown(
            f'<p class="mi-note">{len(turns)} {"answer" if len(turns) == 1 else "answers"} to {ss.config["company"]} {ss.config["round"]} questions. '
            f'{summary["fillers_per_minute"]} filler words a minute overall.</p>',
            unsafe_allow_html=True,
        )
    with right:
        st.markdown(
            ui.marks_memo(
                [
                    ("Technical accuracy", totals["technical_accuracy"]),
                    ("Communication", totals["communication"]),
                    ("Structure", totals["structure"]),
                    ("Fluency and fillers", totals["fluency"]),
                ]
            ),
            unsafe_allow_html=True,
        )
    st.subheader("Where the fillers piled up")
    if not summary["worst_moments"]:
        st.success("No sentence had three or more filler words.")
    for moment in summary["worst_moments"]:
        st.markdown(f"Answer {moment['answer_index'] + 1}, at {moment['start']:.0f} seconds")
        st.markdown(ui.answer_sheet(moment["text"], fillers, moment["start"]), unsafe_allow_html=True)
        st.audio(ss.audio[moment["answer_index"]], format="audio/wav", start_time=int(moment["start"]))
    st.subheader("Question by question")
    for i, turn in enumerate(turns):
        score = turn["score"]
        evaluation = turn["evaluation"]
        flu = turn["fluency"]
        with st.expander(f"{i + 1}. {turn['question']['text']}   {score['overall']}/10"):
            st.markdown(ui.answer_sheet(turn["transcript"], fillers), unsafe_allow_html=True)
            if i < len(ss.audio):
                st.audio(ss.audio[i], format="audio/wav")
            st.markdown(
                f'<p class="mi-note">{flu["filler_count"]} filler words ({flu["fillers_per_minute"]} a minute), '
                f'{flu["wpm"]:.0f} words a minute, {len(flu["long_pauses"])} long pauses.</p>',
                unsafe_allow_html=True,
            )
            if evaluation["summary"]:
                st.markdown(f"**Verdict.** {evaluation['summary']}")
            st.markdown(
                ui.marks_memo(
                    [
                        ("Technical accuracy", score["technical_accuracy"]),
                        ("Communication", score["communication"]),
                        ("Structure", score["structure"]),
                        ("Fluency and fillers", score["fluency"]),
                    ]
                ),
                unsafe_allow_html=True,
            )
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
            for flag in flu["flags"]:
                st.markdown(f"- {flag}")
    st.button("Start a new interview", type="primary", on_click=reset)

{"setup": setup_screen, "interview": interview_screen, "feedback": feedback_screen}[ss.stage]()
