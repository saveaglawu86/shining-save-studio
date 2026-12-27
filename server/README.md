# Shining Save Studio — Production API

Optional cloud backend for the Shining Save Studio PWA. It supports a real cinematic-generation path through a separately hosted **ComfyUI** server, while retaining a graphic fallback so the production pipeline can still be tested without a GPU model host.

## Capability reporting

- `GET /api/health` is a compact liveness/configuration check.
- `GET /api/capabilities` returns a machine-readable inventory of available, configured and not-yet-implemented production capabilities.

The capability report deliberately distinguishes **configuration** from **live verification**. For example, a ComfyUI URL, workflow file and prompt-node configuration can be present while the remote GPU service is unreachable. The API reports that as configured, not as a verified working video generator. Storage durability is also not inferred merely because an output directory exists.

The report identifies the SQLite leased worker as durable for a single host, but not safe for multiple replicas. Media intake, transcription, editable timeline, publishing and analytics are not implemented yet. This endpoint is intended to let the PWA and operators show the actual state instead of implying that planned features already work.

## Cinematic generation (open-source path)

The backend can send scene prompts to ComfyUI, wait for each workflow, download the generated scene assets, add the documentary narration, and assemble the result into an MP4.

1. Run ComfyUI on a GPU machine or GPU hosting service.
2. Install/load an image- or video-generation workflow and its model weights in ComfyUI. The workflow must be exported in **API format**.
3. Put the exported workflow JSON somewhere accessible to the backend, for example `/app/workflows/wan-video-api.json`.
4. Configure the environment variables below. Set `COMFYUI_PROMPT_NODE_IDS` to the positive prompt text node ID(s) in the exported workflow. This is required so negative prompts and unrelated text inputs are never overwritten. Set `COMFYUI_PROMPT_INPUT` if the workflow uses a prompt input name other than `text`.
5. The final ComfyUI output node must save an image or video. Video outputs are preferred when a workflow returns both.

| Variable | Purpose |
|---|---|
| `COMFYUI_URL` | Base URL of the ComfyUI API server, e.g. `http://gpu-host:8188` |
| `COMFYUI_WORKFLOW` | Absolute path to exported API workflow JSON |
| `COMFYUI_PROMPT_NODE_IDS` | Required comma-separated positive prompt node IDs |
| `COMFYUI_PROMPT_INPUT` | Prompt input name; defaults to `text` |
| `COMFYUI_TIMEOUT` | Per-scene generation timeout in seconds; defaults to 900 |
| `COMFYUI_POLL_INTERVAL` | Poll interval in seconds; defaults to 2 |
| `COMFYUI_API_KEY` | Optional bearer token if the ComfyUI gateway requires one |

