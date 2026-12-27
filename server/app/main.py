"""FastAPI API for Shining Save Studio's production coordinator."""
import hmac, os
from pathlib import Path
from fastapi import FastAPI, HTTPException, Header, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from .pipeline import ProductionPipeline
from .assembly import VideoAssembler
from .cinematic import ComfyUIProvider
from .capabilities import capability_report
from .coordinator import ProductionCoordinator, CoordinatorError
from .asset_store import AssetStore, AssetError

OUTPUT=Path(os.getenv("OUTPUT_DIR","/data/output")); OUTPUT.mkdir(parents=True,exist_ok=True)
DB_PATH=Path(os.getenv("COORDINATOR_DB_PATH",str(OUTPUT.parent/"studio.sqlite3")))
coordinator=ProductionCoordinator(DB_PATH)
ASSET_ROOT=Path(os.getenv("ASSET_DIR",str(OUTPUT.parent/"assets")))
asset_store=AssetStore(coordinator,ASSET_ROOT,int(os.getenv("MAX_UPLOAD_BYTES",str(250*1024*1024))))
app=FastAPI(title="Shining Save Studio Production API",version="1.4.0")
origins=[x.strip() for x in os.getenv("ALLOWED_ORIGINS","").split(",") if x.strip()]
app.add_middleware(CORSMiddleware,allow_origins=origins or ["http://localhost:8000"],allow_methods=["GET","POST"],allow_headers=["Authorization","Content-Type"])

class ProduceRequest(BaseModel):
    topic: str=Field(min_length=2,max_length=300)
class ProjectRequest(BaseModel):
    title: str=Field(min_length=1,max_length=200)
    mode: str="faceless"
    pillar: str="crossover"
    brief: dict=Field(default_factory=dict)
class JobRequest(BaseModel):
    workflow: str="topic_to_documentary"
    inputs: dict=Field(default_factory=dict)
    options: dict=Field(default_factory=dict)
    idempotency_key: str|None=Field(default=None,max_length=120)

def authorize(authorization):
    token=os.getenv("ENGINE_API_TOKEN","").strip()
    if token:
        supplied=(authorization or "").removeprefix("Bearer ").strip()
        if not hmac.compare_digest(token,supplied): raise HTTPException(401,"Invalid or missing engine token")

def api_error(exc):
    message=str(exc)
    status=404 if message.endswith("not found") else 400
    raise HTTPException(status,message)

def run_topic_job(job_id,topic):
    try:
        coordinator.update_job(job_id,status="running",stage="research",progress=3,message="Starting production")
        def progress(stage,message):
            if coordinator.get_job(job_id)["status"]=="cancelled":
                raise RuntimeError("Cancelled by user")
            stages={"research":12,"script":28,"narration":42,"visuals":62,"assembly":88}
            coordinator.update_job(job_id,status="running",stage=stage,progress=stages.get(stage,50),message=message)
        result=ProductionPipeline(OUTPUT).run(topic,progress)
        coordinator.update_job(job_id,status="completed",stage="completed",progress=100,message="Video ready",data={"result":result})
    except Exception as exc:
        try:
            if coordinator.get_job(job_id)["status"]!="cancelled":
                coordinator.update_job(job_id,status="failed",stage="failed",message="Production failed",error=str(exc))
        except CoordinatorError: pass

@app.get("/api/health")
def health():
    provider=ComfyUIProvider()
    return {"status":"ok","ffmpeg":VideoAssembler.has_ffmpeg(),
            "cinematic_configured":provider.configured,
            "cinematic_provider":"ComfyUI" if provider.configured else "graphic-fallback",
            "llm_configured":bool(os.getenv("OPENAI_API_KEY")),
            "auth_required":bool(os.getenv("ENGINE_API_TOKEN"))}
@app.get("/api/capabilities")
def capabilities():
    report=capability_report(OUTPUT)
    report["job_queue"]={"status":"sqlite_leased_worker","durable_jobs":True,"durable_queue":True,
                         "worker_leases":True,"restart_recovery":True,"multi_replica_safe":False,"database":str(DB_PATH.name)}
    report["asset_storage"]={"status":"local_filesystem","upload_api":True,"metadata_database":"SQLite",
                            "storage_directory":ASSET_ROOT.name,"persistent_mount_required":True}
    report["project_coordinator"]={"status":"available","database":"SQLite","durable_metadata":True,
                                   "supports_projects":True,"supports_job_events":True,
                                   "supports_idempotency":True,"supports_retry":True}
    return report

@app.post("/api/projects",status_code=201)
def create_project(req:ProjectRequest,authorization:str|None=Header(default=None)):
    authorize(authorization)
    try: return coordinator.create_project(req.title,req.mode,req.pillar,req.brief)
    except CoordinatorError as exc: api_error(exc)
@app.get("/api/projects")
def list_projects(limit:int=50,authorization:str|None=Header(default=None)):
    authorize(authorization); return {"projects":coordinator.list_projects(limit)}
@app.get("/api/projects/{project_id}")
def get_project(project_id:str,authorization:str|None=Header(default=None)):
    authorize(authorization)
    try: return coordinator.get_project(project_id)
    except CoordinatorError as exc: api_error(exc)
