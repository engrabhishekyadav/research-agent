"""
server.py - FastAPI backend for the research agent.

    POST /runs                  start a run             -> {"run_id": ...}
    GET  /runs                  list saved runs
    GET  /runs/{id}             status (+ plan if waiting for approval, + report if done)
    GET  /runs/{id}/events      live progress as Server-Sent Events (SSE)
    POST /runs/{id}/approve     approve or edit the plan (resumes the paused graph)
    POST /runs/{id}/resume      continue an unfinished run (e.g. after a server restart)

How it works: each run executes the LangGraph graph in a background thread. The
thread appends progress events to an in-memory log. The /events endpoint streams
that log to the browser. The saved state itself lives in the SQLite checkpoint
(agent.db), so /runs/{id} still works after the server restarts.

Start it with:   uvicorn server:app --port 8000
"""
import asyncio
import json
import sqlite3
import threading
import uuid
from contextlib import closing
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from pydantic import BaseModel, Field

import runs
from graph import build_graph

CHECKPOINT_DB = "agent.db"
MAX_CONCURRENCY = 2                  # researchers per run (free-tier friendly)
RUN_SLOTS = threading.Semaphore(1)   # only ONE run does LLM work at a time
KEEPALIVE_SECONDS = 15

# One checkpointer shared by two compiled graphs. We use the "with approval" graph
# for every read and resume (it is a superset of the plain one).
_conn = sqlite3.connect(CHECKPOINT_DB, check_same_thread=False)
_checkpointer = SqliteSaver(_conn)
GRAPH_WITH_APPROVAL = build_graph(checkpointer=_checkpointer, require_approval=True)
GRAPH_PLAIN = build_graph(checkpointer=_checkpointer, require_approval=False)

