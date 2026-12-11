// "Ask AI why": any element .ai-explain[data-url][data-chosen] gets a button, an answer box and a follow-up field.
(function () {
  "use strict";
  var tokenEl = document.querySelector("input[name=csrfmiddlewaretoken]");
  var csrf = tokenEl ? tokenEl.value : "";

  function ask(box, followUp) {
    var out = box.querySelector(".ai-answer");
    if (!out) {
      out = document.createElement("div");
      out.className = "ai-answer";
      out.setAttribute("aria-live", "polite");
      box.appendChild(out);
    }
    var wait = document.createElement("p");
    wait.className = "small text-body-secondary mb-0";
    wait.textContent = "Thinking…";
    out.appendChild(wait);
    var body = new URLSearchParams({ chosen: box.dataset.chosen || "", follow_up: followUp || "" });
    fetch(box.dataset.url, { method: "POST", credentials: "same-origin", headers: { "X-CSRFToken": csrf }, body: body })
      .then(function (r) { return r.json(); })
      .then(function (j) {
        wait.remove();
        var p = document.createElement("div");
        p.className = j.error ? "ai-error" : "ai-text";
        if (followUp) {
          var q = document.createElement("p");
          q.className = "ai-q";
          q.textContent = "You: " + followUp;
          out.appendChild(q);
        }
        p.textContent = j.error || j.text;
        out.appendChild(p);
        if (!j.error && !box.querySelector(".ai-follow")) addFollowUp(box);
      })
      .catch(function () { wait.textContent = "Could not reach the app. Is it still running?"; });
  }

  function addFollowUp(box) {
    var f = document.createElement("form");
    f.className = "ai-follow d-flex gap-2 mt-2";
    f.innerHTML = '<input class="form-control form-control-sm" maxlength="500" placeholder="Ask a follow-up question…" aria-label="Follow-up question">' +
      '<button class="btn btn-sm btn-outline-primary" type="submit">Ask</button>';
    f.addEventListener("submit", function (e) {
      e.preventDefault();
      var input = f.querySelector("input");
      if (input.value.trim()) { ask(box, input.value.trim()); input.value = ""; }
    });
    box.appendChild(f);
  }

  document.addEventListener("click", function (e) {
    var btn = e.target.closest(".ai-explain-btn");
    if (!btn) return;
    var box = btn.closest(".ai-explain");
    btn.disabled = true;
    ask(box, "");
  });
})();
