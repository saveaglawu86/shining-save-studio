# Shining Save Studio — Production API

This is an optional cloud backend for the existing GitHub Pages PWA. The browser app remains usable without it.

## Local run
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
Deploy the repository's `server/Dockerfile` using the repository root as Docker context. It installs FFmpeg and stores MP4 output under `/data/output`. The included free blueprint has ephemeral storage: files and SQLite job history can be lost on restart/redeploy. For durable video files, attach persistent disk storage at `/data`, which may require a paid hosting plan. Set `ENGINE_API_TOKEN` to a long random secret and `ALLOWED_ORIGINS` to the exact published PWA origin. Set `OPENAI_API_KEY` only in the hosting provider's secret manager if paid LLM scriptwriting is desired. Without it, the template writer runs. API billing is separate from ChatGPT.

The provided `render.yaml` is a deployment blueprint, not a deployed service. Review the service plan and disk costs before creating it.

## API
- `GET /api/health`
- `POST /api/produce` JSON: `{"topic":"..."}`
- `GET /api/jobs/{job_id}`
- `GET /api/download/{job_id}`

Send `Authorization: Bearer YOUR_ENGINE_API_TOKEN` to protected endpoints when a token is configured. Jobs are currently held in process memory; restart clears job status. Completed MP4 files remain on the mounted disk. For multiple replicas or durable job history, add Redis/queue and database storage before scaling.