**Recommended starting workflow:** [Wan2.2 TI2V 5B official ComfyUI template](https://raw.githubusercontent.com/Comfy-Org/workflow_templates/refs/heads/main/templates/video_wan2_2_5B_ti2v.json). In the standard template, the positive prompt node is ID `6` (verify this in your exported API workflow); set `COMFYUI_PROMPT_NODE_IDS=6`. ComfyUI's guide says the 5B workflow can fit on an 8 GB VRAM GPU with native offloading, although generation can be slow. The model targets 720p/24fps and uses the Apache-2.0 Wan2.2 model license. Larger A14B workflows require substantially more memory. HunyuanVideo is another open-weight option, but its published requirements are very high (45–60 GB GPU memory for listed settings). Check the exact model card, license and GPU requirements before deployment.

- Wan2.2: https://github.com/Wan-Video/Wan2.2
- ComfyUI: https://github.com/comfyanonymous/ComfyUI
- HunyuanVideo: https://github.com/Tencent-Hunyuan/HunyuanVideo

The production API does **not** bundle multi-gigabyte model weights or install ComfyUI inside the lightweight web container. The model runs on the ComfyUI host; this backend orchestrates it. This keeps the app container small and lets you replace the model/workflow without rewriting the production pipeline. GPU hosting may cost money; open-source software does not make GPU compute free.

If ComfyUI is not configured, the backend clearly reports `graphic-fallback` and uses its original title-card renderer. It must not label that output as cinematic AI footage.

## Local backend run

```bash
cd server
python -m venv .venv
# activate the environment, then:
pip install -r requirements.txt
# Install ffmpeg and ffprobe on the host.
export OUTPUT_DIR=./output
export ALLOWED_ORIGINS=http://localhost:8000
export ENGINE_API_TOKEN=choose-a-long-random-secret
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## Deployment

Deploy `server/Dockerfile` with the repository root as Docker context. It installs FFmpeg and stores MP4 output under `/data/output`. The included free blueprint has ephemeral storage: files and SQLite job history can be lost on restart/redeploy. For durable video files, attach persistent disk storage at `/data`, which may require a paid hosting plan. Set `ENGINE_API_TOKEN` to a long random secret and `ALLOWED_ORIGINS` to the exact published PWA origin. Keep any LLM or ComfyUI gateway credentials in the hosting provider's secret manager.

The provided `render.yaml` is a deployment blueprint, not a deployed service. Review hosting and GPU costs before creating services.

## API

- `GET /api/health`
- `GET /api/capabilities` — honest capability/configuration report.
- `POST /api/produce` JSON: `{"topic":"..."}`
- `GET /api/jobs/{job_id}`
- `GET /api/download/{job_id}`

Send `Authorization: Bearer YOUR_ENGINE_API_TOKEN` when a token is configured. Jobs and worker leases are persisted in SQLite. The worker recovers interrupted jobs after a lease expires. This remains a single-host design; do not run multiple replicas against separate local disks or treat SQLite as a distributed queue.

## Production coordinator (Phase 1 foundation)

The API now has a SQLite-backed project/job coordinator and leased worker for local and single-host deployments.

- `POST /api/projects` creates a project with a production mode (`faceless`, `presenter`, `hybrid`, `footage_edit`) and Content Pillar (`love_the_tropics`, `protect_the_tropics`, `crossover`).
- `GET /api/projects` and `GET /api/projects/{project_id}` list and inspect projects.
- `POST /api/projects/{project_id}/assets` accepts one multipart `file` upload; `GET /api/projects/{project_id}/assets` lists project media; `GET /api/assets/{asset_id}/download` downloads a stored asset.\n- `POST /api/projects/{project_id}/jobs` creates a production job. The first executable workflow is `topic_to_documentary`; other workflow names are intentionally rejected until their workers exist.
- `GET /api/jobs/{job_id}` returns status, stage, progress and append-only event history.
- `POST /api/jobs/{job_id}/retry` retries a failed or needs-input job and increments its attempt.
- `POST /api/jobs/{job_id}/cancel` cancels a job that has not reached a terminal state.
- Optional `idempotency_key` prevents a repeated client submission from creating a second job for the same project.

Uploaded media is stored beneath `ASSET_DIR` (default: `/data/assets`) using generated storage keys, with file size, SHA-256, MIME type and original filename recorded in the SQLite `assets` table. Image dimensions/format are extracted with Pillow when readable; audio/video technical metadata (duration, codecs, dimensions, frame rate and audio stream details) is extracted with `ffprobe` when installed. Probe failures do not block intake, and semantic scene/object/speech understanding is not yet implemented. The default upload limit is 250 MiB; override it with `MAX_UPLOAD_BYTES`. Supported extensions include common JPEG/PNG/WebP/GIF images, MP4/MOV/WebM/MKV video, MP3/WAV/M4A/AAC/OGG audio, PDF/TXT documents and SRT/VTT subtitles. Uploads are streamed in chunks and written atomically. Mount `/data` on persistent storage to retain both assets and metadata.\n\nThe coordinator persists projects, job state, attempts, events and worker leases in `COORDINATOR_DB_PATH` (default: `/data/studio.sqlite3`). SQLite WAL mode is enabled. Set this path on persistent storage if job history must survive host replacement. The worker polls queued jobs, atomically claims them, renews a lease during execution, and recovers jobs whose worker lease expires or disappears after a restart.

**Important deployment boundary:** this is a durable single-host queue, not a distributed queue. SQLite and local output storage are not multi-replica safe. A production multi-host deployment still needs shared PostgreSQL, a distributed queue/worker system, object storage and deployment-level concurrency controls. Local output files also need persistent disk if generated videos must survive host replacement.

The production pipeline now creates a structured shot plan from the generated script (opening, body and closing shots, framing, camera movement and estimated duration) and writes `director.json` plus an editable JSON `timeline.json` edit decision list alongside the render. This is deterministic script-to-shot planning; a visual timeline editor and semantic analysis of uploaded footage are not yet implemented.

The legacy `POST /api/produce` endpoint remains available and now creates a project and coordinated job behind the scenes.
