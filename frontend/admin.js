const traceEl = document.getElementById("trace");
const sessionPicker = document.getElementById("sessionPicker");
const refreshBtn = document.getElementById("refreshBtn");
const autoRefreshBox = document.getElementById("autoRefresh");

let currentSession = null;
let pollHandle = null;

function fmtTime(ts) {
  return new Date(ts * 1000).toLocaleTimeString();
}

function renderEntry(entry) {
  const div = document.createElement("div");
  div.className = "trace-item " + entry.type;

  const tag = document.createElement("span");
  tag.className = "tag";
  tag.textContent = `${entry.type.replace("_", " ")} · ${fmtTime(entry.ts)}`;
  div.appendChild(tag);

  if (entry.type === "user_message" || entry.type === "agent_thought" || entry.type === "agent_response" || entry.type === "error") {
    const p = document.createElement("div");
    p.textContent = entry.content;
    div.appendChild(p);
  } else if (entry.type === "tool_call") {
    const p = document.createElement("div");
    p.innerHTML = `<strong>${entry.tool}</strong>(${Object.entries(entry.args || {}).map(([k, v]) => `${k}="${v}"`).join(", ")})`;
    div.appendChild(p);
  } else if (entry.type === "tool_result") {
    const p = document.createElement("div");
    p.innerHTML = `<strong>${entry.tool}</strong> returned:`;
    div.appendChild(p);
    const pre = document.createElement("pre");
    pre.textContent = JSON.stringify(entry.result, null, 2);
    div.appendChild(pre);
  } else if (entry.type === "tool_error") {
    const p = document.createElement("div");
    p.innerHTML = `<strong>${entry.tool}</strong> failed: ${entry.error}`;
    div.appendChild(p);
  }
  return div;
}

async function loadSessions() {
  try {
    const res = await fetch("/api/admin/sessions");
    const data = await res.json();
    const existing = new Set(Array.from(sessionPicker.options).map((o) => o.value));
    data.sessions.forEach((s) => {
      if (!existing.has(s)) {
        const opt = document.createElement("option");
        opt.value = s;
        opt.textContent = s;
        sessionPicker.appendChild(opt);
      }
    });
    if (!currentSession && data.sessions.length) {
      currentSession = data.sessions[data.sessions.length - 1];
      sessionPicker.value = currentSession;
    }
  } catch (e) {
    console.error(e);
  }
}

async function loadTrace() {
  if (!currentSession) {
    traceEl.innerHTML = '<p class="muted">No active sessions yet. Start a chat on the customer page.</p>';
    return;
  }
  try {
    const res = await fetch(`/api/admin/logs/${currentSession}`);
    const data = await res.json();
    traceEl.innerHTML = "";
    data.logs.forEach((entry) => traceEl.appendChild(renderEntry(entry)));
    traceEl.scrollTop = traceEl.scrollHeight;
  } catch (e) {
    console.error(e);
  }
}

sessionPicker.addEventListener("change", () => {
  currentSession = sessionPicker.value;
  loadTrace();
});

refreshBtn.addEventListener("click", () => {
  loadSessions();
  loadTrace();
});

function startPolling() {
  if (pollHandle) clearInterval(pollHandle);
  pollHandle = setInterval(() => {
    if (!autoRefreshBox.checked) return;
    loadSessions();
    loadTrace();
  }, 2000);
}

loadSessions().then(loadTrace);
startPolling();
