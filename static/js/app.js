// Small progressive enhancements. Every feature also works without JavaScript.
(function () {
  "use strict";

  // Theme toggle (stored locally in the browser).
  var toggle = document.getElementById("theme-toggle");
  function syncToggle() {
    if (toggle) toggle.setAttribute("aria-pressed", document.documentElement.getAttribute("data-bs-theme") === "dark");
  }
  syncToggle();
  if (toggle) {
    toggle.addEventListener("click", function () {
      var next = document.documentElement.getAttribute("data-bs-theme") === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-bs-theme", next);
      try { localStorage.setItem("jsh-theme", next); } catch (e) {}
      syncToggle();
    });
  }

  // Auto-submit small forms (level selector) on change.
  document.querySelectorAll("form[data-autosubmit] select").forEach(function (el) {
    el.addEventListener("change", function () { el.form.submit(); });
  });

  // "Select all" checkbox for export selection.
  var selectAll = document.getElementById("select-all");
  if (selectAll) {
    selectAll.addEventListener("change", function () {
      document.querySelectorAll("input[name='ids']").forEach(function (box) { box.checked = selectAll.checked; });
    });
  }

  // Flashcards: Space/Enter reveals, 1–4 rates once the answer is visible.
  var card = document.getElementById("flashcard");
  if (card) {
    var details = card.querySelector("details");
    var reveal = function () {
      if (!details.open) {
        details.open = true;
        var first = card.querySelector(".rate-good");
        if (first) first.focus();
      }
    };
    var submitted = false;
    card.querySelectorAll("form.rating-form").forEach(function (f) {
      f.addEventListener("submit", function (e) {
        if (submitted) { e.preventDefault(); return; }
        submitted = true;
      });
    });
    document.addEventListener("keydown", function (e) {
      var tag = (e.target.tagName || "").toLowerCase();
      if (tag === "input" || tag === "textarea" || tag === "select" || e.ctrlKey || e.metaKey || e.altKey) return;
      if ((e.key === " " || e.key === "Enter") && !details.open) {
        e.preventDefault();
        reveal();
      } else if (details.open && ["1", "2", "3", "4"].indexOf(e.key) !== -1) {
        var btn = card.querySelector("[data-key='" + e.key + "']");
        if (btn) { e.preventDefault(); btn.click(); }
      }
    });
  }
})();
