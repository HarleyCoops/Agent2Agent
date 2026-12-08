"""Interactive browser Visual Pipeline Studio served at GET /ui on the FastAPI A2A server."""

from __future__ import annotations

VISUAL_STUDIO_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Agent2Agent (A2A) — Live Visual Pipeline Studio</title>
  <style>
    :root {
      --bg: #0b1020;
      --panel: #131a2e;
      --panel-alt: #19223c;
      --border: #273459;
      --text: #e6ecff;
      --muted: #93a3cc;
      --accent: #4f8cff;
      --accent-glow: rgba(79, 140, 255, 0.25);
      --green: #2dd4bf;
      --amber: #fbbf24;
      --red: #f87171;
      --code: #a5f3fc;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.45;
    }
    header {
      padding: 16px 24px;
      border-bottom: 1px solid var(--border);
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      background: #0e1528;
    }
    header h1 { margin: 0; font-size: 18px; font-weight: 700; letter-spacing: -0.01em; }
    header .sub { font-size: 13px; color: var(--muted); }
    .pill {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      font-size: 12px;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      padding: 4px 10px;
      border-radius: 999px;
      background: var(--panel-alt);
      border: 1px solid var(--border);
    }
    .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--green); }
    main {
      max-width: 1380px;
      margin: 0 auto;
      padding: 20px 24px;
      display: flex;
      flex-direction: column;
      gap: 18px;
    }
    /* Pipeline Stage Nodes */
    .pipeline {
      display: grid;
      grid-template-columns: repeat(5, minmax(0, 1fr));
      gap: 12px;
    }
    @media (max-width: 860px) {
      .pipeline { grid-template-columns: 1fr 1fr; }
    }
    .node {
      padding: 12px 14px;
      border-radius: 10px;
      background: var(--panel);
      border: 1px solid var(--border);
      transition: all 0.2s ease;
    }
    .node.active {
      border-color: var(--accent);
      box-shadow: 0 0 0 3px var(--accent-glow);
      background: var(--panel-alt);
    }
    .node.done {
      border-color: rgba(45, 212, 191, 0.55);
    }
    .node.wait {
      border-color: var(--amber);
      box-shadow: 0 0 0 3px rgba(251, 191, 36, 0.2);
    }
    .node-step { font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted); }
    .node-title { font-size: 14px; font-weight: 600; margin-top: 2px; }
    .node-desc { font-size: 12px; color: var(--muted); margin-top: 4px; }

    /* Workspace 2-column grid */
    .workspace {
      display: grid;
      grid-template-columns: 5fr 7fr;
      gap: 18px;
    }
    @media (max-width: 960px) {
      .workspace { grid-template-columns: 1fr; }
    }
    .card {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 12px;
      display: flex;
      flex-direction: column;
      overflow: hidden;
    }
    .card-header {
      padding: 12px 16px;
      border-bottom: 1px solid var(--border);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      background: rgba(255, 255, 255, 0.02);
      font-weight: 600;
      font-size: 14px;
    }
    .presets {
      padding: 10px 16px;
      border-bottom: 1px solid var(--border);
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }
    button {
      cursor: pointer;
      border: 1px solid var(--border);
      background: var(--panel-alt);
      color: var(--text);
      padding: 6px 12px;
      border-radius: 7px;
      font-size: 12px;
      font-weight: 500;
      transition: background 0.15s;
    }
    button:hover { background: #233055; }
    button.primary {
      background: var(--accent);
      border-color: var(--accent);
      color: #fff;
      font-weight: 600;
    }
    button.primary:hover { opacity: 0.92; }
    .chat-log {
      padding: 16px;
      height: 360px;
      overflow-y: auto;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }
    .msg {
      max-width: 88%;
      padding: 10px 13px;
      border-radius: 10px;
      font-size: 13.5px;
    }
    .msg.user {
      align-self: flex-end;
      background: var(--accent);
      color: #fff;
    }
    .msg.agent {
      align-self: flex-start;
      background: var(--panel-alt);
      border: 1px solid var(--border);
    }
    .msg.status {
      align-self: center;
      font-size: 12px;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      color: var(--muted);
      background: transparent;
      padding: 2px 8px;
    }
    .chat-input {
      padding: 12px 16px;
      border-top: 1px solid var(--border);
      display: flex;
      gap: 8px;
    }
    .chat-input input {
      flex: 1;
      background: #0c1224;
      border: 1px solid var(--border);
      color: var(--text);
      padding: 9px 12px;
      border-radius: 8px;
      font-size: 13.5px;
      outline: none;
    }
    .chat-input input:focus { border-color: var(--accent); }
    .wire-log {
      padding: 14px 16px;
      height: 455px;
      overflow-y: auto;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 12px;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }
    .packet {
      padding: 10px 12px;
      border-radius: 8px;
      background: #0b1122;
      border: 1px solid var(--border);
    }
    .packet-head {
      display: flex;
      justify-content: space-between;
      margin-bottom: 6px;
      font-weight: 600;
      color: var(--muted);
    }
    .packet pre {
      margin: 0;
      white-space: pre-wrap;
      word-break: break-word;
      color: var(--code);
    }
    .badge {
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 11px;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      border: 1px solid var(--border);
    }
    .badge.completed { color: var(--green); border-color: var(--green); }
    .badge.input-required { color: var(--amber); border-color: var(--amber); }
    .badge.working { color: var(--accent); border-color: var(--accent); }
    .badge.failed { color: var(--red); border-color: var(--red); }
  </style>
</head>
<body>
  <header>
    <div>
      <h1>Agent2Agent (A2A) — Live Visual Pipeline Studio</h1>
      <div class="sub">Watch real A2A JSON-RPC 2.0 + SSE packets flow through FastAPI, LangGraph, CLI Subscription LLM, and Live Tools</div>
    </div>
    <div style="display:flex; gap:8px; align-items:center;">
      <span id="health-pill" class="pill"><span class="dot"></span> Connecting...</span>
      <span id="task-badge" class="badge">idle</span>
    </div>
  </header>

  <main>
    <!-- Live 5-Stage Pipeline Visualizer -->
    <section class="pipeline">
      <div id="node-discover" class="node">
        <div class="node-step">Stage 1 · Discovery</div>
        <div class="node-title">Agent Card</div>
        <div class="node-desc">GET /.well-known/agent-card.json</div>
      </div>
      <div id="node-rpc" class="node">
        <div class="node-step">Stage 2 · Transport</div>
        <div class="node-title">FastAPI A2A Server</div>
        <div class="node-desc">JSON-RPC 2.0 &amp; SSE Stream</div>
      </div>
      <div id="node-llm" class="node">
        <div class="node-step">Stage 3 · CLI Sub LLM</div>
        <div class="node-title">LangGraph parse_input</div>
        <div class="node-desc">Gemini 4 / Codex CLI Extraction</div>
      </div>
      <div id="node-route" class="node">
        <div class="node-step">Stage 4 · State Machine</div>
        <div class="node-title">Lifecycle Router</div>
        <div class="node-desc">input-required vs execute_task</div>
      </div>
      <div id="node-tools" class="node">
        <div class="node-step">Stage 5 · Execution</div>
        <div class="node-title">Live Tools &amp; Artifact</div>
        <div class="node-desc">ECB Frankfurter &amp; Open-Meteo</div>
      </div>
    </section>

    <section class="workspace">
      <!-- Left: User / Client Agent Interaction -->
      <div class="card">
        <div class="card-header">
          <span>User / Peer Client Agent</span>
          <button onclick="resetSession()">New Session</button>
        </div>
        <div class="presets">
          <button onclick="sendPreset('Convert 250 USD to EUR')">⚡ Single-Turn: 250 USD → EUR</button>
          <button onclick="sendPreset('Convert 150 GBP')">💬 Multi-Turn: Convert 150 GBP</button>
          <button onclick="sendPreset('What is the weather in Tokyo?')">🌤️ SSE Stream: Tokyo Weather</button>
        </div>
        <div id="chat-log" class="chat-log"></div>
        <form class="chat-input" onsubmit="handleSubmit(event)">
          <input id="prompt-input" type="text" placeholder="Ask a currency or weather question (or answer a follow-up)..." autocomplete="off" />
          <button type="submit" class="primary" id="send-btn">Stream via A2A</button>
        </form>
      </div>

      <!-- Right: Live A2A Wire Protocol Inspector -->
      <div class="card">
        <div class="card-header">
          <span>Live A2A Wire Inspector (JSON-RPC 2.0 &amp; SSE Frames)</span>
          <button onclick="document.getElementById('wire-log').innerHTML=''">Clear Log</button>
        </div>
        <div id="wire-log" class="wire-log"></div>
      </div>
    </section>
  </main>

  <script>
    let sessionId = crypto.randomUUID();
    let activeTaskId = null; // Preserved across input-required multi-turn follow-ups!

    function setNodes(activeIds = [], doneIds = [], waitIds = []) {
      ["discover", "rpc", "llm", "route", "tools"].forEach((id) => {
        const el = document.getElementById("node-" + id);
        el.className = "node";
        if (activeIds.includes(id)) el.classList.add("active");
        if (doneIds.includes(id)) el.classList.add("done");
        if (waitIds.includes(id)) el.classList.add("wait");
      });
    }

    function setBadge(state) {
      const b = document.getElementById("task-badge");
      b.textContent = state;
      b.className = "badge " + state;
    }

    function addChat(role, text) {
      const log = document.getElementById("chat-log");
      const div = document.createElement("div");
      div.className = "msg " + role;
      div.textContent = text;
      log.appendChild(div);
      log.scrollTop = log.scrollHeight;
    }

    function addWire(direction, label, payload) {
      const log = document.getElementById("wire-log");
      const div = document.createElement("div");
      div.className = "packet";
      const time = new Date().toLocaleTimeString();
      div.innerHTML = `<div class="packet-head"><span>${direction} ${label}</span><span>${time}</span></div><pre></pre>`;
      div.querySelector("pre").textContent = typeof payload === "string" ? payload : JSON.stringify(payload, null, 2);
      log.appendChild(div);
      log.scrollTop = log.scrollHeight;
    }

    function resetSession() {
      sessionId = crypto.randomUUID();
      activeTaskId = null;
      setBadge("idle");
      setNodes([], ["discover"]);
      addChat("status", "Started new session " + sessionId.slice(0, 8) + "...");
    }

    async function initStudio() {
      setNodes(["discover"]);
      try {
        const [healthResp, cardResp] = await Promise.all([
          fetch("/health"),
          fetch("/.well-known/agent-card.json")
        ]);
        const health = await healthResp.json();
        const card = await cardResp.json();
        document.getElementById("health-pill").innerHTML =
          `<span class="dot"></span> ${health.auth_mode} · ${health.gemini_model}`;
        addWire("← GET", "/.well-known/agent-card.json", card);
        addChat("status", `Discovered "${card.name}" — skills: ${card.skills.map(s => s.name).join(", ")}`);
        setNodes([], ["discover"]);
      } catch (err) {
        document.getElementById("health-pill").textContent = "Server unreachable";
      }
    }

    function sendPreset(text) {
      document.getElementById("prompt-input").value = text;
      sendPrompt(text);
    }

    function handleSubmit(e) {
      e.preventDefault();
      const input = document.getElementById("prompt-input");
      const text = input.value.trim();
      if (!text) return;
      sendPrompt(text);
    }

    async function sendPrompt(text) {
      const input = document.getElementById("prompt-input");
      const btn = document.getElementById("send-btn");
      input.value = "";
      btn.disabled = true;

      const taskId = activeTaskId || crypto.randomUUID();
      const isFollowUp = Boolean(activeTaskId);
      addChat("user", text);

      const rpcRequest = {
        jsonrpc: "2.0",
        id: crypto.randomUUID().slice(0, 8),
        method: "tasks/sendSubscribe",
        params: {
          id: taskId,
          sessionId: sessionId,
          acceptedOutputModes: ["text", "text/plain"],
          message: {
            role: "user",
            parts: [{ type: "text", text: text }]
          }
        }
      };

      setNodes(["rpc"], ["discover"]);
      setBadge("working");
      addWire("→ POST", `/ (tasks/sendSubscribe${isFollowUp ? " · follow-up on " + taskId.slice(0, 8) : ""})`, rpcRequest);

      try {
        const resp = await fetch("/", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(rpcRequest)
        });

        const reader = resp.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";

        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const lines = buffer.split(/\\r?\\n/);
          buffer = lines.pop() || "";

          for (const line of lines) {
            if (!line.startsWith("data:")) continue;
            const rawJson = line.slice(5).trim();
            if (!rawJson) continue;
            const envelope = JSON.parse(rawJson);
            const result = envelope.result || {};
            addWire("← SSE", "event", envelope);

            if (result.status) {
              const st = result.status.state;
              setBadge(st);
              const msgText = result.status.message?.parts?.[0]?.text || "";

              if (st === "working") {
                if (msgText.toLowerCase().includes("analyzing")) {
                  setNodes(["llm"], ["discover", "rpc"]);
                } else if (msgText.toLowerCase().includes("fetching")) {
                  setNodes(["tools"], ["discover", "rpc", "llm", "route"]);
                }
                if (msgText) addChat("status", "⚙ " + msgText);
              } else if (st === "input-required") {
                activeTaskId = taskId;
                setNodes([], ["discover", "rpc", "llm"], ["route"]);
                if (msgText) addChat("agent", msgText);
                addChat("status", `⏸ Task ${taskId.slice(0, 8)} paused in input-required — reply below to continue same task`);
              } else if (st === "completed") {
                activeTaskId = null;
                setNodes([], ["discover", "rpc", "llm", "route", "tools"]);
              } else if (st === "failed") {
                activeTaskId = null;
                if (msgText) addChat("agent", "Error: " + msgText);
              }
            }

            if (result.artifact) {
              const outText = result.artifact.parts?.[0]?.text || "";
              setNodes(["tools"], ["discover", "rpc", "llm", "route"]);
              if (outText) addChat("agent", outText);
            }
          }
        }
      } catch (err) {
        setBadge("failed");
        addChat("agent", "Connection error: " + err.message);
      } finally {
        btn.disabled = false;
        input.focus();
      }
    }

    initStudio();
  </script>
</body>
</html>
"""
