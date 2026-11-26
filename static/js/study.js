// Study screens: keyboard controls, furigana toggle, drill countdown. Everything also works without JS.
(function () {
  "use strict";

  function typing(e) {
    var tag = (e.target.tagName || "").toLowerCase();
    return tag === "input" && e.target.type !== "radio" || tag === "textarea" || tag === "select" ||
      e.ctrlKey || e.metaKey || e.altKey;
  }

  // Recall cards: Space reveals; 1–4 rate once revealed.
  var card = document.getElementById("flashcard");
  var details = card ? card.querySelector("details") : null;

  // Questions: 1–4 pick a choice; Enter submits the answer form.
  var answerForm = document.getElementById("answer-form");

  document.addEventListener("keydown", function (e) {
    if (typing(e)) return;
    if (details && !details.open && (e.key === " " || e.key === "Enter")) {
      e.preventDefault();
      details.open = true;
      var good = card.querySelector(".rate-good");
      if (good) good.focus();
      return;
    }
    if (["1", "2", "3", "4"].indexOf(e.key) !== -1) {
      var scope = (details && details.open) ? card : document;
      var target = scope.querySelector("[data-key='" + e.key + "']");
      if (target) {
        e.preventDefault();
        if (target.type === "radio") { target.checked = true; target.focus(); } else { target.click(); }
      }
      return;
    }
    if (e.key === "Enter" && answerForm && answerForm.querySelector("input[name='choice']:checked")) {
      e.preventDefault();
      var btn = answerForm.querySelector("button[value='answer']");
      if (btn) btn.click();
    }
  });

  // Prevent double submission of rating / answer forms.
  document.querySelectorAll("form").forEach(function (f) {
    f.addEventListener("submit", function (e) {
      if (f.dataset.sent) { e.preventDefault(); return; }
      f.dataset.sent = "1";
    });
  });

  // Confirm buttons.
  document.querySelectorAll("[data-confirm]").forEach(function (b) {
    b.addEventListener("click", function (e) { if (!window.confirm(b.getAttribute("data-confirm"))) e.preventDefault(); });
  });

  // Furigana toggle (reading passages). Off by default so you read as in the exam.
  var toggle = document.getElementById("furigana-toggle");
  if (toggle) {
    try { toggle.checked = localStorage.getItem("jsh-furigana-reading") === "on"; } catch (err) {}
    var apply = function () {
      document.body.classList.toggle("hide-furigana", !toggle.checked);
      try { localStorage.setItem("jsh-furigana-reading", toggle.checked ? "on" : "off"); } catch (err) {}
    };
    toggle.addEventListener("change", apply);
    apply();
  }

  // Drill countdown: counts down from the server-computed remaining time; the server enforces the deadline.
  var timer = document.getElementById("timer");
  if (timer) {
    var endAt = Date.now() + (parseInt(timer.getAttribute("data-remaining"), 10) || 0) * 1000;
    var text = document.getElementById("timer-text");
    var form = document.getElementById(timer.getAttribute("data-finish-form"));
    var fired = false;
    var tick = function () {
      var ms = endAt - Date.now();
      var left = Math.max(0, Math.ceil(ms / 1000));
      text.textContent = Math.floor(left / 60) + ":" + String(left % 60).padStart(2, "0");
      timer.classList.toggle("is-critical", left <= 60);
      if (ms <= -500 && !fired) {
        fired = true;
        if (form) { form.dataset.sent = ""; form.querySelector("button").removeAttribute("data-confirm"); form.submit(); }
      }
    };
    tick();
    setInterval(tick, 1000);
  }
})();
