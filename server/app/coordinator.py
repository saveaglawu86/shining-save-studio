"""SQLite-backed project and production-job coordinator.

This is the first local-development persistence layer. It deliberately uses
SQLite and a single-process worker model; hosted multi-replica deployments
must move to PostgreSQL plus a durable queue before scaling.
"""
from __future__ import annotations
import json, sqlite3, threading, uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

PROJECT_MODES={"faceless","presenter","hybrid","footage_edit"}
PILLARS={"love_the_tropics","protect_the_tropics","crossover"}
JOB_STATUSES={"draft","queued","running","awaiting_approval","needs_input","retrying","completed","failed","cancelled"}
TRANSITIONS={
 "draft":{"queued","cancelled"},
 "queued":{"running","cancelled","failed"},
 "running":{"awaiting_approval","needs_input","completed","failed","cancelled","retrying"},
 "retrying":{"queued","failed","cancelled"},
 "awaiting_approval":{"running","cancelled","failed"},
 "needs_input":{"queued","cancelled"},
 "failed":{"queued","cancelled"},
 "completed":set(),"cancelled":set(),
}

def now():
    return datetime.now(timezone.utc).isoformat()

def uid(prefix):
    return prefix+"_"+uuid.uuid4().hex[:20]

class CoordinatorError(ValueError): pass

