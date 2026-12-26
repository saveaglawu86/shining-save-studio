"""FastAPI service for Shining Save Studio's optional cloud production engine."""
import os, threading, uuid
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from fastapi import FastAPI, HTTPException, Header, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from .pipeline import ProductionPipeline
from .assembly import VideoAssembler

OUTPUT=Path(os.getenv("OUTPUT_DIR","/data/output")); OUTPUT.mkdir(parents=True,exist_ok=True)
app=FastAPI(title="Shining Save Studio Production API",version="1.0.0")
origins=[x.strip() for x in os.getenv("ALLOWED_ORIGINS","").split(",") if x.strip()]
app.add_middleware(CORSMiddleware,allow_origins=origins or ["http://localhost:8000"],allow_methods=["GET","POST"],allow_headers=["Authorization","Content-Type"])
jobs={}; lock=threading.Lock(); pool=ThreadPoolExecutor(max_workers=max(1,int(os.getenv("WORKERS","1"))))
class ProduceRequest(BaseModel):
    topic: str=Field(min_length=2,max_length=300)
def authorize(authorization):
    token=os.getenv("ENGINE_API_TOKEN","").strip()
    if not token: return
    supplied=(authorization or "").removeprefix("Bearer ").strip()
    import hmac
    if not hmac.compare_digest(token,supplied): raise HTTPException(401,"Invalid or missing engine token")
def worker(job_id,topic):
    def progress(stage,message):
        with lock: jobs[job_id].update(status=stage,message=message)
    try:
        result=ProductionPipeline(OUTPUT).run(topic,progress)
        with lock: jobs[job_id].update(status="completed",message="Video ready",result=result)
    except Exception as exc:
        with lock: jobs[job_id].update(status="failed",message=str(exc),error=str(exc))
@app.get("/api/health")
def health():
    return {"status":"ok","ffmpeg":VideoAssembler.has_ffmpeg(),"llm_configured":bool(os.getenv("OPENAI_API_KEY")),"auth_required":bool(os.getenv("ENGINE_API_TOKEN"))}
@app.post("/api/produce")
def produce(req:ProduceRequest,background:BackgroundTasks,authorization:str|None=Header(default=None)):
    authorize(authorization); job=uuid.uuid4().hex[:12]
    with lock: jobs[job]={"job_id":job,"topic":req.topic,"status":"queued","message":"Queued","result":None}
    pool.submit(worker,job,req.topic)
    return {"job_id":job,"status":"queued"}
@app.get("/api/jobs/{job_id}")
def get_job(job_id:str,authorization:str|None=Header(default=None)):
    authorize(authorization)
    with lock:
        if job_id not in jobs: raise HTTPException(404,"Job not found")
        return dict(jobs[job_id])
@app.get("/api/download/{job_id}")
def download(job_id:str,authorization:str|None=Header(default=None)):
    authorize(authorization); path=OUTPUT/job_id/"final.mp4"
    if not path.is_file(): raise HTTPException(404,"Video not ready")
    return FileResponse(path,media_type="video/mp4",filename=f"shining-save-{job_id}.mp4")
