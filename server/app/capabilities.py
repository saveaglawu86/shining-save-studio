"""Honest, machine-readable capability reporting for the production API.

A configured integration is not the same as a reachable provider or a completed
production test. This module reports configuration separately from verification.
"""
import os
import shutil
from pathlib import Path


def capability_report(output_dir=None, env=None):
    env = os.environ if env is None else env
    output = Path(output_dir or env.get("OUTPUT_DIR", "/data/output"))
    comfy_url = bool(env.get("COMFYUI_URL", "").strip())
    workflow_path = env.get("COMFYUI_WORKFLOW", "").strip()
    prompt_nodes = [x.strip() for x in env.get("COMFYUI_PROMPT_NODE_IDS", "").split(",") if x.strip()]
    workflow_exists = bool(workflow_path and Path(workflow_path).is_file())
    comfy_configured = comfy_url and workflow_exists and bool(prompt_nodes)
    ffmpeg = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
    llm_configured = bool(env.get("OPENAI_API_KEY", "").strip())
    return {
        "api": {"status": "available", "verification": "request_served"},
        "rendering": {
            "status": "available" if ffmpeg else "unavailable",
            "ffmpeg": bool(shutil.which("ffmpeg")),
            "ffprobe": bool(shutil.which("ffprobe")),
            "verification": "binary_presence_check" if ffmpeg else "not_available",
        },
        "cinematic_generation": {
            "status": "configured" if comfy_configured else "not_configured",
            "provider": "ComfyUI" if comfy_configured else None,
            "workflow_file_present": workflow_exists,
            "positive_prompt_nodes_present": bool(prompt_nodes),
            "remote_provider_reachable": None,
            "verification": "configuration_only" if comfy_configured else "not_configured",
            "note": "Configuration is not proof that the remote provider is reachable or that a render will succeed.",
        },
        "script_generation": {
            "status": "llm_configured" if llm_configured else "template_fallback",
            "provider": "OpenAI-compatible" if llm_configured else "built-in template",
            "verification": "configuration_only" if llm_configured else "local_fallback_available",
        },
        "narration": {
            "status": "provider_options_installed",
            "providers": ["edge-tts", "gTTS"],
            "verification": "not_live_tested",
        },
        "storage": {
            "status": "local_filesystem",
            "output_directory": str(output),
            "directory_exists": output.exists(),
            "durability": "not_verified",
            "note": "A persistent mounted volume is required for durable hosted media.",
        },
        "job_queue": {
            "status": "sqlite_leased_worker",
            "durable": True,
            "durable_queue": True,
            "worker_leases": True,
            "restart_recovery": True,
            "multi_replica_safe": False,
        },
        "media_intake": {"status": "available", "upload_api": True, "project_scoped": True},
        "technical_media_probe": {
            "status": "available",
            "images": "Pillow metadata when file is readable",
            "audio_video": "ffprobe metadata when ffprobe is installed",
            "semantic_understanding": "not_implemented",
        },
        "transcription": {"status": "not_implemented"},
        "shot_planning": {"status": "available", "method": "deterministic_script_director"},
        "editable_timeline": {"status": "basic_edit_decision_list", "visual_editor": "not_implemented"},
        "quality_control": {"status": "basic_output_file_check_only"},
        "publishing": {"status": "not_implemented"},
        "analytics": {"status": "not_implemented"},
    }
