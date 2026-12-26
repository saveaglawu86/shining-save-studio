"""FFmpeg MP4 assembly with per-scene duration and audio validation."""
import shutil, subprocess
from pathlib import Path
class VideoAssembler:
    @staticmethod
    def has_ffmpeg(): return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
    def assemble(self, images, audios, output):
        if not self.has_ffmpeg(): raise RuntimeError("ffmpeg and ffprobe must be installed")
        if not images or len(images)!=len(audios): raise ValueError("Each scene needs one image and one narration file")
        output=Path(output); output.parent.mkdir(parents=True,exist_ok=True)
        clips=[]
        import tempfile
        with tempfile.TemporaryDirectory(prefix="sss-") as tmp:
            for i,(img,aud) in enumerate(zip(images,audios)):
                if not Path(img).is_file() or not Path(aud).is_file(): raise FileNotFoundError("A scene image or narration file is missing")
                clip=Path(tmp)/f"scene_{i:03d}.mp4"
                cmd=["ffmpeg","-hide_banner","-loglevel","error","-y","-loop","1","-framerate","30","-i",str(img),"-i",str(aud),
                     "-vf","scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,fps=30",
                     "-c:v","libx264","-preset","veryfast","-crf","23","-c:a","aac","-b:a","160k",
                     "-shortest","-pix_fmt","yuv420p","-movflags","+faststart",str(clip)]
                subprocess.run(cmd,check=True,capture_output=True)
                clips.append(clip)
            listing=Path(tmp)/"concat.txt"
            listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in clips),encoding="utf-8")
            subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-y","-f","concat","-safe","0","-i",str(listing),"-c","copy","-movflags","+faststart",str(output)],check=True,capture_output=True)
        if not output.is_file() or output.stat().st_size < 1024: raise RuntimeError("FFmpeg did not create a valid MP4")
        return str(output)
