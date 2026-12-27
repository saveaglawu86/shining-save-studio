import json
import tempfile
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from app.media_probe import probe_media


class MediaProbeTests(unittest.TestCase):
    def test_non_media_assets_are_not_probed(self):
        self.assertEqual(probe_media(Path("notes.txt"), "document"), {"status": "not_applicable"})

    @patch("app.media_probe.shutil.which", return_value=None)
    def test_audio_video_report_missing_ffprobe(self, _which):
        result = probe_media(Path("clip.mp4"), "video")
        self.assertEqual(result, {"status": "unavailable", "reason": "ffprobe_not_installed"})

    @patch("app.media_probe.subprocess.run")
    @patch("app.media_probe.shutil.which", return_value="/usr/bin/ffprobe")
    def test_video_probe_extracts_duration_dimensions_and_frame_rate(self, _which, run):
        run.return_value = Mock(stdout=json.dumps({
            "format": {"duration": "12.5", "format_name": "mov,mp4", "bit_rate": "1000"},
            "streams": [
                {"index": 0, "codec_type": "video", "codec_name": "h264",
                 "width": 1920, "height": 1080, "r_frame_rate": "30000/1001"},
                {"index": 1, "codec_type": "audio", "codec_name": "aac",
                 "sample_rate": "48000", "channels": 2},
            ],
        }))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "clip.mp4"
            path.write_bytes(b"fake")
            result = probe_media(path, "video")
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["duration_seconds"], 12.5)
        self.assertEqual((result["width"], result["height"]), (1920, 1080))
        self.assertAlmostEqual(result["frame_rate"], 29.9701, places=3)
        self.assertEqual(result["audio_channels"], 2)

    @patch("app.media_probe.subprocess.run", side_effect=subprocess.TimeoutExpired("ffprobe", 30))
    @patch("app.media_probe.shutil.which", return_value="/usr/bin/ffprobe")
    def test_probe_failure_does_not_raise(self, _which, run):
        result = probe_media(Path("clip.mp4"), "video")
        self.assertEqual(result["status"], "unavailable")


if __name__ == "__main__":
    unittest.main()
