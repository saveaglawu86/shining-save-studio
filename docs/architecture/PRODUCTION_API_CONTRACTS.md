# Production API and Timeline Contracts

**Status:** Target contract for implementation. These endpoints are design proposals, not claims about currently deployed routes.

## API conventions

- Prefix: `/api/v1`.
- JSON for metadata and workflow control.
- Binary media uploads go directly to object storage using short-lived signed URLs.
- Every project-scoped request enforces authorization.
- Long-running actions return a job ID immediately.
- Responses include stable IDs and explicit status fields.
- Use idempotency keys for job creation and provider submissions.

## Project endpoints

| Method | Route | Purpose |
|---|---|---|
| POST | `/projects` | Create project |
| GET | `/projects` | List projects |
| GET | `/projects/{project_id}` | Project details |
| PATCH | `/projects/{project_id}` | Update brief, pillar, mode and settings |
| DELETE | `/projects/{project_id}` | Delete/archive according to retention policy |

### Create project example

```json
{
  "title": "Ghana's Disappearing Coastline",
  "pillar": "protect_the_tropics",
  "mode": "faceless",
  "brief": {
    "topic": "Coastal erosion in Ghana",
    "audience": "General global audience",
    "format": "documentary",
    "target_duration_seconds": 420,
    "aspect_ratio": "16:9",
    "tone": "cinematic, factual, accessible"
  }
}
```

## Media endpoints

| Method | Route | Purpose |
|---|---|---|
| POST | `/projects/{id}/uploads` | Create upload session |
| POST | `/uploads/{upload_id}/complete` | Confirm upload and queue validation |
| GET | `/projects/{id}/assets` | List project assets |
| GET | `/assets/{asset_id}` | Asset metadata |
| DELETE | `/assets/{asset_id}` | Remove asset/derivatives under policy |
| POST | `/assets/{asset_id}/transcribe` | Queue transcription |

### Upload initialization example

```json
{
  "filename": "presenter_take_01.mp4",
  "content_type": "video/mp4",
  "size_bytes": 184000000,
  "sha256": "optional-client-checksum"
}
```

Response shape:

```json
{
  "upload_id": "upl_...",
  "asset_id": "ast_...",
  "upload_method": "multipart",
  "parts": [],
  "expires_at": "ISO-8601 timestamp"
}
```

The server must verify actual file content after upload. A client-declared content type is not trusted.

## Production endpoints

| Method | Route | Purpose |
|---|---|---|
| POST | `/projects/{id}/productions` | Start a workflow |
| GET | `/jobs/{job_id}` | Read status and progress |
| GET | `/jobs/{job_id}/events` | Read event history / stream progress |
| POST | `/jobs/{job_id}/cancel` | Request cancellation |
| POST | `/jobs/{job_id}/retry` | Retry eligible failed stage |
| POST | `/projects/{id}/approvals` | Approve/reject a checkpoint |
| GET | `/projects/{id}/timeline` | Read current timeline |
| PUT | `/projects/{id}/timeline` | Save a versioned timeline |
| POST | `/projects/{id}/renders` | Render selected timeline/profile |
| GET | `/renders/{render_id}` | Render and QC result |

### Start production example

```json
{
  "workflow": "topic_to_documentary",
  "inputs": {
    "script_asset_id": null,
    "media_asset_ids": []
  },
  "options": {
    "research": true,
    "generate_visuals": true,
    "generate_narration": true,
    "target_duration_seconds": 420,
    "output_profiles": ["youtube_1080p"]
  },
  "budget": {
    "max_estimated_cost": null,
    "require_approval_before_paid_generation": true
  }
}
```

Other workflow values:
- `script_to_video`
- `footage_and_script_to_edit`
- `footage_only_to_edit`
- `hybrid_presenter_documentary`

The server returns `202 Accepted` with `job_id`, `status` and a status URL. Do not keep an HTTP request open for generation or rendering.

## Job status contract

```json
{
  "job_id": "job_...",
  "project_id": "prj_...",
  "workflow": "footage_and_script_to_edit",
  "status": "awaiting_approval",
  "stage": "script_review",
  "progress": 38,
  "message": "Draft script is ready for review",
  "requires_user_action": true,
  "created_at": "ISO-8601 timestamp",
  "updated_at": "ISO-8601 timestamp",
  "error": null
}
```

Progress is an estimate for display, not a guarantee of remaining time. Events are append-only and include stage start, completion, retry, warning, approval request and failure.

## Timeline / edit decision list

The timeline is provider-neutral JSON. Asset IDs refer to immutable project assets.

```json
{
  "version": 1,
  "project_id": "prj_...",
  "profile": {
    "width": 1920,
    "height": 1080,
    "fps": 24,
    "audio_sample_rate": 48000
  },
  "tracks": [
    {
      "id": "video_main",
      "kind": "video",
      "clips": [
        {
          "id": "clip_001",
          "asset_id": "ast_...",
          "timeline_start": 0,
          "source_in": 1.2,
          "source_out": 8.7,
          "transform": {"scale": 1.0, "x": 0, "y": 0},
          "transition_in": null,
          "transition_out": {"type": "crossfade", "duration": 0.5}
        }
      ]
    },
    {
      "id": "voice",
      "kind": "audio",
      "clips": [
        {
          "id": "clip_002",
          "asset_id": "ast_...",
          "timeline_start": 0,
          "source_in": 0,
          "source_out": 32.1,
          "gain_db": 0,
          "fade_in": 0.1,
          "fade_out": 0.3
        }
      ]
    }
  ],
  "captions_asset_id": "ast_...",
  "metadata": {
    "script_version_id": "scr_...",
    "director_plan_version": 1
  }
}
```

Implementations must validate that all asset IDs belong to the project, source ranges are valid, clips do not have negative durations, and output dimensions/fps are supported.

## Approval contract

```json
{
  "stage": "rough_cut",
  "decision": "request_changes",
  "notes": "Keep the presenter introduction; shorten the second B-roll sequence."
}
```

Supported decisions: `approved`, `request_changes`, `rejected`.

Approval records are immutable. A new decision creates a new record rather than erasing history.

## Asset provenance

Every generated or derived asset should retain metadata similar to:

```json
{
  "origin": "generated",
  "provider": "comfyui",
  "model": "configured-model-id",
  "workflow_version": "workflow-sha-or-version",
  "prompt": "scene prompt",
  "source_asset_ids": [],
  "created_by_job_id": "job_...",
  "license_or_usage_note": "recorded from provider configuration"
}
```

Possible origins: `user_upload`, `generated`, `licensed_stock`, `public_domain`, `derived`, `designed_graphic`.

## Error shape

```json
{
  "error": {
    "code": "PROVIDER_NOT_CONFIGURED",
    "message": "Video generation is not configured for this project.",
    "retryable": false,
    "details": {}
  }
}
```

Do not expose stack traces, secrets, private storage URLs or provider credentials to the client.
