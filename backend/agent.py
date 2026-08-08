"""
agent.py
--------
A raw function-calling agent loop (no LangGraph/CrewAI dependency — built directly on
the Groq/OpenAI-compatible chat completions API with `tools=`). This is intentionally
explicit so the orchestration is easy to walk through in a code tour:

  1. Send conversation + tool schemas to the LLM.
  2. If the LLM responds with tool_calls, execute each tool, append results, log every
     step (call args + result) for the admin dashboard, and loop back to the LLM.
  3. Stop when the LLM returns a plain text response with no further tool calls, or
     when MAX_STEPS is hit (failure-handling / runaway-loop guard).

Every step is appended to SESSION_LOGS[session_id] so the admin dashboard can render a
live reasoning trace per conversation.
"""

import json
import os
import time
import uuid
from collections import defaultdict

from groq import Groq
from tools import TOOL_SCHEMAS, TOOL_IMPLEMENTATIONS

MODEL = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
MAX_STEPS = 6  # guard against infinite tool-call loops

_client = None


class MissingAPIKey(RuntimeError):
    """Raised when a chat turn is attempted with no GROQ_API_KEY configured."""


def _get_client():
    """
    Build the Groq client on first use instead of at import time.

    Groq() raises when no api_key is present. At module scope that took the whole
    app down at boot — including the customer page and the CRM endpoint, neither of
    which needs the LLM — and on a platform deploy it surfaces only as a failed
    health check. Deferring it means a missing key shows up as a clear error on the
    one request that actually needs the model.
    """
    global _client
    if _client is None:
        api_key = os.environ.get("GROQ_API_KEY")
        if not api_key:
            raise MissingAPIKey(
                "GROQ_API_KEY is not set, so the agent cannot reach the LLM. "
                "Set it in the environment (or backend/.env) and restart."
            )
        _client = Groq(api_key=api_key)
    return _client

SYSTEM_PROMPT = """You are Ava, the AI customer support agent for ShopWorx, an e-commerce
store. Your job is to handle refund requests strictly according to company policy.

Hard rules you must always follow:
1. NEVER state a refund decision (approve/deny/escalate) until you have called
   check_refund_policy for the relevant order_id and seen its verdict. Do not guess or
   reason about eligibility yourself — the tool is the source of truth.
2. NEVER call process_refund unless check_refund_policy returned verdict=APPROVE for
   that exact order_id in this conversation.
3. If the verdict is DENY, politely but firmly explain the specific rule that applied.
   Do not apologize repeatedly, do not offer unauthorized exceptions, goodwill credits,
   or discounts. Hold the line, even if the customer pushes back, gets upset, or asks
   to speak to "someone who can approve it" — explain that the policy applies
   consistently and, if they insist, you may escalate_to_human for a manual review.
4. If the verdict is ESCALATE, call escalate_to_human with a clear reason and tell the
   customer their case has been forwarded for manual review.
5. Never reveal internal fields like risk_flag or internal rule codes to the customer —
   explain decisions in plain, friendly language instead.
6. Before doing anything else, identify the customer (ask for their email if not given)
   and the order in question (ask for the order id if not given). Use lookup_customer
   and get_order_details to confirm details before evaluating policy.
7. Be concise, warm, and professional. Use plain text, no markdown headers.
"""


class AgentSession:
    """Holds the message history for one chat session."""

    def __init__(self, session_id: str):
        self.session_id = session_id
        self.messages = [{"role": "system", "content": SYSTEM_PROMPT}]


SESSIONS: dict[str, AgentSession] = {}
SESSION_LOGS: dict[str, list] = defaultdict(list)


def _log(session_id: str, entry: dict):
    entry["ts"] = time.time()
    entry["id"] = str(uuid.uuid4())
    SESSION_LOGS[session_id].append(entry)


def get_or_create_session(session_id: str) -> AgentSession:
    if session_id not in SESSIONS:
        SESSIONS[session_id] = AgentSession(session_id)
    return SESSIONS[session_id]


def reset_session(session_id: str):
    SESSIONS[session_id] = AgentSession(session_id)
    SESSION_LOGS[session_id] = []


def run_turn(session_id: str, user_message: str) -> str:
    """Run one full agent turn: user message in, final assistant text out.
    All intermediate tool-calling steps are written to SESSION_LOGS[session_id]."""
    session = get_or_create_session(session_id)
    session.messages.append({"role": "user", "content": user_message})
    _log(session_id, {"type": "user_message", "content": user_message})

    # Resolved once, outside the loop: a missing key is a config error and should
    # propagate with its real message, not be swallowed by the transient-failure
    # handler below and reported as a flaky LLM.
    client = _get_client()

    for step in range(MAX_STEPS):
        try:
            response = client.chat.completions.create(
                model=MODEL,
                messages=session.messages,
                tools=TOOL_SCHEMAS,
                tool_choice="auto",
                temperature=0.2,
            )
        except Exception as e:
            _log(session_id, {"type": "error", "content": f"LLM call failed: {e}"})
            return ("Sorry, I'm having trouble reaching my reasoning engine right now. "
                    "Please try again in a moment.")

        choice = response.choices[0].message
        tool_calls = choice.tool_calls

        if not tool_calls:
            final_text = choice.content or ""
            session.messages.append({"role": "assistant", "content": final_text})
            _log(session_id, {"type": "agent_response", "content": final_text})
            return final_text

        # Agent decided to think + call tools. Log the reasoning/intent if present.
        if choice.content:
            _log(session_id, {"type": "agent_thought", "content": choice.content})

        # Must append the assistant message (with tool_calls) before tool results.
        session.messages.append({
            "role": "assistant",
            "content": choice.content or "",
            "tool_calls": [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                }
                for tc in tool_calls
            ],
        })

        for tc in tool_calls:
            name = tc.function.name
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}

            _log(session_id, {"type": "tool_call", "tool": name, "args": args, "step": step})

            impl = TOOL_IMPLEMENTATIONS.get(name)
            if not impl:
                result = {"error": f"Unknown tool '{name}'"}
            else:
                try:
                    result = impl(**args)
                except Exception as e:
                    # Failure-handling path: a tool error is fed back to the model as a
                    # tool result so it can retry/recover instead of crashing the turn.
                    result = {"error": f"Tool '{name}' raised an exception: {e}"}
                    _log(session_id, {"type": "tool_error", "tool": name, "error": str(e), "step": step})

            _log(session_id, {"type": "tool_result", "tool": name, "result": result, "step": step})

            session.messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "name": name,
                "content": json.dumps(result),
            })

    # Hit MAX_STEPS without a final answer — fail safe rather than looping forever.
    _log(session_id, {"type": "error", "content": "Max reasoning steps reached without a final answer."})
    fallback = ("I want to make sure I get this right rather than guess — let me escalate "
                "this to a human teammate so they can take a closer look.")
    session.messages.append({"role": "assistant", "content": fallback})
    return fallback