app = FastAPI(title="Research Agent API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],  # React dev servers
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------- request models
class StartRequest(BaseModel):
    topic: str = Field(min_length=3, max_length=300)
    require_approval: bool = True


class ApproveRequest(BaseModel):
    sub_questions: list[str] | None = None   # None or empty = approve the plan as proposed


# ---------------------------------------------------------------- run registry
class RunState:
    """In-memory progress log of one run, shared between the worker thread and SSE clients."""

    def __init__(self, run_id: str, topic: str = ""):
        self.run_id = run_id
        self.topic = topic
        self.events: list[dict] = []
        self.lock = threading.Lock()
        self.active = False    # a worker thread is currently running or queued
        self.closed = False    # a final event (done / run_error) has been emitted

    def try_begin(self) -> bool:
        with self.lock:
            if self.active:
                return False
            self.active = True
            self.closed = False
            return True

    def set_idle(self) -> None:
        with self.lock:
            self.active = False

    def emit(self, type_: str, data: dict) -> None:
        with self.lock:
            self.events.append({"type": type_, "data": data})
            if type_ in ("done", "run_error"):
                self.closed = True

    def since(self, index: int):
        with self.lock:
            return list(self.events[index:]), self.closed


RUNS: dict[str, RunState] = {}
RUNS_LOCK = threading.Lock()


def _get_run(run_id: str, topic: str = "") -> RunState:
    with RUNS_LOCK:
        if run_id not in RUNS:
            RUNS[run_id] = RunState(run_id, topic)
        return RUNS[run_id]


def _config(run_id: str) -> dict:
    return {"configurable": {"thread_id": run_id}, "max_concurrency": MAX_CONCURRENCY}


def _db(fn, *args):
    """Run one runs.db operation on its own short-lived connection (thread-safe)."""
    with closing(runs.connect()) as conn:
        return fn(conn, *args)


# ---------------------------------------------------------------- helpers
def waiting_for_approval(snapshot) -> bool:
    return any(getattr(task, "interrupts", None) for task in snapshot.tasks)


def to_events(node_name: str, update) -> list[tuple[str, dict]]:
    """Translate one finished graph node into zero or more progress events."""
    if not isinstance(update, dict):      # e.g. the '__interrupt__' marker
        return []
    if node_name == "plan":
        return [("plan", {"sub_questions": update.get("sub_questions", [])})]
    if node_name == "approve_plan":
        return [("plan_approved", {"sub_questions": update.get("sub_questions", [])})]
    if node_name == "research":
        return [
            ("research_done", {"question": f["question"], "sources": len(f.get("sources", []))})
            for f in update.get("findings", [])
        ]
    if node_name == "reflect":
        return [("reflect", {"gaps": update.get("gaps", [])})]
    if node_name == "write_report":
        return [("report_drafted", {})]
    if node_name == "verify":
        return [("verification_done", {"verification": update.get("verification", {})})]
    return []


def format_sse(index: int, event: dict) -> str:
    return f"id: {index}\nevent: {event['type']}\ndata: {json.dumps(event['data'])}\n\n"


def _snapshot(run_id: str):
    snap = GRAPH_WITH_APPROVAL.get_state(_config(run_id))
    return snap if snap.values else None


def _snapshot_or_error(run_id: str):
    snap = _snapshot(run_id)
    if snap is None:
        if run_id in RUNS:
            raise HTTPException(409, "This run has not produced a plan yet. Try again in a moment.")
        raise HTTPException(404, "No run with that id.")
    return snap


def run_info(run_id: str) -> dict:
    run = RUNS.get(run_id)
    snap = _snapshot(run_id)
    if snap is None:
        if run is None:
            raise HTTPException(404, "No run with that id.")
        return {"run_id": run_id, "topic": run.topic, "status": "queued" if run.active else "unfinished"}

    values = snap.values
    if run and run.active:
        status = "running"
    elif not snap.next and values.get("final_report"):
        status = "done"
    elif waiting_for_approval(snap):
        status = "waiting_approval"
    else:
        status = "unfinished"

    info = {"run_id": run_id, "topic": values.get("topic", ""), "status": status}
    if status == "waiting_approval":
        info["sub_questions"] = values.get("sub_questions", [])
    if status == "done":
        info["report"] = values.get("final_report", "")
        info["verification"] = values.get("verification", {})
    return info


# ---------------------------------------------------------------- the worker thread
def _worker(run: RunState, graph, graph_input) -> None:
    def finish(type_: str, data: dict) -> None:
        run.set_idle()               # release BEFORE announcing, so a quick /approve is not refused
        run.emit(type_, data)

    run.emit("status", {"status": "queued"})
    try:
        with RUN_SLOTS:
            run.emit("status", {"status": "running"})
            _db(runs.set_status, run.run_id, "running")

            for step in graph.stream(graph_input, config=_config(run.run_id), stream_mode="updates"):
                for node_name, update in step.items():
                    for type_, data in to_events(node_name, update):
                        run.emit(type_, data)

            snapshot = GRAPH_WITH_APPROVAL.get_state(_config(run.run_id))
            if not snapshot.next:
                values = snapshot.values
                _db(runs.set_status, run.run_id, "done")
                finish("done", {
                    "report": values.get("final_report", ""),
                    "verification": values.get("verification", {}),
                })
            elif waiting_for_approval(snapshot):
                _db(runs.set_status, run.run_id, "waiting_approval")
                finish("approval_needed", {"sub_questions": snapshot.values.get("sub_questions", [])})
            else:
                raise RuntimeError("The run stopped unexpectedly. Call POST /runs/{id}/resume to continue.")
    except Exception as e:
        _db(runs.set_status, run.run_id, "failed")
        finish("run_error", {"message": f"{type(e).__name__}: {str(e)[:300]}"})
    finally:
        run.set_idle()


def _spawn(run: RunState, graph, graph_input) -> bool:
    if not run.try_begin():
        return False
    threading.Thread(target=_worker, args=(run, graph, graph_input), daemon=True).start()
    return True


# ---------------------------------------------------------------- endpoints
@app.get("/health")
def health():
    return {"ok": True}


@app.post("/runs", status_code=202)
def start_run(req: StartRequest):
    run_id = uuid.uuid4().hex[:8]
    _db(runs.add_run, run_id, req.topic)
    run = _get_run(run_id, req.topic)
    graph = GRAPH_WITH_APPROVAL if req.require_approval else GRAPH_PLAIN
    _spawn(run, graph, {"topic": req.topic})
    return {"run_id": run_id, "status": "queued"}


@app.get("/runs")
def list_runs():
    rows = _db(runs.list_runs)
    return [
        {"run_id": r[0], "topic": r[1], "status": r[2], "created": r[3]}
        for r in rows
    ]


@app.get("/runs/{run_id}")
def get_run(run_id: str):
    return run_info(run_id)


@app.post("/runs/{run_id}/approve", status_code=202)
def approve(run_id: str, req: ApproveRequest):
    snap = _snapshot_or_error(run_id)
    if not waiting_for_approval(snap):
        raise HTTPException(409, "This run is not waiting for approval.")

    edited = [q.strip() for q in (req.sub_questions or []) if q and q.strip()]
    questions = edited or snap.values.get("sub_questions", [])

    run = _get_run(run_id, snap.values.get("topic", ""))
    if not _spawn(run, GRAPH_WITH_APPROVAL, Command(resume=questions)):
        raise HTTPException(409, "This run is already being processed.")
    return {"run_id": run_id, "status": "queued", "sub_questions": questions}


@app.post("/runs/{run_id}/resume", status_code=202)
def resume(run_id: str):
    snap = _snapshot_or_error(run_id)
    if waiting_for_approval(snap):
        raise HTTPException(409, "This run is waiting for approval. Use POST /runs/{id}/approve.")
    if not snap.next:
        raise HTTPException(409, "This run is already finished.")

    run = _get_run(run_id, snap.values.get("topic", ""))
    if not _spawn(run, GRAPH_WITH_APPROVAL, None):     # None = continue from the last checkpoint
        raise HTTPException(409, "This run is already being processed.")
    return {"run_id": run_id, "status": "queued"}


@app.get("/runs/{run_id}/events")
async def events(run_id: str, request: Request):
    if run_id not in RUNS and _snapshot(run_id) is None:
        raise HTTPException(404, "No run with that id.")
    run = _get_run(run_id)

    # A run this server process has never seen (e.g. after a restart): report its saved state.
    if not run.events and not run.active:
        info = run_info(run_id)
        if info["status"] == "done":
            run.emit("done", {"report": info["report"], "verification": info["verification"]})
        elif info["status"] == "waiting_approval":
            run.emit("approval_needed", {"sub_questions": info["sub_questions"]})
        else:
            run.emit("status", {"status": info["status"]})

    last_id = request.headers.get("last-event-id", "")
    index = int(last_id) + 1 if last_id.isdigit() else 0   # lets a browser resume after a dropped connection

    async def stream():
        nonlocal index
        quiet = 0.0
        while True:
            if await request.is_disconnected():
                return
            new, closed = run.since(index)
            for event in new:
                yield format_sse(index, event)
                index += 1
                quiet = 0.0
            if closed and not new:
                return
            await asyncio.sleep(0.3)
            quiet += 0.3
            if quiet >= KEEPALIVE_SECONDS:
                yield ": keepalive\n\n"
                quiet = 0.0

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/")
def demo_page():
    page = Path(__file__).parent / "demo.html"
    if not page.exists():
        raise HTTPException(404, "demo.html not found next to server.py")
    return FileResponse(page)