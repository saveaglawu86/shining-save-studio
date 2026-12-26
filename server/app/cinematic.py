"""ComfyUI-compatible cinematic scene provider.

The provider talks to a separately hosted ComfyUI server. ComfyUI runs the
selected open-weight image/video workflow; this service handles orchestration,
prompt injection, polling and downloading generated assets.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from urllib.parse import urljoin

import requests


class CinematicProviderError(RuntimeError):
    pass


class ComfyUIProvider:
    def __init__(self, base_url=None, workflow_path=None, timeout=None):
        self.base_url = (base_url or os.getenv("COMFYUI_URL", "")).strip().rstrip("/") + "/"
        self.workflow_path = workflow_path or os.getenv("COMFYUI_WORKFLOW", "")
        self.timeout = int(timeout or os.getenv("COMFYUI_TIMEOUT", "900"))
        self.poll_interval = float(os.getenv("COMFYUI_POLL_INTERVAL", "2"))
        self.prompt_node_ids = [x.strip() for x in os.getenv("COMFYUI_PROMPT_NODE_IDS", "").split(",") if x.strip()]
        self.prompt_input = os.getenv("COMFYUI_PROMPT_INPUT", "text")
        self.session = requests.Session()
        api_key = os.getenv("COMFYUI_API_KEY", "").strip()
        if api_key:
            self.session.headers["Authorization"] = f"Bearer {api_key}"

    @property
    def configured(self):
        return bool(self.base_url.strip("/") and self.workflow_path and self.prompt_node_ids and Path(self.workflow_path).is_file())

    @staticmethod
    def inject_prompt(workflow, prompt, node_ids=None, input_name="text"):
        """Return a fresh workflow with prompt text inserted into configured nodes."""
        graph = json.loads(json.dumps(workflow))
        selected = set(node_ids or [])
        if not selected:
            raise CinematicProviderError(
                "Set COMFYUI_PROMPT_NODE_IDS to the positive prompt node ID(s) from your API workflow. "
                "This prevents overwriting negative prompts or unrelated text nodes."
            )
        changed = 0
        for node_id, node in graph.items():
            if str(node_id) not in selected:
                continue
            inputs = node.get("inputs", {})
            if input_name in inputs and (
                node.get("class_type") in {"CLIPTextEncode", "CLIPTextEncodeSDXL", "TextEncodeQwenImageEdit"}
            ):
                inputs[input_name] = prompt
                changed += 1
        if changed == 0:
            raise CinematicProviderError(
                "No prompt input was found in the ComfyUI workflow. Set COMFYUI_PROMPT_NODE_IDS "
                "and COMFYUI_PROMPT_INPUT to match your workflow."
            )
        return graph

    def _url(self, path):
        return urljoin(self.base_url, path.lstrip("/"))

    def generate_scene(self, prompt, output_dir, scene_index):
        if not self.configured:
            raise CinematicProviderError("ComfyUI is not configured. Set COMFYUI_URL and COMFYUI_WORKFLOW.")
        try:
            workflow = json.loads(Path(self.workflow_path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise CinematicProviderError(f"Could not read ComfyUI workflow: {exc}") from exc
        graph = self.inject_prompt(workflow, prompt, self.prompt_node_ids, self.prompt_input)
        try:
            response = self.session.post(self._url("/prompt"), json={"prompt": graph}, timeout=60)
            response.raise_for_status()
            prompt_id = response.json()["prompt_id"]
        except (requests.RequestException, ValueError, KeyError) as exc:
            raise CinematicProviderError(f"ComfyUI could not queue the scene: {exc}") from exc

        deadline = time.monotonic() + self.timeout
        history = None
        while time.monotonic() < deadline:
            try:
                response = self.session.get(self._url(f"/history/{prompt_id}"), timeout=30)
                response.raise_for_status()
                payload = response.json()
                history = payload.get(prompt_id) or payload.get(str(prompt_id))
                if history and history.get("outputs"):
                    break
                if history and history.get("status", {}).get("status_str") == "error":
                    raise CinematicProviderError("ComfyUI reported a workflow execution error.")
            except requests.RequestException as exc:
                raise CinematicProviderError(f"ComfyUI status check failed: {exc}") from exc
            time.sleep(self.poll_interval)
        else:
            raise CinematicProviderError(f"ComfyUI scene generation timed out after {self.timeout} seconds.")

        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        candidates = []
        for node_output in history.get("outputs", {}).values():
            for key in ("videos", "gifs", "images"):
                for item in node_output.get(key, []):
                    if item.get("filename"):
                        candidates.append(item)
        if not candidates:
            raise CinematicProviderError(
                "The ComfyUI workflow finished but returned no video/image files. "
                "Ensure its final output node saves a video or image."
            )

        # Prefer a real video over a still image when a workflow emits both.
        candidates.sort(key=lambda item: Path(item["filename"]).suffix.lower() not in
                        {".mp4", ".webm", ".mov", ".mkv"})
        item = candidates[0]
        params = {
            "filename": item["filename"],
            "subfolder": item.get("subfolder", ""),
            "type": item.get("type", "output"),
        }
        try:
            response = self.session.get(self._url("/view"), params=params, timeout=180)
            response.raise_for_status()
        except requests.RequestException as exc:
            raise CinematicProviderError(f"Could not download the generated scene: {exc}") from exc
        suffix = Path(item["filename"]).suffix.lower() or ".png"
        if suffix not in {".mp4", ".webm", ".mov", ".mkv", ".png", ".jpg", ".jpeg", ".webp"}:
            raise CinematicProviderError(f"Unsupported ComfyUI output format: {suffix}")
        target = output_dir / f"scene_{scene_index:02d}{suffix}"
        target.write_bytes(response.content)
        if target.stat().st_size < 1024:
            target.unlink(missing_ok=True)
            raise CinematicProviderError("ComfyUI returned an empty scene file.")
        kind = "video" if suffix in {".mp4", ".webm", ".mov", ".mkv"} else "image"
        return {"path": str(target), "kind": kind, "provider": "comfyui"}