@app.post("/api/projects/{project_id}/jobs",status_code=202)
def create_project_job(project_id:str,req:JobRequest,authorization:str|None=Header(default=None)):
    authorize(authorization)
    if req.workflow!="topic_to_documentary":
        raise HTTPException(501,"This coordinator currently executes topic_to_documentary. Other workflow adapters are planned, not yet implemented.")
    topic=str(req.inputs.get("topic","")).strip()
    if len(topic)<2 or len(topic)>300: raise HTTPException(400,"inputs.topic must be 2–300 characters")
    try: job,created=coordinator.create_job(project_id,req.workflow,req.inputs,req.options,req.idempotency_key)
    except CoordinatorError as exc: api_error(exc)
    # The persistent worker polls SQLite and claims this job after commit.
    return {"job_id":job["id"],"project_id":project_id,"status":job["status"],"created":created,
            "status_url":f"/api/jobs/{job['id']}"}

@app.post("/api/projects/{project_id}/assets",status_code=201)
def upload_project_asset(project_id:str,file:UploadFile=File(...),authorization:str|None=Header(default=None)):
    authorize(authorization)
    try:
        asset=asset_store.save_upload(project_id,file)
        asset["download_url"]=f"/api/assets/{asset['id']}/download"
        return asset
    except (AssetError,CoordinatorError) as exc:
        message=str(exc)
        raise HTTPException(404 if message.endswith("not found") else 400,message)

@app.get("/api/projects/{project_id}/assets")
def list_project_assets(project_id:str,authorization:str|None=Header(default=None)):
    authorize(authorization)
    try:
        return {"assets":asset_store.list_assets(project_id)}
    except (AssetError,CoordinatorError) as exc:
        message=str(exc)
        raise HTTPException(404 if message.endswith("not found") else 400,message)

@app.get("/api/assets/{asset_id}/download")
def download_asset(asset_id:str,authorization:str|None=Header(default=None)):
    authorize(authorization)
    try:
        path,asset=asset_store.path_for(asset_id)
        return FileResponse(path,media_type=asset["mime_type"],
                            filename=asset["metadata"]["original_filename"])
    except AssetError as exc:
        message=str(exc)
        raise HTTPException(404 if message.endswith("not found") or message.endswith("missing from configured storage") else 400,message)

@app.get("/api/jobs/{job_id}")
def get_job(job_id:str,authorization:str|None=Header(default=None)):
    authorize(authorization)
    try:
        job=coordinator.get_job(job_id)
        result=next((e["data"].get("result") for e in reversed(job["events"]) if e["data"].get("result")),None)
        job["result"]=result
        return job
    except CoordinatorError as exc: api_error(exc)
@app.post("/api/jobs/{job_id}/retry")
def retry_job(job_id:str,authorization:str|None=Header(default=None)):
    authorize(authorization)
    try:
        job=coordinator.retry_job(job_id)
        topic=job["inputs"].get("topic","")
        if not topic: raise HTTPException(400,"This job has no retryable topic input")
        # The persistent worker claims the retried job from SQLite.
        return {"job_id":job_id,"status":"queued","attempt":job["attempt"]}
    except CoordinatorError as exc: api_error(exc)
@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id:str,authorization:str|None=Header(default=None)):
    authorize(authorization)
    try: return coordinator.cancel_job(job_id)
    except CoordinatorError as exc: api_error(exc)

# Backwards-compatible topic endpoint: creates a project and coordinated job.
@app.post("/api/produce",status_code=202)
def produce(req:ProduceRequest,authorization:str|None=Header(default=None)):
    authorize(authorization)
    try:
        project=coordinator.create_project(req.topic[:200],"faceless","crossover",{"topic":req.topic})
        job,created=coordinator.create_job(project["id"],"topic_to_documentary",{"topic":req.topic})
        # The persistent worker claims this job from SQLite.
        return {"job_id":job["id"],"project_id":project["id"],"status":"queued"}
    except CoordinatorError as exc: api_error(exc)

@app.get("/api/download/{job_id}")
def download(job_id:str,authorization:str|None=Header(default=None)):
    authorize(authorization)
    try:
        job=coordinator.get_job(job_id)
        result=next((e["data"].get("result") for e in reversed(job["events"]) if e["data"].get("result")),None)
        if not result: raise HTTPException(404,"Video not ready")
        relative=result.get("video","").removeprefix("/api/download/")
        path=OUTPUT/relative/"final.mp4"
        if not path.is_file(): raise HTTPException(404,"Video output not found on configured storage")
        return FileResponse(path,media_type="video/mp4",filename=f"shining-save-{job_id}.mp4")
    except CoordinatorError as exc: api_error(exc)


# Start the SQLite-backed leased worker only after the API module is ready.
# The same persistent database stores jobs and worker leases, enabling restart recovery.
from .worker import DurableWorker

durable_worker = DurableWorker(
    coordinator,
    run_topic_job,
    poll_seconds=int(os.getenv("WORKER_POLL_SECONDS", "2")),
    lease_seconds=int(os.getenv("WORKER_LEASE_SECONDS", "180")),
)

@app.on_event("startup")
def start_durable_worker():
    durable_worker.start()

@app.on_event("shutdown")
def stop_durable_worker():
    durable_worker.stop()
