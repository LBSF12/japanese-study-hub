// Words & Kanji grid: details open in a panel on the same page (your place in the list is kept),
// "Know it" / "Don't know" marks, and a quiz mode that hides the answer until you ask for it.
(function () {
  "use strict";

  var grid = document.getElementById("word-grid");
  var modalEl = document.getElementById("word-modal");
  if (!grid || !modalEl || !window.bootstrap) return;

  var modal = new bootstrap.Modal(modalEl);
  var body = document.getElementById("word-body");
  var pos = document.getElementById("word-pos");
  var testSwitch = document.getElementById("test-mode");
  var revealBtn = document.getElementById("word-reveal");
  var tiles = Array.prototype.slice.call(grid.querySelectorAll(".word-tile"));
  var csrf = (document.querySelector("#reset-form [name=csrfmiddlewaretoken]") || {}).value || "";
  var peekUrl = function (id) { return modalEl.dataset.peek.replace("/0/", "/" + id + "/"); };
  var markUrl = function (id) { return modalEl.dataset.mark.replace("/0/", "/" + id + "/"); };
  var cache = {};
  var current = null;
  var filter = "todo";
  var quizOrder = null;  // shuffled tiles while a quiz is running; null = page order

  function store(key, value) { try { localStorage.setItem(key, value); } catch (e) {} }
  function load(key) { try { return localStorage.getItem(key); } catch (e) { return null; } }

  // --- Filtering by mark -------------------------------------------------------------
  function matches(tile) {
    var m = tile.dataset.mark;
    if (filter === "todo") return m !== "known";
    if (filter === "unmarked") return m === "";
    if (filter === "") return true;
    return m === filter;
  }

  function visibleTiles() { return tiles.filter(function (t) { return !t.hidden; }); }

  function refresh() {
    var counts = { known: 0, unknown: 0, unmarked: 0 };
    tiles.forEach(function (t) {
      counts[t.dataset.mark || "unmarked"] += 1;
      t.hidden = !matches(t);
    });
    counts.todo = counts.unknown + counts.unmarked;
    counts.all = tiles.length;
    document.querySelectorAll("[data-count]").forEach(function (el) {
      if (el.id !== "reset-form") el.textContent = counts[el.dataset.count];
    });
    document.querySelectorAll(".mark-filter .chip").forEach(function (c) {
      c.setAttribute("aria-pressed", c.dataset.filter === filter ? "true" : "false");
    });
    var bar = document.getElementById("known-bar");
    if (bar) bar.style.width = (tiles.length ? 100 * counts.known / tiles.length : 0) + "%";
    document.getElementById("filter-empty").classList.toggle("d-none", visibleTiles().length > 0);
    document.getElementById("quiz-start").disabled = visibleTiles().length === 0;
    var exp = document.getElementById("export-shown");
    if (exp) exp.href = exp.dataset.base + (filter ? "&mark=" + filter : "");
  }

  document.querySelectorAll(".mark-filter .chip").forEach(function (chip) {
    chip.addEventListener("click", function () {
      filter = chip.dataset.filter;
      store("jsh-words-filter", filter);
      refresh();
    });
  });
  var saved = load("jsh-words-filter");
  if (saved !== null && document.querySelector('.mark-filter [data-filter="' + saved + '"]')) filter = saved;

  // --- Detail panel ------------------------------------------------------------------
  function setTesting(on) {
    body.classList.toggle("is-testing", on);
    revealBtn.hidden = !on;
  }

  function show(tile) {
    current = tile;
    var list = quizOrder || visibleTiles();
    var i = list.indexOf(tile);
    pos.textContent = i >= 0 ? (i + 1) + " / " + list.length : "";
    modalEl.querySelectorAll(".mark-btn").forEach(function (b) {
      b.setAttribute("aria-pressed", b.dataset.state === tile.dataset.mark ? "true" : "false");
    });
    setTesting(testSwitch.checked);
    var id = tile.dataset.id;
    var render = function (html) { if (current === tile) body.innerHTML = html; };
    if (cache[id]) {
      render(cache[id]);
    } else {
      body.innerHTML = '<div class="peek"><div class="peek-word" lang="ja"></div></div>';
      body.querySelector(".peek-word").textContent = tile.textContent;
      fetch(peekUrl(id), { credentials: "same-origin" })
        .then(function (r) { if (!r.ok) throw new Error(r.status); return r.text(); })
        .then(function (html) { cache[id] = html; render(html); })
        .catch(function () { render('<p class="text-danger">Could not load this word. Is the app still running?</p>'); });
    }
    // Load the next word in the background so moving on is instant.
    var next = list[i + 1];
    if (next && !cache[next.dataset.id]) {
      fetch(peekUrl(next.dataset.id), { credentials: "same-origin" })
        .then(function (r) { return r.ok ? r.text() : null; })
        .then(function (html) { if (html) cache[next.dataset.id] = html; });
    }
  }

  function step(delta) {
    if (!current) return;
    if (quizOrder) {
      var j = quizOrder.indexOf(current) + delta;
      if (j >= 0 && j < quizOrder.length) show(quizOrder[j]);
      else if (delta > 0) finish();
      return;
    }
    // Walk in page order from the current tile, so this works even if it was just hidden.
    var i = tiles.indexOf(current) + delta;
    while (i >= 0 && i < tiles.length && tiles[i].hidden) i += delta;
    if (i >= 0 && i < tiles.length) show(tiles[i]);
    else if (delta > 0) finish();
  }

  function finish() {
    body.innerHTML = '<div class="peek peek-done"><div class="peek-word">✓</div><p>End of this list.</p>' +
      '<p class="small text-muted">' + visibleTiles().length + " word(s) still shown here.</p></div>";
    setTesting(false);
    pos.textContent = "";
  }

  function mark(state) {
    if (!current) return;
    var tile = current;
    var fd = new FormData();
    fd.append("state", state);
    fetch(markUrl(tile.dataset.id), {
      method: "POST", body: fd, credentials: "same-origin",
      headers: { "X-CSRFToken": csrf, "X-Requested-With": "fetch" }
    }).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (data) {
        tile.dataset.mark = data.state;
        delete cache[tile.dataset.id];  // the "Clear my mark" link depends on the mark
        refresh();
      })
      .catch(function () { alert("Could not save the mark. Is the app still running?"); });
    // Optimistic: move on straight away.
    tile.dataset.mark = state === "clear" ? "" : state;
    refresh();
    if (state === "clear") show(tile); else step(1);
  }

  grid.addEventListener("click", function (e) {
    var tile = e.target.closest(".word-tile");
    if (!tile || e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return;
    e.preventDefault();
    quizOrder = null;
    show(tile);
    modal.show();
  });

  document.getElementById("quiz-start").addEventListener("click", function () {
    // Quiz in random order (Fisher-Yates shuffle of the words currently shown).
    quizOrder = visibleTiles();
    for (var i = quizOrder.length - 1; i > 0; i--) {
      var r = Math.floor(Math.random() * (i + 1)), x = quizOrder[i];
      quizOrder[i] = quizOrder[r]; quizOrder[r] = x;
    }
    var first = quizOrder[0];
    if (!first) return;
    testSwitch.checked = true;
    store("jsh-words-test", "1");
    show(first);
    modal.show();
  });

  testSwitch.checked = load("jsh-words-test") === "1";
  testSwitch.addEventListener("change", function () {
    store("jsh-words-test", testSwitch.checked ? "1" : "0");
    setTesting(testSwitch.checked);
  });

  revealBtn.addEventListener("click", function () { setTesting(false); });
  document.getElementById("word-prev").addEventListener("click", function () { step(-1); });
  document.getElementById("word-next").addEventListener("click", function () { step(1); });
  modalEl.querySelectorAll(".mark-btn").forEach(function (b) {
    b.addEventListener("click", function () { mark(b.dataset.state); });
  });
  body.addEventListener("click", function (e) {
    if (e.target.closest("[data-clear-mark]")) mark("clear");
  });

  modalEl.addEventListener("keydown", function (e) {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    var tag = (e.target.tagName || "").toLowerCase();
    if (tag === "input" && e.key === " ") return;
    var testing = body.classList.contains("is-testing");
    var k = e.key.toLowerCase();
    if ((e.key === " " || e.key === "Enter") && testing) { e.preventDefault(); setTesting(false); }
    else if (e.key === "ArrowRight") { e.preventDefault(); step(1); }
    else if (e.key === "ArrowLeft") { e.preventDefault(); step(-1); }
    else if (k === "k" || e.key === "2") { e.preventDefault(); mark("known"); }
    else if (k === "j" || e.key === "1") { e.preventDefault(); mark("unknown"); }
  });

  // When the panel closes, bring the last word you looked at into view.
  modalEl.addEventListener("hidden.bs.modal", function () {
    quizOrder = null;
    if (!current || current.hidden) return;
    var r = current.getBoundingClientRect();
    if (r.top < 80 || r.bottom > window.innerHeight) current.scrollIntoView({ block: "center" });
    current.focus({ preventScroll: true });
    current.classList.add("just-seen");
    var seen = current;
    setTimeout(function () { seen.classList.remove("just-seen"); }, 1500);
  });

  var reset = document.getElementById("reset-form");
  if (reset) {
    reset.addEventListener("submit", function (e) {
      var n = reset.dataset.count;
      if (!confirm("Clear the Know it / Don't know marks on all " + n + " words in this list? " +
                   "Your spaced-review progress is not affected.")) e.preventDefault();
    });
  }

  refresh();
})();
