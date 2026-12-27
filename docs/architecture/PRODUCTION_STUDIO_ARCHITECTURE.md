# Save the Tropics — AI-First Production Studio Architecture

**Status:** Proposed target architecture  
**Repository baseline:** `main` at `155f6e2f41bfb99118df97f33fb7fe361359e6f1`  
**Design principle:** Preserve the working studio; replace the topic-only pipeline with a modular, media-aware production system.

## 1. Product objective

Build an AI-first media studio that can take any combination of:
- a topic or creative brief;
- a research pack or reference URLs;
- a supplied script;
- photographs, video clips, audio recordings and presenter footage;
- brand and episode instructions;

…and produce an editable, reviewable, finished video package.

It must support two production modes without separate products:

1. **Faceless / AI-led:** research and script generation, generated or licensed visuals, narration, graphics, sound design and editing.
2. **Presenter / footage-led:** uploaded presenter footage, B-roll, photographs, scripts and recorded audio, with AI assisting ingest, transcription, selects, assembly, captions, graphics, sound and finishing.

The owner remains the editorial decision-maker. AI may automate production work, but publishing is gated by human approval.

## 2. Product principles

- **One studio, multiple workflows:** topic-to-film and footage-to-film share the same project, asset, timeline and export model.
- **Content Pillars are first-class metadata:** every project can belong to the personal/lifestyle world, environmental/protection world, both, or a deliberate crossover.
- **Provider independence:** models and vendors sit behind adapters. Replacing a generator must not require rewriting orchestration.
- **Honest provenance:** every asset is labelled as user-supplied, generated, licensed, stock, or derived; never call graphic fallback imagery cinematic generated footage.
- **Human approval:** approve the brief, script, rough cut and final export at configurable checkpoints.
- **Recoverable jobs:** long-running generation and rendering must survive API restarts and retry safely.
- **Mobile-first control surface:** the phone can start jobs, upload media, review cuts and approve exports; heavy rendering happens in cloud workers.
- **Cost visibility:** estimate and record model, GPU, storage and rendering costs before expensive steps.
- **No silent failure:** missing media, provider errors, failed speech generation and render failures are visible and actionable.

## 3. Target system

```text
Mobile/Web Studio (PWA)
  |  projects, briefs, uploads, review, approvals, exports
  v
FastAPI Application
  |-- Auth / project API
  |-- Media intake API
  |-- Production API
  |-- Review & approval API
  |-- Provider / capability registry
  |
  +--> PostgreSQL (projects, assets, jobs, events, approvals)
  +--> S3-compatible object storage (originals, proxies, generated assets, exports)
  +--> Redis (queue, locks, progress events)
             |
             v
       Orchestrator / Workflow Worker
          |-- Research & evidence agent
          |-- Story / script agent
          |-- Director / shot-planning agent
          |-- Asset planner & retrieval agent
          |-- Image / video generation adapters
          |-- Speech / voice adapter
          |-- Transcription & alignment adapter
          |-- Edit decision / timeline builder
          |-- FFmpeg render worker
          |-- Quality-control worker
          |
          v
       Reviewable project timeline + export package
```

### Deployment boundaries

- **PWA hosting** serves the user interface only; it does not run Python jobs or render video.
- **API service** validates requests, manages project state and creates jobs. It should not perform long video renders inside request handlers.
- **Worker service** executes asynchronous workflows and FFmpeg rendering.
- **GPU generation service** is an optional external ComfyUI-compatible endpoint. Model weights are not bundled into the lightweight API container.
- **PostgreSQL, Redis and object storage** are separate services with persistent storage and backups.

For a small first deployment, these may be hosted on a modest application platform plus an S3-compatible storage service. GPU generation should remain optional and disabled until its cost and reliability are tested.

## 4. Core domain model

Use stable IDs and explicit relationships. The following are logical entities, not a requirement to create every table in the first migration.

| Entity | Purpose | Key fields |
|---|---|---|
| Project | One episode or production | id, title, pillar, mode, status, brand_profile_id |
| Brief | Creative instructions | project_id, topic, audience, format, duration, tone, constraints |
| Asset | Any input or output media | id, project_id, kind, origin, storage_key, mime_type, duration, checksum, metadata |
| ResearchSource | Evidence and citations | project_id, url, publisher, accessed_at, excerpt, verification_status |
| ScriptVersion | Script revisions | project_id, version, body, status, created_at |
| Scene | Planned editorial unit | project_id, order, purpose, narration, visual_intent, duration |
| Shot | One planned or captured shot | scene_id, source_asset_id, generation_prompt, status |
| Timeline | Ordered edit instructions | project_id, version, tracks, clips, transitions, audio_mix |
| ProductionJob | Durable workflow execution | id, project_id, workflow, status, progress, attempt, error |
| JobEvent | Auditable progress | job_id, stage, message, timestamp, data |
| Approval | Human decision | project_id, stage, decision, notes, decided_at |
| Export | Rendered deliverable | project_id, asset_id, profile, qc_status, checksum |

### Project modes

