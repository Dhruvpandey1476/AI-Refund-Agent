"""
main.py
-------
FastAPI entrypoint. Exposes:
  POST /api/chat            -> send a customer message, get the agent's reply
  GET  /api/admin/logs/{id} -> reasoning trace for one session (polled by admin UI)
  GET  /api/admin/sessions  -> list of active session ids
  POST /api/reset           -> reset a session (start a fresh conversation)
  GET  /api/customers       -> list mock CRM customers (for the demo dropdown)

The /admin page and the two /api/admin/* endpoints require HTTP Basic auth
(ADMIN_USER / ADMIN_PASSWORD). Because admin.js fetches same-origin relative
paths, the browser replays the credentials from the /admin prompt automatically.

Also serves the static frontend (customer chat + admin dashboard) directly so the
whole thing runs from a single process during local dev / the Loom demo.
"""

import os
import secrets
import sys
from dotenv import load_dotenv
load_dotenv()
sys.path.insert(0, os.path.dirname(__file__))

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

import agent
import tools

app = FastAPI(title="AI Refund Support Agent")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend")

# --- Admin auth ---------------------------------------------------------------
# The reasoning trace exposes customer emails, order values and risk flags, so
# the dashboard and the endpoints behind it sit behind HTTP Basic.
security = HTTPBasic()
ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")


def require_admin(credentials: HTTPBasicCredentials = Depends(security)):
    """
    Gate the admin dashboard and its data endpoints.

    Fails closed: with no ADMIN_PASSWORD configured the dashboard is disabled
    rather than public, so a forgotten env var can't quietly expose CRM records.
    compare_digest keeps the check constant-time against timing attacks.
    """
    if not ADMIN_PASSWORD:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Admin dashboard disabled: set ADMIN_PASSWORD to enable it.",
        )
    user_ok = secrets.compare_digest(
        credentials.username.encode("utf-8"), ADMIN_USER.encode("utf-8")
    )
    pass_ok = secrets.compare_digest(
        credentials.password.encode("utf-8"), ADMIN_PASSWORD.encode("utf-8")
    )
    if not (user_ok and pass_ok):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Invalid admin credentials",
            headers={"WWW-Authenticate": "Basic"},
        )


class ChatRequest(BaseModel):
    session_id: str
    message: str


class ResetRequest(BaseModel):
    session_id: str


@app.post("/api/chat")
def chat(req: ChatRequest):
    if not req.message.strip():
        raise HTTPException(400, "Empty message")
    try:
        reply = agent.run_turn(req.session_id, req.message)
    except agent.MissingAPIKey as exc:
        # Config error, not a model failure — say so plainly instead of returning a
        # 500 that looks like a bug in the agent.
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return {"reply": reply}


@app.post("/api/reset")
def reset(req: ResetRequest):
    agent.reset_session(req.session_id)
    return {"ok": True}


@app.get("/api/admin/logs/{session_id}", dependencies=[Depends(require_admin)])
def get_logs(session_id: str):
    return {"logs": agent.SESSION_LOGS.get(session_id, [])}


@app.get("/api/admin/sessions", dependencies=[Depends(require_admin)])
def list_sessions():
    return {"sessions": list(agent.SESSIONS.keys())}


@app.get("/api/customers")
def list_customers():
    return tools._DB["customers"]


@app.get("/")
def index():
    return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))


@app.get("/admin", dependencies=[Depends(require_admin)])
def admin_page():
    return FileResponse(os.path.join(FRONTEND_DIR, "admin.html"))


app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
