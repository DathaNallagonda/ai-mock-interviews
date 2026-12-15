from types import SimpleNamespace

from mockint.body import analyze, face_features, session_summary


def pose(nose_y=0.3, shoulder_y=0.6, width=0.3, tilt=0.0, wrist=(0.4, 0.9), visible=1.0):
    left = 0.5 + width / 2
    right = 0.5 - width / 2
    return {
        "nose": (0.5, nose_y, visible),
        "left_ear": (0.55, nose_y, visible),
        "right_ear": (0.45, nose_y, visible),
        "left_shoulder": (left, shoulder_y + tilt / 2, visible),
        "right_shoulder": (right, shoulder_y - tilt / 2, visible),
        "left_wrist": (wrist[0] + 0.2, wrist[1], visible),
        "right_wrist": (wrist[0], wrist[1], visible),
    }


def looking(yaw=0.0, pitch=0.5, iris=0.0):
    return {"yaw": yaw, "pitch": pitch, "iris": iris}


def frames(n, make_pose, make_face, step=0.2):
    return [{"t": round(i * step, 2), "pose": make_pose(i), "face": make_face(i)} for i in range(n)]


def test_good_posture_and_eye_contact_scores_high():
    report = analyze(frames(50, lambda i: pose(), lambda i: looking()))
    assert report.posture_score == 10.0
    assert report.eye_contact_pct == 100.0
    assert report.fidget_events == []
    assert report.score >= 9.5
    assert report.flags == []


def test_slouch_detected_when_head_drops_toward_shoulders():
    samples = frames(50, lambda i: pose(nose_y=0.3 if i < 20 else 0.48), lambda i: looking())
    report = analyze(samples)
    assert report.slouch_pct == 60.0
    assert any("Slouching" in f for f in report.flags)


def test_looking_away_lowers_eye_contact():
    samples = frames(40, lambda i: pose(), lambda i: looking(yaw=0.3) if i % 2 else looking())
    report = analyze(samples)
    assert report.eye_contact_pct == 50.0
    assert any("Eye contact" in f for f in report.flags)


def test_fidgeting_hands_are_grouped_into_events():
    def moving(i):
        if 10 <= i < 20:
            return pose(wrist=(0.3 + 0.15 * (i % 4), 0.8))
        return pose()

    report = analyze(frames(60, moving, lambda i: looking()))
    assert len(report.fidget_events) == 1
    assert report.fidget_events[0]["part"] == "hands"
    assert report.fidget_events[0]["t"] >= 1.8


def test_no_person_in_frame():
    report = analyze([{"t": 0.0, "pose": None, "face": None}, {"t": 0.2, "pose": None, "face": None}])
    assert report.score == 0.0
    assert report.flags == ["Camera could not see you"]


def test_face_features_from_landmarks():
    points = [SimpleNamespace(x=0.5, y=0.5) for _ in range(478)]
    points[234] = SimpleNamespace(x=0.3, y=0.5)
    points[454] = SimpleNamespace(x=0.7, y=0.5)
    points[1] = SimpleNamespace(x=0.5, y=0.5)
    points[10] = SimpleNamespace(x=0.5, y=0.2)
    points[152] = SimpleNamespace(x=0.5, y=0.8)
    points[33], points[133], points[468] = SimpleNamespace(x=0.35, y=0.4), SimpleNamespace(x=0.45, y=0.4), SimpleNamespace(x=0.4, y=0.4)
    points[263], points[362], points[473] = SimpleNamespace(x=0.65, y=0.4), SimpleNamespace(x=0.55, y=0.4), SimpleNamespace(x=0.6, y=0.4)
    f = face_features(points)
    assert abs(f["yaw"]) < 1e-9
    assert abs(f["pitch"] - 0.5) < 1e-9
    assert abs(f["iris"]) < 1e-9


def test_session_summary_skips_missing_reports():
    good = analyze(frames(20, lambda i: pose(), lambda i: looking())).to_dict()
    assert session_summary([None, good])["eye_contact_pct"] == 100.0
    assert session_summary([None]) is None
