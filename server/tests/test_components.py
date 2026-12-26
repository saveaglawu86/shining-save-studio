import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import requests

from app.research import ResearchEngine
from app.script import ScriptWriter
from app.visuals import make_card
from app.cinematic import ComfyUIProvider, CinematicProviderError

class EngineTests(unittest.TestCase):
    def test_template_script_is_generated_without_api_key(self):
        research = {"summary": "A short research summary.", "facts": ["A source lead that must be verified."], "keywords": ["wetland"]}
        with patch.dict("os.environ", {}, clear=True):
            result = ScriptWriter().run("Wetlands", research)
        self.assertEqual(result.method, "template")
        self.assertIn("Wetlands", result.title)
        self.assertGreater(len(result.sections), 0)

    def test_research_returns_honest_empty_result_when_offline(self):
        with patch("app.research.requests.get", side_effect=requests.Timeout):
            result = ResearchEngine(timeout=0.01).run("Coastal wetlands")
        self.assertIn("No live search results", result.summary)
        self.assertEqual(result.sources, [])

    def test_visual_card_is_1920_by_1080_png(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = make_card("Test title", "A visual description", Path(tmp) / "scene.png")
            from PIL import Image
            with Image.open(path) as img:
                self.assertEqual(img.size, (1920, 1080))
                self.assertEqual(img.format, "PNG")

    def test_comfyui_prompt_injection_updates_only_text_nodes(self):
        workflow = {
            "1": {"class_type": "CLIPTextEncode", "inputs": {"text": "old positive"}},
            "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "old negative"}},
            "3": {"class_type": "KSampler", "inputs": {"seed": 1}},
        }
        result = ComfyUIProvider.inject_prompt(workflow, "new scene prompt", node_ids=["1"])
        self.assertEqual(result["1"]["inputs"]["text"], "new scene prompt")
        self.assertEqual(result["2"]["inputs"]["text"], "old negative")
        self.assertEqual(workflow["1"]["inputs"]["text"], "old positive")

    def test_comfyui_requires_explicit_positive_prompt_node(self):
        workflow = {"1": {"class_type": "CLIPTextEncode", "inputs": {"text": "old"}}}
        with self.assertRaises(CinematicProviderError):
            ComfyUIProvider.inject_prompt(workflow, "prompt")
        with self.assertRaises(CinematicProviderError):
            ComfyUIProvider.inject_prompt({"1": {"class_type": "KSampler", "inputs": {}}}, "prompt", node_ids=["1"])

if __name__ == "__main__":
    unittest.main()
