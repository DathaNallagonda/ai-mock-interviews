from dataclasses import dataclass, field
from statistics import median
from typing import Any

POSE_POINTS = {
    "nose": 0,
    "left_ear": 7,
    "right_ear": 8,
    "left_shoulder": 11,
    "right_shoulder": 12,
    "left_wrist": 15,
    "right_wrist": 16,
}
FACE_POINTS = {
    "left_cheek": 234,
    "right_cheek": 454,
    "nose_tip": 1,
    "forehead": 10,
    "chin": 152,
    "eye_outer": 33,
    "eye_inner": 133,
    "iris": 468,
    "eye_outer_2": 263,
    "eye_inner_2": 362,
    "iris_2": 473,
}


@dataclass
class BodySettings:
    shoulder_tilt_max: float = 0.12
    slouch_ratio: float = 0.8
    lean_away_ratio: float = 0.8
    yaw_max: float = 0.15
    pitch_min: float = 0.35
    pitch_max: float = 0.65
    iris_max: float = 0.18
    fidget_speed: float = 0.9
    fidget_gap_seconds: float = 1.5
    fidget_window_seconds: float = 0.4
    min_visibility: float = 0.5


@dataclass
class BodyReport:
    frames: int
    posture_score: float
    eye_contact_pct: float
    slouch_pct: float
    lean_away_pct: float
    tilt_pct: float
    fidget_events: list[dict[str, Any]]
    flags: list[str] = field(default_factory=list)
    score: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


def pose_features(landmarks: list[Any]) -> dict[str, tuple[float, float, float]]:
    out = {}
    for name, index in POSE_POINTS.items():
        point = landmarks[index]
        out[name] = (float(point.x), float(point.y), float(getattr(point, "visibility", 1.0) or 0.0))
    return out


def face_features(landmarks: list[Any]) -> dict[str, float]:
    p = {name: landmarks[i] for name, i in FACE_POINTS.items() if i < len(landmarks)}
    width = max(p["right_cheek"].x - p["left_cheek"].x, 1e-6)
    height = max(p["chin"].y - p["forehead"].y, 1e-6)
    yaw = (p["nose_tip"].x - p["left_cheek"].x) / width - 0.5
    pitch = (p["nose_tip"].y - p["forehead"].y) / height
    offsets = []
    for outer, inner, iris in (("eye_outer", "eye_inner", "iris"), ("eye_outer_2", "eye_inner_2", "iris_2")):
        if iris in p:
            span = p[inner].x - p[outer].x
            if abs(span) > 1e-6:
                offsets.append((p[iris].x - p[outer].x) / span - 0.5)
    iris_offset = sum(offsets) / len(offsets) if offsets else 0.0
    return {"yaw": yaw, "pitch": pitch, "iris": iris_offset}


def _visible(pose: dict[str, tuple[float, float, float]], names: list[str], cfg: BodySettings) -> bool:
    return all(name in pose and pose[name][2] >= cfg.min_visibility for name in names)


def _shoulders(pose):
    lx, ly, _ = pose["left_shoulder"]
    rx, ry, _ = pose["right_shoulder"]
    width = max(abs(lx - rx), 1e-6)
    return width, (ly + ry) / 2, abs(ly - ry) / width


def _fidget_events(samples: list[dict[str, Any]], cfg: BodySettings) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    previous = None
    for sample in samples:
        pose = sample.get("pose")
        if not pose or not _visible(pose, ["left_shoulder", "right_shoulder"], cfg):
            previous = None
            continue
        if previous is not None:
            dt = sample["t"] - previous["t"]
            if dt < cfg.fidget_window_seconds:
                continue
            if dt <= 1.0 + cfg.fidget_window_seconds:
                width, _, _ = _shoulders(pose)
                for part in ("left_wrist", "right_wrist", "nose"):
                    a, b = previous["pose"].get(part), pose.get(part)
                    if not a or not b or min(a[2], b[2]) < cfg.min_visibility:
                        continue
                    distance = ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5 / width
                    speed = distance / dt
                    threshold = cfg.fidget_speed * (0.5 if part == "nose" else 1.0)
                    if speed > threshold:
                        label = "head" if part == "nose" else "hands"
                        last = events[-1] if events else None
                        if last and last["part"] == label and sample["t"] - last["end"] <= cfg.fidget_gap_seconds:
                            last["end"] = round(sample["t"], 2)
                        else:
                            events.append({"t": round(previous["t"], 2), "end": round(sample["t"], 2), "part": label})
        previous = sample
    return events


