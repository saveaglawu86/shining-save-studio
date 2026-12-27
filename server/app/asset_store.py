"""Local persistent media intake and metadata for Studio projects.

Files are written beneath ASSET_DIR using generated storage keys, never user
supplied paths. Configure ASSET_DIR on persistent storage in hosted deployments.
"""
from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .media_probe import probe_media


ALLOWED_TYPES = {
    ".jpg": ("image", "image/jpeg"), ".jpeg": ("image", "image/jpeg"),
    ".png": ("image", "image/png"), ".webp": ("image", "image/webp"),
    ".gif": ("image", "image/gif"),
    ".mp4": ("video", "video/mp4"), ".mov": ("video", "video/quicktime"),
    ".webm": ("video", "video/webm"), ".mkv": ("video", "video/x-matroska"),
    ".mp3": ("audio", "audio/mpeg"), ".wav": ("audio", "audio/wav"),
    ".m4a": ("audio", "audio/mp4"), ".aac": ("audio", "audio/aac"),
    ".ogg": ("audio", "audio/ogg"),
    ".pdf": ("document", "application/pdf"), ".txt": ("document", "text/plain"),
    ".srt": ("subtitle", "application/x-subrip"), ".vtt": ("subtitle", "text/vtt"),
}


class AssetError(ValueError):
    pass


def _now():
    return datetime.now(timezone.utc).isoformat()


class AssetStore:
    def __init__(self, coordinator, root, max_bytes=262144000):
        self.coordinator = coordinator
        self.root = Path(root).resolve()
        self.max_bytes = int(max_bytes)
        self.root.mkdir(parents=True, exist_ok=True)

    def save_upload(self, project_id, upload):
        if not self.coordinator.get_project(project_id):
            raise AssetError("Project not found")
        original = Path(upload.filename or "upload").name
        original = "".join(ch for ch in original if ch.isprintable() and ch not in "\\r\\n")
        suffix = Path(original).suffix.lower()
        if suffix not in ALLOWED_TYPES:
            raise AssetError("Unsupported file type")
        kind, expected_mime = ALLOWED_TYPES[suffix]
        supplied_mime = (upload.content_type or "").split(";", 1)[0].strip().lower()
        if supplied_mime and supplied_mime not in (expected_mime, "application/octet-stream"):
            raise AssetError("File extension and content type do not match")
        mime_type = expected_mime
        asset_id = "ast_" + uuid.uuid4().hex[:20]
        project_dir = (self.root / project_id).resolve()
        if self.root not in project_dir.parents:
            raise AssetError("Invalid project storage path")
        project_dir.mkdir(parents=True, exist_ok=True)
        storage_name = asset_id + suffix
        final_path = project_dir / storage_name
        temp_path = project_dir / (storage_name + ".part")
        digest = hashlib.sha256()
        size = 0
        try:
            with temp_path.open("xb") as target:
                while True:
                    chunk = upload.file.read(1024 * 1024)
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > self.max_bytes:
                        raise AssetError(f"File exceeds the {self.max_bytes}-byte upload limit")
                    digest.update(chunk)
                    target.write(chunk)
                target.flush()
                os.fsync(target.fileno())
            if size == 0:
                raise AssetError("Empty files cannot be uploaded")
            os.replace(temp_path, final_path)
            storage_key = f"{project_id}/{storage_name}"
            metadata = {
                "original_filename": original,
                "size_bytes": size,
                "sha256": digest.hexdigest(),
                "extension": suffix,
                "media_probe": probe_media(final_path, kind),
            }
            with self.coordinator._db() as conn:
                conn.execute("""
                    INSERT INTO assets
                    (id, project_id, kind, origin, status, storage_key, mime_type, metadata_json, created_at)
                    VALUES (?, ?, ?, 'upload', 'ready', ?, ?, ?, ?)
                """, (asset_id, project_id, kind, storage_key, mime_type,
                      json.dumps(metadata, ensure_ascii=False), _now()))
            return self.get_asset(asset_id)
        except Exception:
            temp_path.unlink(missing_ok=True)
            # Do not leave an untracked final file if metadata persistence failed.
            if final_path.exists():
                final_path.unlink(missing_ok=True)
            raise

    def list_assets(self, project_id):
        self.coordinator.get_project(project_id)
        with self.coordinator._db() as conn:
            rows = conn.execute(
                "SELECT * FROM assets WHERE project_id=? ORDER BY created_at DESC",
                (project_id,),
            ).fetchall()
        return [self._row(row) for row in rows]

    def _row(self, row):
        item = dict(row)
        item["metadata"] = json.loads(item.pop("metadata_json"))
        return item

    def get_asset(self, asset_id):
        with self.coordinator._db() as conn:
            row = conn.execute("SELECT * FROM assets WHERE id=?", (asset_id,)).fetchone()
        if not row:
            raise AssetError("Asset not found")
        return self._row(row)

    def path_for(self, asset_id):
        asset = self.get_asset(asset_id)
        path = (self.root / asset["storage_key"]).resolve()
        if self.root not in path.parents:
            raise AssetError("Invalid asset storage key")
        if not path.is_file():
            raise AssetError("Asset file is missing from configured storage")
        return path, asset
