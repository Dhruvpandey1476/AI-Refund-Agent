"""
main.py
-------
FastAPI entrypoint. Exposes:
  POST /api/chat            -> send a customer message, get the agent's reply
  GET  /api/admin/logs/{id} -> reasoning trace for one session (polled by admin UI)
  GET  /api/admin/sessions  -> list of active session ids
  POST /api/reset           -> reset a session (start a fresh conversation)
  GET  /api/customers       -> list mock CRM customers (for the demo dropdown)

Also serves the static frontend (customer chat + admin dashboard) directly so the
whole thing runs from a single process during local dev / the Loom demo.
"""

import os
import sys
from dotenv import load_dotenv
load_dotenv()
sys.path.insert(0, os.path.dirname(__file__))

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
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


class ChatRequest(BaseModel):
    session_id: str
    message: str


class ResetRequest(BaseModel):
    session_id: str


@app.post("/api/chat")
def chat(req: ChatRequest):
    if not req.message.strip():
        raise HTTPException(400, "Empty message")
    reply = agent.run_turn(req.session_id, req.message)
    return {"reply": reply}


@app.post("/api/reset")
def reset(req: ResetRequest):
    agent.reset_session(req.session_id)
    return {"ok": True}


@app.get("/api/admin/logs/{session_id}")
def get_logs(session_id: str):
    return {"logs": agent.SESSION_LOGS.get(session_id, [])}


@app.get("/api/admin/sessions")
def list_sessions():
    return {"sessions": list(agent.SESSIONS.keys())}


@app.get("/api/customers")
def list_customers():
    return tools._DB["customers"]


@app.get("/")
def index():
    return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))


@app.get("/admin")
def admin_page():
    return FileResponse(os.path.join(FRONTEND_DIR, "admin.html"))


app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