def analyze(samples: list[dict[str, Any]], cfg: BodySettings | None = None) -> BodyReport:
    cfg = cfg or BodySettings()
    poses = [s for s in samples if s.get("pose") and _visible(s["pose"], ["nose", "left_shoulder", "right_shoulder"], cfg)]
    faces = [s["face"] for s in samples if s.get("face")]
    if not poses and not faces:
        return BodyReport(len(samples), 0.0, 0.0, 0.0, 0.0, 0.0, [], ["Camera could not see you"], 0.0)
    slouch = lean = tilt = 0
    if poses:
        geometry = []
        for s in poses:
            width, mid_y, tilt_ratio = _shoulders(s["pose"])
            neck = (mid_y - s["pose"]["nose"][1]) / width
            geometry.append((width, neck, tilt_ratio))
        upright_neck = sorted(g[1] for g in geometry)[int(len(geometry) * 0.85)]
        typical_width = median(g[0] for g in geometry)
        for width, neck, tilt_ratio in geometry:
            slouch += neck < cfg.slouch_ratio * upright_neck
            lean += width < cfg.lean_away_ratio * typical_width
            tilt += tilt_ratio > cfg.shoulder_tilt_max
    n = max(len(poses), 1)
    slouch_pct, lean_pct, tilt_pct = (round(100 * v / n, 1) for v in (slouch, lean, tilt))
    looking = sum(
        1
        for f in faces
        if abs(f["yaw"]) <= cfg.yaw_max and cfg.pitch_min <= f["pitch"] <= cfg.pitch_max and abs(f["iris"]) <= cfg.iris_max
    )
    eye_pct = round(100 * looking / len(faces), 1) if faces else 0.0
    events = _fidget_events(samples, cfg)
    bad_posture = max(slouch_pct, lean_pct, tilt_pct)
    posture_score = round(10 * (1 - bad_posture / 100), 1) if poses else 0.0
    duration = max(samples[-1]["t"] - samples[0]["t"], 30.0) if samples else 30.0
    fidgets_per_minute = len(events) / (duration / 60)
    flags = []
    if slouch_pct >= 25:
        flags.append(f"Slouching {slouch_pct:.0f}% of the time")
    if lean_pct >= 25:
        flags.append(f"Leaning away from the camera {lean_pct:.0f}% of the time")
    if tilt_pct >= 25:
        flags.append(f"Shoulders tilted {tilt_pct:.0f}% of the time")
    if faces and eye_pct < 60:
        flags.append(f"Eye contact only {eye_pct:.0f}% of the time")
    if fidgets_per_minute > 4:
        flags.append(f"Fidgeting: {len(events)} bursts of movement" if len(events) != 1 else "Fidgeting: 1 burst of movement")
    eye_score = eye_pct / 10 if faces else posture_score
    fidget_score = max(0.0, 10 - 1.5 * max(0.0, fidgets_per_minute - 2))
    score = round(0.4 * posture_score + 0.4 * eye_score + 0.2 * fidget_score, 1)
    return BodyReport(len(samples), posture_score, eye_pct, slouch_pct, lean_pct, tilt_pct, events, flags, score)


def session_summary(reports: list[dict[str, Any]]) -> dict[str, Any] | None:
    seen = [r for r in reports if r and r.get("frames") and r.get("score")]
    if not seen:
        return None
    return {
        "score": round(sum(r["score"] for r in seen) / len(seen), 1),
        "posture_score": round(sum(r["posture_score"] for r in seen) / len(seen), 1),
        "eye_contact_pct": round(sum(r["eye_contact_pct"] for r in seen) / len(seen), 1),
        "fidget_events": sum(len(r["fidget_events"]) for r in seen),
    }
