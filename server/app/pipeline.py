"""End-to-end documentary production pipeline."""
from pathlib import Path
import json, os, uuid
from .research import ResearchEngine
from .script import ScriptWriter
from .visuals import make_card
from .narration import NarrationEngine
from .assembly import VideoAssembler
class ProductionPipeline:
    def __init__(self, output_dir=None):
        self.output_dir=Path(output_dir or os.getenv("OUTPUT_DIR","/data/output"))
        self.output_dir.mkdir(parents=True,exist_ok=True)
    def run(self, topic, progress=None):
        if not topic or len(topic)>300: raise ValueError("Topic must be between 1 and 300 characters")
        job=uuid.uuid4().hex[:12]; folder=self.output_dir/job; folder.mkdir(parents=True)
        def report(stage,message):
            if progress: progress(stage,message)
        report("research","Gathering source leads")
        research=self._research(topic)
        report("script","Drafting documentary script")
        script=self._script(topic,research)
        scenes=[("Opening",script.hook,"Establish the subject and location")]
        scenes += [(s["title"],s["narration"],s["visual_prompt"]) for s in script.sections]
        scenes += [("Closing",script.cta,"A thoughtful closing image")]
        images=[]; audios=[]; tts=NarrationEngine()
        report("visuals","Creating title and scene cards")
        for i,(title,narration,visual) in enumerate(scenes):
            img=folder/f"scene_{i:02d}.png"; make_card(title,visual,img); images.append(str(img))
        report("narration","Generating spoken narration")
        for i,(_,narration,_) in enumerate(scenes):
            audio=folder/f"voice_{i:02d}.mp3"; tts.synthesize(narration,audio); audios.append(str(audio))
        report("assembly","Rendering MP4")
        video=folder/"final.mp4"; VideoAssembler().assemble(images,audios,video)
        result={"job_id":job,"topic":topic,"title":script.title,"script":{"hook":script.hook,"sections":script.sections,"cta":script.cta,"full_text":script.full_text,"method":script.method},
                "research":research,"video":f"/api/download/{job}","size_bytes":video.stat().st_size}
        (folder/"result.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
        return result
    def _research(self,topic):
        from dataclasses import asdict
        return asdict(ResearchEngine().run(topic))
    def _script(self,topic,research):
        from dataclasses import asdict
        return asdict(ScriptWriter().run(topic,research))
