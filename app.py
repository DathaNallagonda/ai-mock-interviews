import streamlit as st

from mockint import fluency as fluency_mod
from mockint.config import get_settings
from mockint.graph import build_graph, start_state, submit_answer
from mockint.llm import GroqChat
from mockint.planner import plan_questions
from mockint.question_bank import DIFFICULTIES, ROUNDS, companies, load_bank
from mockint.resume import analyze_resume, extract_text, intro_benchmark
from mockint.scoring import session_score
from mockint.speech import speak, transcribe

st.set_page_config(page_title="AI Mock Interviews", page_icon="🎙️", layout="wide")

settings = get_settings()
ss = st.session_state
ss.setdefault("stage", "setup")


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
    st.title("AI Mock Interviews")
    st.caption("A voice mock interview coach for Indian placement rounds.")
    if not settings.groq_api_key:
        st.error("GROQ_API_KEY is missing. Copy .env.example to .env and add your key from console.groq.com.")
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
        st.caption("Audio stays in this browser session only. Nothing is uploaded except to Groq for transcription and scoring.")
    if mode == "Experienced":
        st.info("Experienced mode arrives in a later phase. Questions are fresher-level for now.")
    ready = resume_file is not None and interview_format == "1-on-1"
    if st.button("Start interview", type="primary", disabled=not ready):
        with st.spinner("Reading your resume and planning questions..."):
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
        st.subheader(f"{config['company']} · {config['round']}")
        st.write(f"Candidate: {ss.profile['name']}")
        st.progress((state["index"] + 1) / len(state["plan"]), text=f"Question {state['index'] + 1} of {len(state['plan'])}")
        with st.expander("Intro benchmark"):
            for point in ss.benchmark["points"]:
                st.write(f"- {point}")
        if state["turns"]:
            last = state["turns"][-1]
            st.metric("Last answer", f"{last['score']['overall']}/10")
            st.caption(f"{last['fluency']['fillers_per_minute']} fillers/min · {last['fluency']['wpm']:.0f} wpm")
        if st.button("End interview"):
            ss.stage = "feedback"
            st.rerun()
    label = "Follow-up" if current["kind"] == "follow_up" else current["kind"].capitalize()
    st.caption(label + (f" · {current['project']}" if current.get("project") else ""))
    st.header(current["text"])
    key = f"{turn_no}:{current['text']}"
    try:
        audio = speak(current["text"], settings.tts_voice)
        first_play = key not in ss.played
        ss.played.add(key)
        st.audio(audio, format="audio/mp3", autoplay=first_play)
    except Exception as error:
        st.warning(f"Could not play the question aloud: {error}")
    recording = st.audio_input("Record your answer, then stop and submit", key=f"answer_{turn_no}")
    if st.button("Submit answer", type="primary", disabled=recording is None):
        audio_bytes = recording.getvalue()
        with st.spinner("Transcribing and evaluating..."):
            stt = transcribe(audio_bytes, settings)
            ss.state = submit_answer(app, state, stt["text"], stt["words"])
        ss.audio.append(audio_bytes)
        if ss.state.get("finished"):
            ss.stage = "feedback"
        st.rerun()


def feedback_screen():
    turns = ss.state["turns"]
    st.title("Your feedback")
    if not turns:
        st.info("No answers were recorded.")
        st.button("Start again", on_click=reset)
        return
    totals = session_score(turns)
    summary = fluency_mod.session_summary([t["fluency"] for t in turns])
    cols = st.columns(5)
    cols[0].metric("Overall", f"{totals['overall']}/10")
    cols[1].metric("Technical", totals["technical_accuracy"])
    cols[2].metric("Communication", totals["communication"])
    cols[3].metric("Structure", totals["structure"])
    cols[4].metric("Fluency", totals["fluency"], help=f"{summary['fillers_per_minute']} fillers per minute overall")
    st.subheader("Worst filler moments")
    if not summary["worst_moments"]:
        st.success("No filler clusters. Nice and clean.")
    for moment in summary["worst_moments"]:
        st.markdown(f"**Answer {moment['answer_index'] + 1}, {moment['start']:.0f}s:** {moment['text']}")
        st.caption("Fillers: " + ", ".join(moment["fillers"]))
        st.audio(ss.audio[moment["answer_index"]], format="audio/wav", start_time=int(moment["start"]))
    st.subheader("Question by question")
    for i, turn in enumerate(turns):
        score = turn["score"]
        with st.expander(f"{i + 1}. {turn['question']['text']}  ·  {score['overall']}/10"):
            st.write(f"**You said:** {turn['transcript'] or '(nothing)'}")
            evaluation = turn["evaluation"]
            st.write(f"**Verdict:** {evaluation['summary']}")
            c = st.columns(4)
            c[0].metric("Technical", score["technical_accuracy"])
            c[1].metric("Communication", score["communication"])
            c[2].metric("Structure", score["structure"])
            c[3].metric("Fluency", score["fluency"])
            if evaluation.get("intro"):
                intro = evaluation["intro"]
                st.write(f"**Intro:** structure {intro['structure']}/10, length {intro['length']}/10")
                if intro["points_missed"]:
                    st.write("Missed points: " + "; ".join(intro["points_missed"]))
            if evaluation["weak_points"]:
                st.write("**Weak or vague:** " + "; ".join(evaluation["weak_points"]))
            if evaluation["missing"]:
                st.write("**Missing:** " + "; ".join(evaluation["missing"]))
            if evaluation["model_answer"]:
                st.info(evaluation["model_answer"])
            flu = turn["fluency"]
            st.caption(
                f"{flu['filler_count']} fillers ({flu['fillers_per_minute']}/min) · {flu['wpm']:.0f} wpm · "
                f"{len(flu['long_pauses'])} long pauses"
            )
            for flag in flu["flags"]:
                st.write(f"- {flag}")
            if i < len(ss.audio):
                st.audio(ss.audio[i], format="audio/wav")
    st.button("Start a new interview", on_click=reset)


{"setup": setup_screen, "interview": interview_screen, "feedback": feedback_screen}[ss.stage]()
