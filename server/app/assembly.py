"""FFmpeg assembly for still-image or generated-video scenes with narration."""
import shutil, subprocess
from pathlib import Path

class VideoAssembler:
    @staticmethod
    def has_ffmpeg(): return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))

    def assemble(self, images, audios, output):
        """Backward-compatible image-only assembly."""
        return self.assemble_scenes([{"path":p,"kind":"image"} for p in images],audios,output)

    def assemble_scenes(self, scenes, audios, output):
        if not self.has_ffmpeg(): raise RuntimeError("ffmpeg and ffprobe must be installed")
        if not scenes or len(scenes)!=len(audios):
            raise ValueError("Each scene needs one visual asset and one narration file")
        output=Path(output); output.parent.mkdir(parents=True,exist_ok=True)
        import tempfile
        clips=[]
        with tempfile.TemporaryDirectory(prefix="sss-") as tmp:
            for i,(scene,aud) in enumerate(zip(scenes,audios)):
                visual=Path(scene["path"])
                kind=scene.get("kind","image")
                if not visual.is_file() or not Path(aud).is_file():
                    raise FileNotFoundError("A scene visual or narration file is missing")
                clip=Path(tmp)/f"scene_{i:03d}.mp4"
                if kind=="video":
                    cmd=["ffmpeg","-hide_banner","-loglevel","error","-y","-stream_loop","-1","-i",str(visual),"-i",str(aud),
                         "-map","0:v:0","-map","1:a:0","-shortest","-vf",
                         "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,fps=30",
                         "-c:v","libx264","-preset","veryfast","-crf","20","-c:a","aac","-b:a","192k",
                         "-pix_fmt","yuv420p","-movflags","+faststart",str(clip)]
                else:
                    cmd=["ffmpeg","-hide_banner","-loglevel","error","-y","-loop","1","-framerate","30","-i",str(visual),"-i",str(aud),
                         "-vf","scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,zoompan=z='min(zoom+0.00035,1.06)':d=1:s=1920x1080:fps=30",
                         "-c:v","libx264","-preset","veryfast","-crf","23","-c:a","aac","-b:a","160k",
                         "-shortest","-pix_fmt","yuv420p","-movflags","+faststart",str(clip)]
                subprocess.run(cmd,check=True,capture_output=True)
                clips.append(clip)
            listing=Path(tmp)/"concat.txt"
            listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in clips),encoding="utf-8")
            subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-y","-f","concat","-safe","0","-i",str(listing),
                            "-c","copy","-movflags","+faststart",str(output)],check=True,capture_output=True)
        if not output.is_file() or output.stat().st_size<1024:
            raise RuntimeError("FFmpeg did not create a valid MP4")
        return str(output)
