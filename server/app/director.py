"""Provider-neutral documentary shot planning and a simple edit decision list.

The first director is deterministic: it structures existing script material into
shot instructions. It does not claim to generate new factual research or use an
AI model to understand footage.
"""
from __future__ import annotations


CAMERA_PLAN = [
    ("wide_establishing", "slow_aerial_drift"),
    ("medium_documentary", "slow_push_in"),
    ("close_detail", "gentle_lateral_track"),
    ("wide_context", "steady_pan"),
    ("medium_human_scale", "slow_pull_back"),
]


def _duration(text):
    words = len((text or "").split())
    return round(max(4.0, min(18.0, words / 2.4)), 2)


def build_shot_plan(topic, script):
    """Return ordered shot instructions and a timeline-shaped edit decision list."""
    sections = script.get("sections") or []
    material = [
        ("Opening", script.get("hook", ""), f"Establish the tropical setting and introduce {topic}.", "opening"),
    ]
    for section in sections:
        material.append((
            str(section.get("title") or "Documentary scene"),
            str(section.get("narration") or ""),
            str(section.get("visual_prompt") or f"Documentary visuals illustrating {topic}."),
            "body",
        ))
    material.append((
        "Closing", script.get("cta", ""),
        f"Conclude the documentary on a memorable, relevant image connected to {topic}.",
        "closing",
    ))

    shots = []
    timeline = []
    cursor = 0.0
    for index, item in enumerate(material):
        title, narration, visual_intent, role = item
        shot_type, camera_motion = CAMERA_PLAN[index % len(CAMERA_PLAN)]
        duration = _duration(narration)
        shot_id = f"shot_{index + 1:03d}"
        shot = {
            "id": shot_id,
            "position": index,
            "role": role,
            "title": title,
            "narration": narration,
            "visual_intent": visual_intent,
            "shot_type": shot_type,
            "camera_motion": camera_motion,
            "estimated_duration_seconds": duration,
            "generation_prompt": (
                "Create a coherent photorealistic documentary shot. "
                + visual_intent + " Subject: " + topic + ". "
                + "Shot framing: " + shot_type.replace("_", " ") + ". "
                + "Camera: " + camera_motion.replace("_", " ") + ". "
                + "Natural light, credible geography, observational documentary style, "
                "realistic textures, 16:9."
            ),
        }
        shots.append(shot)
        timeline.append({
            "clip_id": shot_id,
            "track": "V1",
            "narration_track": "A1",
            "start_seconds": round(cursor, 2),
            "end_seconds": round(cursor + duration, 2),
            "duration_seconds": duration,
            "visual_asset": None,
            "narration_text": narration,
        })
        cursor += duration

    return {
        "version": 1,
        "planning_method": "deterministic_script_director",
        "shots": shots,
        "edit_decision_list": {
            "version": 1,
            "frame_rate": 30,
            "aspect_ratio": "16:9",
            "tracks": ["V1", "A1"],
            "clips": timeline,
            "estimated_duration_seconds": round(cursor, 2),
            "editable": True,
        },
    }
