"""End-to-end documentary production pipeline."""
from pathlib import Path
import json, os, uuid
from .research import ResearchEngine
from .script import ScriptWriter
from .visuals import make_card
from .narration import NarrationEngine
from .assembly import VideoAssembler
from .cinematic import ComfyUIProvider
from .director import build_shot_plan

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
        director=build_shot_plan(topic,script)
        shots=director["shots"]
        scenes=[(shot["title"],shot["narration"],shot["generation_prompt"]) for shot in shots]
        (folder/"director.json").write_text(json.dumps(director,ensure_ascii=False,indent=2),encoding="utf-8")
        (folder/"timeline.json").write_text(
            json.dumps(director["edit_decision_list"],ensure_ascii=False,indent=2),encoding="utf-8"
        )
        report("narration","Generating spoken narration")
        audios=[]; tts=NarrationEngine()
        for i,(_,narration,_) in enumerate(scenes):
            audio=folder/f"voice_{i:02d}.mp3"; tts.synthesize(narration,audio); audios.append(str(audio))

        provider=ComfyUIProvider()
        assets=[]
        if provider.configured:
            report("visuals","Generating AI cinematic scenes through ComfyUI")
            for i,(title,narration,visual) in enumerate(scenes):
                prompt=(
                    "Create a photorealistic cinematic documentary shot. " + str(visual) +
                    ". Subject: " + topic + ". Scene: " + title +
                    ". Natural realistic lighting, documentary cinematography, coherent geography, "
                    "detailed textures, intentional composition, subtle camera movement, 16:9."
                )
                assets.append(provider.generate_scene(prompt,folder,i))
        else:
            report("visuals","ComfyUI not configured; creating graphic fallback scenes")
            for i,(title,narration,visual) in enumerate(scenes):
                img=folder/f"scene_{i:02d}.png"
                make_card(title,visual,img)
                assets.append({"path":str(img),"kind":"image","provider":"graphic-fallback"})

        if provider.configured:
            visual_mode = ("cinematic-ai-video" if assets and all(x["kind"] == "video" for x in assets)
                           else "cinematic-ai-images-with-camera-motion")
        else:
            visual_mode = "graphic-fallback"

        report("assembly","Rendering MP4 with narration and generated scenes")
        video=folder/"final.mp4"
        VideoAssembler().assemble_scenes(assets,audios,video)
        result={"job_id":job,"topic":topic,"title":script.title,
                "script":{"hook":script.hook,"sections":script.sections,"cta":script.cta,
                          "full_text":script.full_text,"method":script.method},
                "research":research,"visual_mode":visual_mode,
                "visual_provider":"ComfyUI" if provider.configured else "procedural graphic fallback",
                "scene_count":len(assets),"director":director,"timeline":director["edit_decision_list"],"video":f"/api/download/{job}",
                "size_bytes":video.stat().st_size}
        (folder/"result.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
        return result

    def _research(self,topic):
        from dataclasses import asdict
        return asdict(ResearchEngine().run(topic))

    def _script(self,topic,research):
        from dataclasses import asdict
        return asdict(ScriptWriter().run(topic,research))
