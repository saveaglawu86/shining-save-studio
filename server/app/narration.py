"""Speech generation: Edge TTS then gTTS. Failure is explicit; never substitute silent audio."""
import asyncio, os
from pathlib import Path
class NarrationEngine:
    def __init__(self, voice="en-US-AriaNeural"): self.voice=voice
    def synthesize(self, text, path):
        if not text.strip(): raise ValueError("Narration text is empty")
        try:
            import edge_tts
            async def run(): await edge_tts.Communicate(text, self.voice).save(path)
            try: asyncio.run(run())
            except RuntimeError:
                loop=asyncio.new_event_loop()
                try: loop.run_until_complete(run())
                finally: loop.close()
            if Path(path).stat().st_size > 100: return {"engine":"edge-tts","path":path}
        except Exception: pass
        try:
            from gtts import gTTS
            gTTS(text=text, lang="en").save(path)
            if Path(path).stat().st_size > 100: return {"engine":"gTTS","path":path}
        except Exception as exc:
            raise RuntimeError("Both speech services failed. Check outbound internet and retry.") from exc
        raise RuntimeError("Speech service produced an empty audio file.")
