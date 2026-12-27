"""Best-effort technical probing for uploaded media.

This extracts file-level metadata only. It does not claim semantic AI
understanding (for example, identifying people, objects, scenes or speech).
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path


def _rate(value):
    try:
        numerator, denominator = value.split("/", 1)
        denominator = float(denominator)
        return round(float(numerator) / denominator, 4) if denominator else None
    except (AttributeError, ValueError, ZeroDivisionError):
        return None


def probe_media(path, kind):
    path = Path(path)
    result = {"status": "not_applicable"}
    if kind == "image":
        try:
            from PIL import Image
            with Image.open(path) as image:
                result = {
                    "status": "complete",
                    "format": image.format,
                    "width": image.width,
                    "height": image.height,
                    "mode": image.mode,
                }
        except Exception as exc:
            result = {"status": "unavailable", "reason": "image_probe_failed",
                      "detail": str(exc)[:240]}
        return result

    if kind not in ("video", "audio"):
        return result

    executable = shutil.which("ffprobe")
    if not executable:
        return {"status": "unavailable", "reason": "ffprobe_not_installed"}

    try:
        completed = subprocess.run(
            [
                executable, "-v", "error",
                "-show_entries",
                "format=duration,format_name,size,bit_rate:"
                "stream=index,codec_type,codec_name,width,height,r_frame_rate,"
                "sample_rate,channels,channel_layout",
                "-of", "json", str(path),
            ],
            check=True, capture_output=True, text=True, timeout=30,
        )
        payload = json.loads(completed.stdout or "{}")
        streams = []
        for stream in payload.get("streams", []):
            item = {key: stream[key] for key in (
                "index", "codec_type", "codec_name", "width", "height",
                "sample_rate", "channels", "channel_layout"
            ) if key in stream}
            if "r_frame_rate" in stream:
                item["frame_rate"] = _rate(stream["r_frame_rate"])
            streams.append(item)
        fmt = payload.get("format", {})
        metadata = {
            "status": "complete",
            "format": fmt.get("format_name"),
            "duration_seconds": float(fmt["duration"]) if fmt.get("duration") else None,
            "bit_rate": int(fmt["bit_rate"]) if fmt.get("bit_rate") else None,
            "streams": streams,
        }
        video_streams = [s for s in streams if s.get("codec_type") == "video"]
        audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
        if video_streams:
            metadata["width"] = video_streams[0].get("width")
            metadata["height"] = video_streams[0].get("height")
            metadata["frame_rate"] = video_streams[0].get("frame_rate")
        if audio_streams:
            metadata["audio_channels"] = audio_streams[0].get("channels")
            metadata["sample_rate"] = audio_streams[0].get("sample_rate")
        return metadata
    except subprocess.TimeoutExpired:
        return {"status": "unavailable", "reason": "probe_timeout"}
    except (subprocess.CalledProcessError, json.JSONDecodeError, OSError, ValueError) as exc:
        return {"status": "unavailable", "reason": "probe_failed",
                "detail": str(exc)[:240]}
