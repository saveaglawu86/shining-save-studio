import unittest
from unittest.mock import patch

from app.capabilities import capability_report


class CapabilityReportTests(unittest.TestCase):
    def test_unconfigured_services_are_not_claimed_as_ready(self):
        with patch("app.capabilities.shutil.which", return_value=None):
            report = capability_report(env={}, output_dir="/tmp/not-created-sss")
        self.assertEqual(report["cinematic_generation"]["status"], "not_configured")
        self.assertIsNone(report["cinematic_generation"]["remote_provider_reachable"])
        self.assertEqual(report["rendering"]["status"], "unavailable")
        self.assertEqual(report["job_queue"]["status"], "sqlite_leased_worker")
        self.assertTrue(report["job_queue"]["durable"])
        self.assertFalse(report["job_queue"]["multi_replica_safe"])
        self.assertEqual(report["media_intake"]["status"], "available")
        self.assertEqual(report["technical_media_probe"]["status"], "available")
        self.assertEqual(report["transcription"]["status"], "not_implemented")
        self.assertEqual(report["publishing"]["status"], "not_implemented")

    def test_comfyui_configuration_is_not_reported_as_live_verification(self):
        with patch("app.capabilities.Path.is_file", return_value=True), patch(
            "app.capabilities.shutil.which", side_effect=lambda name: "/usr/bin/" + name
        ):
            report = capability_report(
                env={
                    "COMFYUI_URL": "https://comfy.example",
                    "COMFYUI_WORKFLOW": "/workflow.json",
                    "COMFYUI_PROMPT_NODE_IDS": "6",
                    "OPENAI_API_KEY": "test-key",
                },
                output_dir="/tmp/output",
            )
        self.assertEqual(report["cinematic_generation"]["status"], "configured")
        self.assertIsNone(report["cinematic_generation"]["remote_provider_reachable"])
        self.assertEqual(report["cinematic_generation"]["verification"], "configuration_only")
        self.assertEqual(report["script_generation"]["status"], "llm_configured")
        self.assertEqual(report["rendering"]["status"], "available")


if __name__ == "__main__":
    unittest.main()
