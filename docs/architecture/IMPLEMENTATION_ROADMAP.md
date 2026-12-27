# AI Production Studio — Implementation Roadmap

This roadmap upgrades the existing Shining Save Studio without discarding its useful work.

## Baseline to preserve

The current repository already has a mobile PWA, local project workspace, research notes/evidence register, script editor, storyboard, production checklist, release preparation, a FastAPI backend, basic research/script/TTS/FFmpeg assembly, and a ComfyUI integration path.

Do not rewrite these components wholesale. First isolate their contracts, add tests and migrate them behind the target architecture.

## Phase 0 — Stabilise and make the current state honest

**Deliverables**
- Reconcile README claims with actual code and configuration.
- Add an architecture decision record for the target design.
- Add provider capability/health reporting; distinguish configured, reachable and successfully tested.
- Make graphic fallback visibly different from generated footage.
- Add a repeatable backend test command and CI service tests.
- Add a small sample project fixture and a known short media fixture.

**Acceptance**
- A clean setup can run frontend checks and backend tests.
- Health endpoint reports configuration without exposing secrets.
- The UI does not claim cinematic generation is available unless a real provider is configured and verified.

## Phase 1 — Project model and production coordinator

**Deliverables**
- Introduce project, brief, asset, script version, scene, job, event and approval models.
- Add database migrations. PostgreSQL is the target for hosted production; SQLite may remain for local development.
- Replace in-memory-only job state with persisted jobs and events.
- Add a queue/worker boundary. Use Redis-backed jobs or an equivalent durable queue.
- Implement workflow state transitions, retries, cancellation and idempotency.
- Add Content Pillar and production-mode metadata.

**Acceptance**
- Restarting API/worker does not erase job history.
- A job can be queued, resumed/retried and inspected after restart.
- A duplicate request cannot create duplicate paid provider jobs without explicit intent.

## Phase 2 — Universal media intake

**Deliverables**
- Add project-scoped asset records and upload initialization/confirmation endpoints.
- Add direct-to-object-storage signed uploads and resumable multipart support.
- Add server-side file signature checks, checksums, quota/size enforcement and safe filenames.
- Add FFprobe metadata extraction, thumbnails, proxies and audio waveforms.
- Add asset browser/media bin in the PWA.
- Preserve originals and track derivatives.

**Acceptance**
- A phone can upload a large clip without sending the entire file through FastAPI memory.
- Failed uploads can resume.
- Unsupported or spoofed media is rejected safely.
- Original media remains downloadable and unchanged.

## Phase 3 — Presenter and footage-led editing

**Deliverables**
- Add transcription with timestamps.
- Add script import and transcript comparison/reconciliation.
- Add scene/take markers and B-roll association.
- Add editable timeline/EDL representation and a simple mobile timeline editor.
- Add rough-cut render and review comments/approval.

**Acceptance**
- User can upload presenter footage and a script, generate a rough cut, reorder/trim scenes and render a review copy.
- Timeline can be reopened and edited without re-uploading originals.

## Phase 4 — AI-led cinematic production

**Deliverables**
- Standardise provider interfaces for LLM, research, image, video, speech and transcription.
- Add a visual generation job adapter for ComfyUI.
- Add workflow/model capability checks, queue polling, timeout/cancellation and asset provenance.
- Add shot continuity references and generation retry controls.
- Add cost estimates and configurable generation budgets.
- Add real scene-level visual selection and timeline insertion.

**Acceptance**
- A configured ComfyUI workflow produces a real scene asset in a deployed test.
- The system records workflow/model provenance and handles provider failure honestly.
- A graphic fallback is never mislabelled as generated footage.

## Phase 5 — Editing, sound and quality control

**Deliverables**
- Add audio tracks, ducking, fades, music/effects and loudness targets.
- Add caption timing and subtitle export.
- Add transitions, titles, maps, lower thirds and reusable brand templates.
- Add technical QC: decode, duration, dimensions, black/silence checks, clipping, subtitle timing and missing assets.
- Add editorial QC warnings and evidence/source manifest.
- Add final approval gate.

**Acceptance**
- Both faceless and presenter workflows render repeatable MP4 outputs.
- QC reports pass/fail with actionable detail.
- Final export cannot be marked ready for release before approval.

## Phase 6 — Publishing and learning loop

**Deliverables**
- Add a publishing package: title options, description, tags, thumbnail, chapters and captions.
- Add YouTube integration only after OAuth, scopes, token storage and user consent are designed.
- Add analytics import and performance dashboard.
- Feed performance insights into future creative briefs as recommendations, not automatic unreviewed changes.

**Acceptance**
- Publishing metadata can be exported without a YouTube connection.
- Connected publishing requires explicit authorization and a final approval.
- Analytics are associated with the correct published project/video.

## Delivery order and cost discipline

Prioritise the minimum useful end-to-end path:
1. Durable project/job model.
2. Media upload and asset library.
3. Footage + script rough-cut path.
4. One real AI video provider integration.
5. Final render and QC.
6. Publishing and analytics.

Do not start by buying or hosting several GPU models. Keep expensive generation optional, put budgets and usage visibility in the workflow, and validate one provider before adding another.

## Risks to retire early

| Risk | Mitigation |
|---|---|
| Free host loses files on restart | Persistent object storage and database |
| API request times out during render | Background worker and durable queue |
| AI search results contain false claims | Source ledger and editorial verification |
| Model/provider changes | Adapter contracts and capability registry |
| Large mobile uploads fail | Direct, resumable object-storage uploads |
| GPU costs grow unexpectedly | Per-project budgets, estimates and manual approval |
| AI imagery misrepresents real places/events | Provenance labels and editorial checks |
| User footage is lost or altered | Immutable originals and versioned derivatives |
| Tests pass but production fails | Real deployment acceptance tests with sample media |
