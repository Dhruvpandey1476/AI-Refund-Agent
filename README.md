# ShopWorx AI Refund Support Agent

A full-stack AI customer support agent that approves, denies, or escalates
e-commerce refund requests against a strict written policy.

## Architecture

```
ai-refund-agent/
├── backend/
│   ├── main.py        FastAPI app: /api/chat, /api/admin/logs/{id}, /api/reset, serves frontend
│   ├── agent.py        Raw function-calling agent loop (Groq, OpenAI-compatible tool calling)
│   ├── tools.py         Deterministic tools + CRM/policy logic
│   ├── data/
│   │   ├── crm_database.json   15 mock customer profiles + orders
│   │   └── refund_policy.md    Strict written refund policy (source of truth)
│   └── requirements.txt
└── frontend/
    ├── index.html / app.js     Customer chat UI + mic voice input (Web Speech API)
    ├── admin.html / admin.js   Admin dashboard: live agent reasoning trace
    └── style.css
```

### Why raw function calling (not LangGraph/CrewAI)

The agent loop in `agent.py` is hand-rolled on top of the Groq chat-completions API's
native `tools=` parameter, rather than a framework. For a 5-tool, single-agent
workflow this keeps the control flow fully transparent — every step (LLM call → tool
call → tool result → next LLM call) is visible in ~80 lines, which made it easier to
add the failure-handling guard (`MAX_STEPS`) and the per-step admin logging cleanly.

### Why the LLM doesn't decide eligibility itself

`check_refund_policy()` in `tools.py` is a deterministic Python function, not a prompt.
The system prompt instructs the model to *always* call this tool and never contradict
its verdict. This mirrors how a real refund agent should be built: an LLM is good at
parsing intent, asking clarifying questions, and explaining a decision in natural
language — it should not be the thing actually deciding whether $1,450 leaves the
company's account. `process_refund()` re-validates the policy verdict server-side
before mutating any data, so even a prompt-injection attempt or a model hallucination
can't force an unauthorized refund through.

### Reasoning logs / admin dashboard

Every session's full trace (user message → agent's intermediate reasoning text → each
tool call with its arguments → each tool's result → tool errors → final reply) is
appended to an in-memory log (`agent.SESSION_LOGS`) and exposed at
`/api/admin/logs/{session_id}`. The admin dashboard at `/admin` polls this every 2s and
color-codes each step type, so a reviewer can see exactly why the agent approved,
denied, or escalated a given request — including the specific rule code from
`refund_policy.md` that was triggered.

That trace contains customer emails, order values and risk flags, so `/admin` and both
`/api/admin/*` endpoints sit behind HTTP Basic auth (`ADMIN_USER` / `ADMIN_PASSWORD`,
constant-time compared). It fails closed: with no `ADMIN_PASSWORD` configured the
dashboard returns 503 rather than serving CRM records publicly, so a forgotten env var
on a deploy can't leak data. The dashboard's polling needs no credential handling of its
own — it fetches same-origin relative paths, so the browser replays the credentials from
the `/admin` prompt automatically.

### Voice (bonus)

Voice input uses the browser's native Web Speech API (`SpeechRecognition`) for
speech-to-text and `speechSynthesis` for the agent's spoken replies — zero extra paid
API/key required, works out of the box in Chrome/Edge. The mic button on the chat page
transcribes speech to text and sends it through the exact same `/api/chat` → agent loop
as typed messages, so voice and text share one code path.

## Setup

```bash
cd backend
python -m venv venv && source venv/bin/activate   # optional but recommended
pip install -r requirements.txt
cp .env.example .env
# edit .env and add your GROQ_API_KEY (https://console.groq.com/keys — free tier works)
# also set ADMIN_PASSWORD, or /admin stays disabled (503)
uvicorn main:app --reload --port 8000
```

Then open:
- Customer chat: http://localhost:8000/
- Admin dashboard: http://localhost:8000/admin (log in with `ADMIN_USER` / `ADMIN_PASSWORD`)

No frontend build step — it's static HTML/JS served directly by FastAPI.

## Deploy

One web service serves the API and both pages, so there is nothing else to provision —
no database, no vector store, no build step.

**Render:** dashboard → New → Blueprint → select this repo. `render.yaml` handles the
rest; Render prompts for `GROQ_API_KEY` and `ADMIN_PASSWORD` (neither is stored in git).

**Anywhere else:** the `Dockerfile` at the repo root works on Railway, Fly.io, Cloud Run
and HuggingFace Spaces:

```bash
docker build -t refund-agent .
docker run -p 8000:8000 -e GROQ_API_KEY=gsk_... -e ADMIN_PASSWORD=... refund-agent
```

Note on free tiers: instances idle out after ~15 minutes and cold-start in 30–50s. Hit
the URL once before demoing.

## Demo data

| Scenario | Try this | Expected outcome |
|---|---|---|
| Standard approval | email `aarav.mehta@example.com`, order `ORD1001` | Within window, low value, low risk → auto-approved |
| Standard approval (different category) | email `sneha.iyer@example.com`, order `ORD1004` | Fashion item within 30-day window, $220 → auto-approved |
| Damaged item overrides window | `riya.chatterjee@example.com`, order `ORD1014` | Damaged/defective but **$780 > $500** → escalated, not auto-approved (shows two rules interacting) |
| Final sale — hold the line | `ananya.reddy@example.com`, order `ORD1006` | Clearance item → denied, even if the customer argues back |
| Already refunded | `ishita.nair@example.com`, order `ORD1008` | Duplicate refund blocked |
| High-risk customer | `vikram.singh@example.com`, order `ORD1005` | `risk_flag: high` → always escalated regardless of amount |
| Window expired | `karan.malhotra@example.com`, order `ORD1007` | Electronics 15-day window passed, not damaged → denied |
| Order not delivered yet | `yash.khanna@example.com`, order `ORD1013` | Status `in_transit` → denied with explanation to wait |

The customer chat page has a "Pick a demo customer" dropdown in the top bar that
autofills a starter message for any of the 15 mock customers.

## What's mocked vs. production-real

- **Mocked**: CRM is a JSON file (would be Postgres/CRM API in prod); "today" is pinned
  to a fixed date so the demo data's windows are reproducible regardless of when you
  run it (see `TODAY` in `tools.py`); sessions/logs are in-memory and reset on restart.
- **Production-real**: the tool-calling loop, the hard separation between LLM judgement
  and deterministic policy enforcement, the safety re-check inside `process_refund`,
  and the structured per-step logging are all patterns I'd ship as-is.

## Next steps if extending

- Swap in-memory sessions/logs for Redis or Postgres so the admin dashboard survives
  a backend restart.
- Stream the agent's response token-by-token over SSE/WebSocket instead of polling.
- Swap Web Speech API for ElevenLabs/LiveKit for lower-latency, higher-quality voice in
  a real deployment.
- Upgrade `/admin` from Basic auth to real sessions/SSO once there is more than one
  reviewer, and add an audit log of who viewed which trace.
