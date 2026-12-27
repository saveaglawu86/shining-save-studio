import unittest

from app.director import build_shot_plan


class DirectorTests(unittest.TestCase):
    def test_builds_ordered_shots_and_editable_timeline(self):
        plan = build_shot_plan("Tropical wetlands", {
            "hook": "Wetlands protect coastal communities.",
            "sections": [
                {"title": "Ecology", "narration": "Wetlands shelter wildlife and filter water.",
                 "visual_prompt": "Mangroves and birds in a healthy estuary."},
                {"title": "Threats", "narration": "Pollution and land conversion put these habitats at risk.",
                 "visual_prompt": "Visible waste near a degraded wetland."},
            ],
            "cta": "Protect wetlands through informed local action.",
        })
        shots = plan["shots"]
        clips = plan["edit_decision_list"]["clips"]
        self.assertEqual(len(shots), 4)
        self.assertEqual(shots[0]["role"], "opening")
        self.assertEqual(shots[-1]["role"], "closing")
        self.assertEqual([s["position"] for s in shots], [0, 1, 2, 3])
        self.assertEqual(len(clips), len(shots))
        self.assertTrue(all(s["generation_prompt"] for s in shots))
        self.assertTrue(all(c["end_seconds"] > c["start_seconds"] for c in clips))
        self.assertEqual(clips[0]["start_seconds"], 0)
        self.assertEqual(plan["edit_decision_list"]["tracks"], ["V1", "A1"])

    def test_empty_sections_still_produces_opening_and_closing(self):
        plan = build_shot_plan("Tropical islands", {"hook": "A place of beauty.", "cta": "Explore responsibly."})
        self.assertEqual(len(plan["shots"]), 2)


if __name__ == "__main__":
    unittest.main()