- `faceless`: no presenter footage required.
- `presenter`: presenter footage or recorded narration is central.
- `hybrid`: presenter footage plus generated, stock or supplied supporting visuals.
- `footage_edit`: supplied media and supplied script are the primary inputs.

### Content Pillars metadata

- `love_the_tropics`: exploration, sightseeing, sailing, holidays, food, culture, lifestyle, destinations, adventure and tropical nature appreciation.
- `protect_the_tropics`: forests, oceans, coasts, rivers, wetlands, wildlife, climate, pollution, environmental accountability, restoration, communities and conservation science.
- `crossover`: intentionally connects experiencing the tropics with protecting it.

Pillar tags guide discovery and editorial framing; they must not restrict the subject universe.

## 5. Production orchestration

The orchestrator owns a durable workflow state machine. Each stage reads explicit inputs, writes outputs and emits events. It must not rely on one long-running HTTP request.

### Canonical workflow

1. **Intake** — validate brief and uploaded files; create project and asset records.
2. **Preflight** — inspect media with FFprobe; validate codecs, duration, dimensions, audio tracks and file limits; create proxies where needed.
3. **Research** — gather sources and evidence. Mark unverified claims; require citations for factual documentary claims.
4. **Editorial plan** — choose format, audience, narrative angle and story structure.
5. **Script** — draft or import; preserve user-supplied wording and mark AI edits.
6. **Approval: script** — optional but recommended before expensive visual generation.
7. **Director plan** — break script into scenes and shots; specify visual purpose, duration, aspect ratio and continuity references.
8. **Asset plan** — match existing footage first, then user images, approved stock, generated assets and designed graphics according to project settings.
9. **Asset production** — generate only missing shots; run TTS or use supplied voice; transcribe and align speech.
10. **Edit decision list** — produce a structured timeline, not a flattened video. Keep source references, trim points, overlays and audio lanes editable.
11. **Rough cut render** — low-resolution preview for review.
12. **Approval: rough cut** — accept, request changes or edit the timeline.
13. **Final render** — render selected output profiles using FFmpeg.
14. **Quality control** — inspect file integrity, black/silent gaps, clipping, loudness, subtitle timing, aspect ratio, duration and missing media.
15. **Approval: final** — human sign-off before publishing.
16. **Delivery** — MP4, captions, thumbnail, title/description suggestions, source/evidence manifest and project backup.

### State machine

`draft → queued → running → awaiting_approval → running → rendering → quality_check → ready_for_release → released`

Terminal or recoverable states: `failed`, `cancelled`, `needs_input`, `retrying`.

Every state transition is persisted. Worker retries must be idempotent: a retry must not create duplicate assets, charges or exports.

### Agent responsibilities

Agents are bounded workers with typed inputs/outputs, not unrestricted autonomous chat loops.

- **Researcher:** source discovery, extraction and evidence ledger.
- **Editor-in-chief:** story angle, audience fit, structure and factual caution.
- **Scriptwriter:** narration and on-screen text, with version history.
- **Director:** scene/shot list, pacing, continuity and visual style.
- **Asset curator:** match project assets to shots and identify gaps.
- **Generation operator:** submit prompts to image/video providers and track job IDs.
- **Audio producer:** TTS, cleanup, music/SFX placement and mix targets.
- **Assistant editor:** build an editable timeline/EDL.
- **QC inspector:** technical checks and editorial warnings.
- **Production coordinator:** orchestrates stages, retries and approvals.

The coordinator controls the workflow; agents do not independently publish or bypass approvals.

## 6. Universal media intake

### Accepted input categories

- Video: MP4, MOV, WebM and other formats supported by the configured FFmpeg build.
- Audio: WAV, MP3, M4A and supported formats.
- Images: JPEG, PNG, WebP.
- Text: TXT, Markdown, DOCX and PDF after safe extraction.
- Structured project data: JSON project backup and timeline/EDL format.

Actual allowed formats and size limits must be enforced server-side and shown in the UI.

### Upload lifecycle

1. Client asks API for an upload slot.
2. API validates project access, filename, declared size and media type.
3. API returns a short-lived signed object-storage URL.
4. Client uploads directly to object storage (resumable/multipart for large files).
5. Client confirms upload.
6. Worker verifies checksum and actual file signature; never trust filename or browser MIME alone.
7. Worker probes metadata, generates a proxy/thumbnail/waveform and optional transcript.
8. Asset becomes available to the project timeline.

Never route large video bytes through FastAPI memory. Keep original files immutable; store proxies and derivatives as separate assets. Support upload cancellation, retries and deletion according to retention policy.

### Presenter-footage workflow

- Upload presenter clips, separate audio, B-roll, photos and script.
- Transcribe speech and produce time-coded segments.
- Let the user choose the authoritative script: supplied script, transcript, or a reconciled edit.
- Detect candidate takes and pauses; do not automatically discard material without preserving originals.
- Match B-roll to script scenes using semantic descriptions and manual overrides.
- Build a rough cut with presenter track, B-roll, overlays, captions and audio lanes.
- Allow manual reordering and trimming before final render.

