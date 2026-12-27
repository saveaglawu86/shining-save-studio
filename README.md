# Shining Save Studio

Mobile-first installable documentary production workspace with an optional Python cloud production service.

## Existing studio
- Local documentary projects, research notes, evidence register, script editor, storyboard, production checklist, captions, YouTube release preparation and JSON backup/import.
- Browser-native analysis, structured drafting, SVG artwork, device speech, microphone recording and local WebM rendering.
- Mobile-first PWA and offline shell.

## Integrated cloud production engine
The AI Engine tab now includes a connector to the Python FastAPI service in `server/`. It can research a topic, draft a script, generate designed 16:9 graphic scene cards, synthesize speech and assemble a narrated MP4 with FFmpeg. This is a hybrid automated production pipeline, not a fully autonomous reasoning agent. Scene artwork is graphic design, not AI-generated photography or video footage.

### Deploy backend
1. Deploy the repository using `server/Dockerfile` with repository root as the Docker build context, or use the `server/render.yaml` blueprint.
2. The free blueprint uses ephemeral storage at `/data`; downloaded videos and the SQLite job history can disappear when the host restarts or redeploys. For dependable production, attach persistent storage at `/data` (which may require a paid plan). FFmpeg is installed by the Dockerfile.
3. Set `ENGINE_API_TOKEN` to a strong secret and `ALLOWED_ORIGINS` to the exact GitHub Pages origin where the PWA is hosted.
4. Optionally set `OPENAI_API_KEY`, `LLM_ENDPOINT` and `LLM_MODEL` in the hosting provider's secret manager. Without a key, template scriptwriting is used. OpenAI API billing is separate from ChatGPT.
5. In the Studio's AI Engine tab, enter the deployed HTTPS API URL and token, check the connection, then submit a topic.

The blueprint is a deployment configuration, not a live deployment. Review hosting plan and persistent-disk pricing before creating resources. GitHub Pages hosts only the frontend; it cannot run FastAPI.

### Limitations before public production use
- Job status is held in process memory and resets on server restart; completed files remain on persistent disk. Add a database/queue before scaling or requiring durable job history.
- Protect the API with a private token. Restrict CORS to the exact PWA origin. Never put the LLM API key in browser code or this public repository.
- Research results are search leads and must be independently verified; this system does not fact-check claims.
- TTS requires outbound internet. Failed TTS now fails the job rather than silently creating a video with no speech.
- No AI image/video generation, transcription, YouTube upload or multi-agent autonomous planning is claimed.

## Checks
GitHub Actions runs JavaScript syntax checks and browser-studio smoke tests. Python backend tests and container deployment still need to be run in a real CI/deployment environment.


## AI-first production studio redesign

The target architecture and implementation plan are documented separately. These are design specifications; they do not imply that the proposed services or workflows have already been implemented or deployed.

- [Production studio architecture](docs/architecture/PRODUCTION_STUDIO_ARCHITECTURE.md)
- [Implementation roadmap](docs/architecture/IMPLEMENTATION_ROADMAP.md)
- [Production API and timeline contracts](docs/architecture/PRODUCTION_API_CONTRACTS.md)

The redesign supports both faceless AI-led production and presenter/footage-led editing, with Content Pillars metadata, universal media intake, durable orchestration, provider adapters, editable timelines, quality checks and human approval before release.