class ProductionCoordinator:
    def __init__(self, db_path):
        self.db_path=str(db_path)
        Path(self.db_path).parent.mkdir(parents=True,exist_ok=True)
        self._lock=threading.RLock()
        self._initialize()

    @contextmanager
    def _db(self):
        conn=sqlite3.connect(self.db_path,timeout=30)
        conn.row_factory=sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _initialize(self):
        with self._lock, self._db() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript("""
            CREATE TABLE IF NOT EXISTS projects(
              id TEXT PRIMARY KEY,title TEXT NOT NULL,mode TEXT NOT NULL,pillar TEXT NOT NULL,
              status TEXT NOT NULL,brief_json TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS assets(
              id TEXT PRIMARY KEY,project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
              kind TEXT NOT NULL,origin TEXT NOT NULL,status TEXT NOT NULL,storage_key TEXT,
              mime_type TEXT,metadata_json TEXT NOT NULL,created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS script_versions(
              id TEXT PRIMARY KEY,project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
              version INTEGER NOT NULL,body TEXT NOT NULL,status TEXT NOT NULL,created_at TEXT NOT NULL,
              UNIQUE(project_id,version));
            CREATE TABLE IF NOT EXISTS scenes(
              id TEXT PRIMARY KEY,project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
              position INTEGER NOT NULL,title TEXT NOT NULL,purpose TEXT NOT NULL,narration TEXT NOT NULL,
              visual_intent TEXT NOT NULL,status TEXT NOT NULL,created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS production_jobs(
              id TEXT PRIMARY KEY,project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
              workflow TEXT NOT NULL,status TEXT NOT NULL,stage TEXT NOT NULL,progress INTEGER NOT NULL,
              message TEXT NOT NULL,inputs_json TEXT NOT NULL,options_json TEXT NOT NULL,
              idempotency_key TEXT,attempt INTEGER NOT NULL DEFAULT 1,error TEXT,
              created_at TEXT NOT NULL,updated_at TEXT NOT NULL,
              UNIQUE(project_id,idempotency_key));
            CREATE TABLE IF NOT EXISTS job_events(
              id INTEGER PRIMARY KEY AUTOINCREMENT,job_id TEXT NOT NULL REFERENCES production_jobs(id) ON DELETE CASCADE,
              event_type TEXT NOT NULL,stage TEXT NOT NULL,message TEXT NOT NULL,data_json TEXT NOT NULL,
              created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS approvals(
              id TEXT PRIMARY KEY,project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
              job_id TEXT REFERENCES production_jobs(id) ON DELETE SET NULL,stage TEXT NOT NULL,
              decision TEXT NOT NULL,notes TEXT NOT NULL,created_at TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS idx_jobs_project ON production_jobs(project_id,created_at);
            CREATE INDEX IF NOT EXISTS idx_events_job ON job_events(job_id,id);
            """)

    def create_project(self,title,mode="faceless",pillar="crossover",brief=None):
        title=(title or "").strip()
        if not title or len(title)>200: raise CoordinatorError("Project title must be 1–200 characters")
        if mode not in PROJECT_MODES: raise CoordinatorError("Unsupported production mode")
        if pillar not in PILLARS: raise CoordinatorError("Unsupported Content Pillar")
        pid=uid("prj"); stamp=now(); brief=brief or {}
        with self._lock,self._db() as c:
            c.execute("INSERT INTO projects VALUES(?,?,?,?,?,?,?,?)",
              (pid,title,mode,pillar,"draft",json.dumps(brief,ensure_ascii=False),stamp,stamp))
        return self.get_project(pid)

    def list_projects(self,limit=50):
        with self._db() as c: rows=c.execute("SELECT * FROM projects ORDER BY updated_at DESC LIMIT ?",(max(1,min(int(limit),100)),)).fetchall()
        return [self._project_row(r) for r in rows]

    def _project_row(self,r):
        x=dict(r); x["brief"]=json.loads(x.pop("brief_json")); return x

    def get_project(self,project_id):
        with self._db() as c: r=c.execute("SELECT * FROM projects WHERE id=?",(project_id,)).fetchone()
        if not r: raise CoordinatorError("Project not found")
        return self._project_row(r)

    def create_job(self,project_id,workflow,inputs=None,options=None,idempotency_key=None):
        if not workflow or len(workflow)>80: raise CoordinatorError("A valid workflow is required")
        with self._lock,self._db() as c:
            if not c.execute("SELECT 1 FROM projects WHERE id=?",(project_id,)).fetchone():
                raise CoordinatorError("Project not found")
            if idempotency_key:
                existing=c.execute("SELECT * FROM production_jobs WHERE project_id=? AND idempotency_key=?",(project_id,idempotency_key)).fetchone()
                if existing: return self._job_row(existing),False
            jid=uid("job"); stamp=now()
            c.execute("""INSERT INTO production_jobs
              (id,project_id,workflow,status,stage,progress,message,inputs_json,options_json,idempotency_key,attempt,created_at,updated_at)
              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
              (jid,project_id,workflow,"queued","queued",0,"Production queued",
               json.dumps(inputs or {},ensure_ascii=False),json.dumps(options or {},ensure_ascii=False),
               idempotency_key,1,stamp,stamp))
            c.execute("UPDATE projects SET status='in_production',updated_at=? WHERE id=?",(stamp,project_id))
            self._event(c,jid,"queued","queued","Production queued",{})
            row=c.execute("SELECT * FROM production_jobs WHERE id=?",(jid,)).fetchone()
            return self._job_row(row),True

    def _job_row(self,r):
        x=dict(r); x["inputs"]=json.loads(x.pop("inputs_json")); x["options"]=json.loads(x.pop("options_json")); return x

    def get_job(self,job_id):
        with self._db() as c:
            r=c.execute("SELECT * FROM production_jobs WHERE id=?",(job_id,)).fetchone()
            if not r: raise CoordinatorError("Job not found")
            result=self._job_row(r)
            result["events"]=[dict(e) for e in c.execute("SELECT id,event_type,stage,message,data_json,created_at FROM job_events WHERE job_id=? ORDER BY id",(job_id,))]
            for e in result["events"]: e["data"]=json.loads(e.pop("data_json"))
            return result

    def _event(self,c,jid,event_type,stage,message,data):
        c.execute("INSERT INTO job_events(job_id,event_type,stage,message,data_json,created_at) VALUES(?,?,?,?,?,?)",
          (jid,event_type,stage,message,json.dumps(data or {},ensure_ascii=False),now()))

    def update_job(self,job_id,status=None,stage=None,progress=None,message=None,error=None,data=None):
        with self._lock,self._db() as c:
            r=c.execute("SELECT * FROM production_jobs WHERE id=?",(job_id,)).fetchone()
            if not r: raise CoordinatorError("Job not found")
            old=r["status"]; new=status or old
            if new not in JOB_STATUSES: raise CoordinatorError("Unsupported job status")
            if new!=old and new not in TRANSITIONS[old]:
                raise CoordinatorError(f"Invalid job transition: {old} -> {new}")
            p=r["progress"] if progress is None else int(progress)
            if not 0<=p<=100: raise CoordinatorError("Progress must be between 0 and 100")
            if new=="completed": p=100
            st=stage or r["stage"]; msg=message or r["message"]; stamp=now()
            c.execute("UPDATE production_jobs SET status=?,stage=?,progress=?,message=?,error=?,updated_at=? WHERE id=?",
              (new,st,p,msg,error,stamp,job_id))
            self._event(c,job_id,"status_changed" if new!=old else "progress",st,msg,data or ({"error":error} if error else {}))
            if new in ("completed","failed","cancelled"):
                c.execute("UPDATE projects SET status=?,updated_at=? WHERE id=?",
                  ("completed" if new=="completed" else ("failed" if new=="failed" else "draft"),stamp,r["project_id"]))
            return self.get_job(job_id)

    def retry_job(self,job_id):
        with self._lock,self._db() as c:
            r=c.execute("SELECT * FROM production_jobs WHERE id=?",(job_id,)).fetchone()
            if not r: raise CoordinatorError("Job not found")
            if r["status"] not in ("failed","needs_input"): raise CoordinatorError("Only failed or needs-input jobs can be retried")
            stamp=now()
            c.execute("UPDATE production_jobs SET status='queued',stage='queued',progress=0,message='Retry queued',error=NULL,attempt=attempt+1,updated_at=? WHERE id=?",(stamp,job_id))
            c.execute("UPDATE projects SET status='in_production',updated_at=? WHERE id=?",(stamp,r["project_id"]))
            self._event(c,job_id,"retry","queued","Retry queued",{"attempt":r["attempt"]+1})
        return self.get_job(job_id)

    def cancel_job(self,job_id):
        return self.update_job(job_id,status="cancelled",stage="cancelled",message="Cancelled by user")
