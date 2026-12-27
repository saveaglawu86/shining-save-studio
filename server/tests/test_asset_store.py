import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from app.coordinator import ProductionCoordinator
from app.asset_store import AssetStore, AssetError


class AssetStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "assets"
        self.coordinator = ProductionCoordinator(Path(self.tmp.name) / "studio.sqlite3")
        self.project = self.coordinator.create_project("Media intake test")
        self.store = AssetStore(self.coordinator, self.root, max_bytes=16)

    def tearDown(self):
        self.tmp.cleanup()

    def upload(self, name="shoreline.jpg", mime="image/jpeg", data=b"image-bytes"):
        return SimpleNamespace(filename=name, content_type=mime, file=io.BytesIO(data))

    def test_upload_persists_file_and_metadata(self):
        asset = self.store.save_upload(self.project["id"], self.upload())
        path, fetched = self.store.path_for(asset["id"])
        self.assertTrue(path.is_file())
        self.assertEqual(path.read_bytes(), b"image-bytes")
        self.assertEqual(fetched["kind"], "image")
        self.assertEqual(fetched["metadata"]["size_bytes"], 11)
        self.assertEqual(len(fetched["metadata"]["sha256"]), 64)
        self.assertIn(fetched["metadata"]["media_probe"]["status"], ("complete", "unavailable"))
        self.assertEqual(self.store.list_assets(self.project["id"])[0]["id"], asset["id"])

    def test_rejects_unknown_extension_and_mismatched_mime(self):
        with self.assertRaises(AssetError):
            self.store.save_upload(self.project["id"], self.upload("script.exe", "application/octet-stream"))
        with self.assertRaises(AssetError):
            self.store.save_upload(self.project["id"], self.upload("clip.mp4", "image/jpeg"))

    def test_rejects_oversized_and_empty_files(self):
        with self.assertRaises(AssetError):
            self.store.save_upload(self.project["id"], self.upload(data=b"x" * 17))
        with self.assertRaises(AssetError):
            self.store.save_upload(self.project["id"], self.upload(data=b""))

    def test_upload_filename_cannot_escape_storage_root(self):
        asset = self.store.save_upload(self.project["id"], self.upload("../outside.jpg"))
        path, _ = self.store.path_for(asset["id"])
        self.assertEqual(path.parent, self.root / self.project["id"])
        self.assertTrue(path.is_relative_to(self.root))


if __name__ == "__main__":
    unittest.main()