## 7. Provider adapter layer

Define internal interfaces so providers can be swapped without changing the orchestrator.

| Capability | Adapter contract | Initial implementation |
|---|---|---|
| LLM | generate structured text with schema and usage | Existing OpenAI-compatible endpoint; template fallback |
| Research | search, fetch and extract source metadata | Existing search modules, upgraded with evidence records |
| Image generation | submit, poll, fetch asset | ComfyUI workflow adapter; optional providers later |
| Video generation | submit, poll, fetch asset | ComfyUI workflow adapter (Wan workflow as one option) |
| Speech synthesis | synthesize text to audio | Existing Edge TTS / gTTS behind adapter |
| Speech recognition | transcribe with timestamps | New adapter; provider selected after evaluation |
| Media processing | probe, proxy, waveform, thumbnail | FFmpeg / FFprobe |
| Rendering | render timeline to profiles | FFmpeg renderer |
| Storage | upload, download, signed URL, delete | S3-compatible object storage |

Each adapter must expose health, capability, estimated cost where available, timeout, retry policy and provenance. A missing provider must produce a clear `needs_configuration` state, not a fake success.

## 8. Editable timeline and rendering

Use a versioned, provider-neutral edit decision list. A timeline should represent:
- tracks: presenter/video, B-roll, graphics, narration, music and effects;
- clips: asset ID, source in/out, timeline start, speed and transform;
- transitions and overlays;
- captions and text;
- audio gain, fades, ducking and mix metadata;
- output profile and safe-area rules.

FFmpeg is the first renderer. Keep timeline semantics outside FFmpeg command strings so another renderer can be added later. Store the exact render settings and software version with each export.

## 9. Quality, trust and rights

### Automated technical QC
- output decodes successfully;
- expected duration and dimensions;
- no missing media or unintended black frames;
- no unintended silent sections;
- audio clipping and loudness checks;
- subtitle file parses and timing stays within media duration;
- thumbnail and export files exist;
- all generated assets have provider/model/workflow provenance.

### Editorial QC
- source ledger exists for factual claims;
- uncertain claims are flagged;
- names, locations and dates are reviewed;
- AI-generated depictions are not presented as documentary evidence of real events;
- user-supplied script changes are tracked;
- licensed/stock assets retain their attribution and usage terms.

### Approval policy
A project can auto-run through preparation and rough cut, but final release requires an explicit user approval. Publishing credentials remain server-side and are never embedded in the PWA.

## 10. Security, privacy and operations

- Add user authentication and project-level authorization before multi-user exposure.
- Keep API tokens, model keys and provider credentials in server-side secret storage.
- Use short-lived signed upload/download URLs.
- Validate media content, impose quotas and isolate FFmpeg/provider workers.
- Restrict outbound network access where possible; do not fetch arbitrary local/private network URLs.
- Use per-job timeouts, resource limits and cancellation.
- Persist job events and production metadata in PostgreSQL.
- Use Redis or an equivalent durable queue with worker leases.
- Store originals and outputs in persistent object storage with lifecycle/retention controls.
- Back up database metadata and project manifests.
- Log provider usage and estimated/actual costs without logging secrets or unnecessary personal media content.

## 11. Target user experience

The home screen starts with **New Production** and offers four clear starting points:
1. Start from a topic.
2. Start from a script.
3. Edit uploaded footage.
4. Combine footage, script and AI-generated scenes.

The project workspace contains:
- Brief and Content Pillar;
- research and source ledger;
- script versions;
- media bin;
- scene/shot board;
- editable timeline;
- preview and approvals;
- exports and publishing pack.

The interface should show the current stage, progress, estimated cost where possible, required user input and any failure. Avoid exposing technical provider details unless the user opens advanced settings.

## 12. Non-goals for the first release

- Fully autonomous public publishing.
- Training proprietary foundation video models.
- Replacing professional editing software in every advanced workflow.
- Guaranteed photorealistic generation from every prompt.
- Unlimited free GPU rendering.
- Multi-user collaboration before authentication, permissions and storage are reliable.

## 13. Definition of done

The redesigned studio is not considered production-ready until it can pass both end-to-end acceptance paths:

**Path A — Faceless**
- Enter a topic tagged to a Content Pillar.
- Research sources are captured and claims are traceable.
- Script and shot plan are generated and approved.
- At least one real configured visual-generation provider produces assets, or the user explicitly chooses non-generated graphics/stock.
- Narration, timeline and MP4 render complete.
- QC report passes or lists actionable warnings.
- User approves the final export.

**Path B — Presenter / supplied footage**
- Create a project with a supplied script and uploaded presenter/B-roll footage.
- Uploads are resumable and stored persistently.
- Media metadata and transcript are generated.
- The editor builds a timeline using original assets.
- User can reorder/trim scenes and review a rough cut.
- Final render includes selected captions/audio/graphics.
- QC passes and original media remains intact.

A green unit-test run alone is not proof of either path. Both must be exercised against a real deployed worker and real media files.
