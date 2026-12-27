"""FastAPI service for Shining Save Studio's optional cloud production engine."""
import hmac, json, os, sqlite3, threading, uuid
from contextlib import contextmanager
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from fastapi import FastAPI, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from .pipeline import ProductionPipeline
from .assembly import VideoAssembler
from .cinematic import ComfyUIProvider
from .capabilities import capability_report

OUTPUT=Path(os.getenv("OUTPUT_DIR","/data/output")); OUTPUT.mkdir(parents=True,exist_ok=True)
DB_PATH=Path(os.getenv("JOBS_DB_PATH",str(OUTPUT.parent/"jobs.sqlite3"))); DB_PATH.parent.mkdir(parents=True,exist_ok=True)
def db():
    conn=sqlite3.connect(DB_PATH,timeout=30)
    conn.execute("CREATE TABLE IF NOT EXISTS jobs (job_id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
    return conn
@contextmanager
def connection():
    conn=db()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()
def persist(job):
    with connection() as conn:
        conn.execute("INSERT OR REPLACE INTO jobs(job_id,payload) VALUES (?,?)",(job["job_id"],json.dumps(job,ensure_ascii=False)))
def load_jobs():
    with connection() as conn: rows=conn.execute("SELECT payload FROM jobs").fetchall()
    loaded={}
    for (raw,) in rows:
        try:
            item=json.loads(raw)
            if item.get("status") not in ("completed","failed"):
                item.update(status="failed",message="The server restarted while this job was running.",error="Interrupted by server restart")
                persist(item)
            loaded[item["job_id"]]=item
        except (ValueError,KeyError,TypeError): continue
    return loaded

app=FastAPI(title="Shining Save Studio Production API",version="1.3.0")
origins=[x.strip() for x in os.getenv("ALLOWED_ORIGINS","").split(",") if x.strip()]
app.add_middleware(CORSMiddleware,allow_origins=origins or ["http://localhost:8000"],allow_methods=["GET","POST"],allow_headers=["Authorization","Content-Type"])
jobs=load_jobs(); lock=threading.Lock(); pool=ThreadPoolExecutor(max_workers=max(1,int(os.getenv("WORKERS","1"))))
class ProduceRequest(BaseModel):
    topic: str=Field(min_length=2,max_length=300)
def authorize(authorization):
    token=os.getenv("ENGINE_API_TOKEN","").strip()
    if not token: return
    supplied=(authorization or "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(token,supplied): raise HTTPException(401,"Invalid or missing engine token")
def worker(job_id,topic):
    def progress(stage,message):
        with lock:
            jobs[job_id].update(status=stage,message=message); persist(jobs[job_id])
    try:
        result=ProductionPipeline(OUTPUT).run(topic,progress)
        with lock:
            jobs[job_id].update(status="completed",message="Video ready",result=result); persist(jobs[job_id])
    except Exception as exc:
        with lock:
            jobs[job_id].update(status="failed",message=str(exc),error=str(exc)); persist(jobs[job_id])
@app.get("/api/health")
def health():
    return {"status":"ok","ffmpeg":VideoAssembler.has_ffmpeg(),
            "cinematic_configured":ComfyUIProvider().configured,
            "cinematic_provider":"ComfyUI" if ComfyUIProvider().configured else "graphic-fallback",
            "llm_configured":bool(os.getenv("OPENAI_API_KEY")),
            "auth_required":bool(os.getenv("ENGINE_API_TOKEN"))}
@app.get("/api/capabilities")
def capabilities():
    """Return explicit configured, available and not-yet-built production capabilities."""
    return capability_report(OUTPUT)
@app.post("/api/produce")
def produce(req:ProduceRequest,authorization:str|None=Header(default=None)):
    authorize(authorization); job_id=uuid.uuid4().hex[:12]
    job={"job_id":job_id,"topic":req.topic,"status":"queued","message":"Queued","result":None}
    with lock: jobs[job_id]=job; persist(job)
    pool.submit(worker,job_id,req.topic)
    return {"job_id":job_id,"status":"queued"}
@app.get("/api/jobs/{job_id}")
def get_job(job_id:str,authorization:str|None=Header(default=None)):
    authorize(authorization)
    with lock:
        if job_id not in jobs: raise HTTPException(404,"Job not found")
        return dict(jobs[job_id])
@app.get("/api/download/{job_id}")
def download(job_id:str,authorization:str|None=Header(default=None)):
    authorize(authorization); path=OUTPUT/job_id/"final.mp4"
    if not path.is_file(): raise HTTPException(404,"Video not ready or output storage was reset")
    return FileResponse(path,media_type="video/mp4",filename=f"shining-save-{job_id}.mp4")
