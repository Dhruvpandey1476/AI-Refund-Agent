const sessionId = "sess_" + Math.random().toString(36).slice(2, 10);
const messagesEl = document.getElementById("messages");
const form = document.getElementById("chatForm");
const input = document.getElementById("chatInput");
const micBtn = document.getElementById("micBtn");
const micStatus = document.getElementById("micStatus");
const resetBtn = document.getElementById("resetBtn");
const customerPicker = document.getElementById("customerPicker");
const suggestionsEl = document.getElementById("suggestions");

function addMessage(role, text) {
  const div = document.createElement("div");
  div.className = "msg " + role;
  div.textContent = text;
  messagesEl.appendChild(div);
  messagesEl.scrollTop = messagesEl.scrollHeight;
  return div;
}

function speak(text) {
  if (!("speechSynthesis" in window)) return;
  const utter = new SpeechSynthesisUtterance(text);
  utter.rate = 1.02;
  window.speechSynthesis.cancel();
  window.speechSynthesis.speak(utter);
}

async function sendMessage(text) {
  if (!text.trim()) return;
  if (suggestionsEl) suggestionsEl.hidden = true;
  addMessage("user", text);
  input.value = "";
  const typingEl = addMessage("typing", "Ava is thinking…");

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, message: text }),
    });
    const data = await res.json();
    typingEl.remove();
    addMessage("agent", data.reply);
    speak(data.reply);
  } catch (err) {
    typingEl.remove();
    addMessage("system", "Network error talking to the agent backend.");
    console.error(err);
  }
}

form.addEventListener("submit", (e) => {
  e.preventDefault();
  sendMessage(input.value);
});

resetBtn.addEventListener("click", async () => {
  await fetch("/api/reset", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId }),
  });
  messagesEl.innerHTML = "";
  addMessage("system", "Started a new conversation.");
  greet();
  suggestionsEl.hidden = false;
});

function greet() {
  addMessage(
    "agent",
    "Hi, I'm Ava — ShopWorx's refund support agent. Tell me your email and the " +
    "order you're asking about, and I'll check it against our refund policy and " +
    "give you a decision with the reason behind it."
  );
}

// Prefilled starters using accounts from the sample store, so a first-time
// visitor reaches a real policy decision without knowing an order id. The second
// one is the interesting case: damaged goods over the manual-review threshold.
const STARTERS = [
  {
    label: "Refund a recent order",
    message: "Hi, my email is aarav.mehta@example.com. I'd like a refund for order ORD1001.",
  },
  {
    label: "My order arrived damaged",
    message: "Hi, my email is riya.chatterjee@example.com. My order ORD1014 arrived " +
             "damaged and I'd like a refund.",
  },
];

function renderStarters() {
  const label = document.createElement("div");
  label.className = "chip-label";
  label.textContent = "Try one";
  suggestionsEl.appendChild(label);

  STARTERS.forEach((s) => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "chip";
    chip.textContent = s.label;
    chip.addEventListener("click", () => {
      suggestionsEl.hidden = true;
      sendMessage(s.message);
    });
    suggestionsEl.appendChild(chip);
  });
  suggestionsEl.hidden = false;
}

greet();
renderStarters();

// ---- Voice input via Web Speech API (Chrome) — bonus voice component ----
const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
let recognizer = null;
let recording = false;

if (SpeechRecognition) {
  recognizer = new SpeechRecognition();
  recognizer.lang = "en-US";
  recognizer.interimResults = false;
  recognizer.maxAlternatives = 1;

  recognizer.onstart = () => {
    recording = true;
    micBtn.classList.add("recording");
    micStatus.textContent = "Listening… speak now.";
  };
  recognizer.onerror = (e) => {
    micStatus.textContent = "Mic error: " + e.error;
  };
  recognizer.onend = () => {
    recording = false;
    micBtn.classList.remove("recording");
  };
  recognizer.onresult = (e) => {
    const transcript = e.results[0][0].transcript;
    micStatus.textContent = "Heard: \"" + transcript + "\"";
    sendMessage(transcript);
  };

  micBtn.addEventListener("click", () => {
    if (recording) {
      recognizer.stop();
    } else {
      recognizer.start();
    }
  });
} else {
  micBtn.disabled = true;
  micStatus.textContent = "Voice input needs Chrome/Edge (Web Speech API not supported here).";
}

// ---- Account switcher: autofills a message for the selected account ----
fetch("/api/customers")
  .then((r) => r.json())
  .then((customers) => {
    customers.forEach((c) => {
      const opt = document.createElement("option");
      opt.value = JSON.stringify({ email: c.email, order: c.orders[0]?.order_id });
      opt.textContent = `${c.name} — ${c.orders[0]?.item || "no orders"}`;
      customerPicker.appendChild(opt);
    });
  })
  .catch(() => {});

customerPicker.addEventListener("change", () => {
  if (!customerPicker.value) return;
  const { email, order } = JSON.parse(customerPicker.value);
  input.value = `Hi, my email is ${email}. I'd like a refund for order ${order}.`;
  input.focus();
});
