"""Optional OpenAI-compatible script generation with a clearly labelled template fallback."""
import json, os, re, requests
from dataclasses import dataclass, asdict

@dataclass
class Script:
    title: str
    hook: str
    sections: list[dict]
    cta: str
    full_text: str
    method: str

class ScriptWriter:
    def run(self, topic: str, research: dict) -> Script:
        key = os.getenv("OPENAI_API_KEY")
        if key:
            try:
                endpoint = os.getenv("LLM_ENDPOINT", "https://api.openai.com/v1/chat/completions")
                model = os.getenv("LLM_MODEL", "gpt-4o-mini")
                prompt = ("Write an accurate documentary script. Treat search snippets as leads, not verified facts. "
                          "Mark uncertainty and never invent quotes or statistics. Return JSON with title, hook, "
                          "sections [{title,narration,visual_prompt}], and cta. Topic: " + topic +
                          "\nResearch leads: " + json.dumps(research, ensure_ascii=False)[:7000])
                response = requests.post(endpoint, headers={"Authorization": f"Bearer {key}"},
                    json={"model": model, "messages":[{"role":"user","content":prompt}],
                          "temperature":0.4, "response_format":{"type":"json_object"}}, timeout=90)
                response.raise_for_status()
                content = response.json()["choices"][0]["message"]["content"]
                data = json.loads(content)
                sections = data.get("sections") or []
                if not sections: raise ValueError("Model returned no script sections")
                hook, cta = str(data.get("hook","")).strip(), str(data.get("cta","")).strip()
                if not hook or not cta: raise ValueError("Model response missing hook or closing")
                sections = [{"title":str(s.get("title","Scene")).strip(),
                             "narration":str(s.get("narration","")).strip(),
                             "visual_prompt":str(s.get("visual_prompt","")).strip()} for s in sections[:8]]
                full = " ".join([hook] + [s["narration"] for s in sections] + [cta])
                return Script(str(data.get("title", f"Understanding {topic}")), hook, sections, cta, full, "llm")
            except Exception:
                pass
        summary = research.get("summary") or f"This documentary explores {topic}."
        facts = research.get("facts") or ["No source-backed facts were retrieved. Add verified evidence before publication."]
        sections = [{"title":"Background", "narration":summary[:900], "visual_prompt":f"Establishing visuals for {topic}"}]
        sections += [{"title":f"Evidence lead {i+1}", "narration":f, "visual_prompt":f"Illustrate this research lead about {topic}"} for i,f in enumerate(facts[:4])]
        hook = f"What should we understand about {topic}, and why does it matter?"
        cta = "Check the sources, listen to affected voices, and keep asking what the evidence shows."
        full = " ".join([hook] + [s["narration"] for s in sections] + [cta])
        return Script(f"Understanding {topic}", hook, sections, cta, full, "template")
