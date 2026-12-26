"""Small, source-aware research helper. Search snippets are leads, not verified facts."""
from dataclasses import dataclass, asdict
from urllib.parse import quote_plus
import re
import requests
from bs4 import BeautifulSoup

@dataclass
class Research:
    topic: str
    summary: str
    facts: list[str]
    sources: list[dict]
    keywords: list[str]

class ResearchEngine:
    def __init__(self, timeout=15):
        self.timeout = timeout
        self.headers = {"User-Agent": "ShiningSaveStudio/1.0 (documentary research)"}

    def run(self, topic: str) -> Research:
        snippets, sources = [], []
        wiki_url = "https://en.wikipedia.org/api/rest_v1/page/summary/" + quote_plus(topic.replace(" ", "_"))
        try:
            r = requests.get(wiki_url, headers=self.headers, timeout=self.timeout)
            if r.ok:
                d = r.json()
                extract = d.get("extract", "").strip()
                if extract:
                    snippets.append(extract)
                    sources.append({"title": d.get("title", topic), "url": d.get("content_urls", {}).get("desktop", {}).get("page", wiki_url), "snippet": extract[:500]})
        except requests.RequestException:
            pass
        try:
            r = requests.get("https://html.duckduckgo.com/html/", params={"q": topic}, headers=self.headers, timeout=self.timeout)
            r.raise_for_status()
            soup = BeautifulSoup(r.text, "html.parser")
            for item in soup.select(".result")[:6]:
                a, sn = item.select_one(".result__a"), item.select_one(".result__snippet")
                if a:
                    snippet = sn.get_text(" ", strip=True) if sn else ""
                    sources.append({"title": a.get_text(" ", strip=True), "url": a.get("href", ""), "snippet": snippet})
                    if snippet: snippets.append(snippet)
        except requests.RequestException:
            pass
        text = " ".join(snippets)
        sentences = re.split(r"(?<=[.!?])\s+", text)
        facts = [s.strip() for s in sentences if 35 <= len(s.strip()) <= 280][:8]
        counts = {}
        for w in re.findall(r"[A-Za-z][A-Za-z-]{3,}", text.lower()):
            if w not in {"there", "their", "about", "which", "these", "those", "where", "while", "after", "before"}:
                counts[w] = counts.get(w, 0) + 1
        keywords = [w for w, _ in sorted(counts.items(), key=lambda x: (-x[1], x[0]))[:10]]
        summary = " ".join(snippets[:3])[:1200] if snippets else f"No live search results were retrieved for {topic!r}. Add primary sources manually before scripting."
        return Research(topic, summary, facts, sources[:8], keywords or [topic])
