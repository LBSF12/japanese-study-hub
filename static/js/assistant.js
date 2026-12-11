/* Floating "Ask AI" chat on every page. History lives in sessionStorage (this tab only). */
(function () {
  "use strict";
  const dock = document.getElementById("ai-dock");
  if (!dock) return;
  const $ = (id) => document.getElementById(id);
  const panel = $("ai-dock-panel"), btn = $("ai-dock-btn"), logEl = $("ai-dock-log"), form = $("ai-dock-form"), text = $("ai-dock-text");
  const csrf = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || "";
  const KEY = "jsh.assistant";
  let msgs = [];
  try { msgs = JSON.parse(sessionStorage.getItem(KEY) || "[]"); } catch (e) { msgs = []; }

  function esc(s) { const d = document.createElement("div"); d.textContent = s; return d.innerHTML; }
  function md(s) {
    const lines = esc(s).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").split("\n");
    let html = "", inList = false;
    for (const l of lines) {
      const m = l.match(/^\s*[-*・]\s+(.*)/);
      if (m) { if (!inList) { html += "<ul>"; inList = true; } html += "<li>" + m[1] + "</li>"; continue; }
      if (inList) { html += "</ul>"; inList = false; }
      html += l.trim() ? "<p>" + l + "</p>" : "";
    }
    return html + (inList ? "</ul>" : "");
  }
  function add(role, t) {
    const d = document.createElement("div");
    d.className = "ai-dock-msg " + (role === "user" ? "me" : role === "error" ? "err" : "bot");
    d.innerHTML = role === "model" ? md(t) : esc(t);
    logEl.appendChild(d); logEl.scrollTop = logEl.scrollHeight;
    return d;
  }
  msgs.forEach((m) => add(m.role, m.text));
  function toggle(open) {
    panel.hidden = !open; btn.setAttribute("aria-expanded", String(open));
    if (open) text.focus();
  }
  btn.addEventListener("click", () => toggle(panel.hidden));
  $("ai-dock-close").addEventListener("click", () => toggle(false));
  $("ai-dock-clear").addEventListener("click", () => {
    msgs = []; sessionStorage.removeItem(KEY);
    logEl.querySelectorAll(".ai-dock-msg:not(:first-child)").forEach((n) => n.remove());
  });
  text.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const q = text.value.trim(); if (!q) return;
    text.value = ""; msgs.push({role: "user", text: q}); add("user", q);
    const wait = add("bot", "…");
    try {
      const r = await fetch(dock.dataset.url, {method: "POST", headers: {"Content-Type": "application/json", "X-CSRFToken": csrf},
        body: JSON.stringify({messages: msgs, page: document.title})});
      const out = await r.json();
      wait.remove();
      if (out.error) { add("error", out.error); msgs.pop(); return; }
      msgs.push({role: "model", text: out.text}); add("model", out.text);
      sessionStorage.setItem(KEY, JSON.stringify(msgs.slice(-20)));
    } catch (err) { wait.remove(); add("error", "Could not reach the app."); msgs.pop(); }
  });
})();
