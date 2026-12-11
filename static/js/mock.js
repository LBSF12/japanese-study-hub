// Mock exam runner: one question at a time, answer grid, countdown, autosave.
(function () {
  "use strict";
  var data = JSON.parse(document.getElementById("exam-data").textContent);
  var items = data.items;
  var answers = Object.assign({}, data.answers || {});
  try {
    var saved = JSON.parse(localStorage.getItem(data.storageKey) || "null");
    if (saved && saved.answers) Object.assign(answers, saved.answers);
  } catch (e) {}
  var csrf = document.querySelector("input[name=csrfmiddlewaretoken]").value;
  var idx = 0, secondsUsed = data.secondsUsed || 0, secondsLeft = data.secondsLeft, dirty = false, finished = false;
  var $ = function (id) { return document.getElementById(id); };
  var practice = data.mode === "practice";
  function esc(t) { var d = document.createElement("div"); d.textContent = t || ""; return d.innerHTML; }

  // --- Grid (grouped by 問題) ---
  var grid = $("grid"), lastMondai = null, ul = null;
  items.forEach(function (it, i) {
    if (it.mondai !== lastMondai) {
      var h = document.createElement("h2");
      h.className = "exam-grid-title";
      h.lang = "ja";
      h.textContent = "もんだい" + it.mondai;
      grid.appendChild(h);
      ul = document.createElement("div");
      ul.className = "exam-grid";
      grid.appendChild(ul);
      lastMondai = it.mondai;
    }
    var row = document.createElement("div");
    row.className = "exam-grid-row";
    row.dataset.i = i;
    var num = document.createElement("button");
    num.type = "button";
    num.className = "exam-grid-num";
    num.textContent = String(it.number).padStart(2, "0");
    num.setAttribute("aria-label", "Go to question " + it.number);
    num.addEventListener("click", function () { show(i); });
    row.appendChild(num);
    var n = Math.max(it.choices.length, 3);
    for (var c = 1; c <= n; c++) {
      (function (c) {
        var b = document.createElement("button");
        b.type = "button";
        b.className = "exam-grid-choice";
        b.textContent = c;
        b.setAttribute("aria-label", "Question " + it.number + ", answer " + c);
        b.addEventListener("click", function () { choose(i, c); show(i); });
        row.appendChild(b);
      })(c);
    }
    ul.appendChild(row);
  });

  function paintGrid() {
    grid.querySelectorAll(".exam-grid-row").forEach(function (row) {
      var i = +row.dataset.i, a = answers[items[i].key];
      row.classList.toggle("current", i === idx);
      var it = items[i];
      row.querySelectorAll(".exam-grid-choice").forEach(function (b, k) {
        b.classList.toggle("picked", a === k + 1);
        b.setAttribute("aria-pressed", a === k + 1);
        if (practice) {
          b.classList.toggle("right", !!a && it.answer === k + 1);
          b.classList.toggle("wrong", a === k + 1 && !!it.answer && it.answer !== k + 1);
        }
      });
    });
    if (practice) {
      var done = items.filter(function (it) { return answers[it.key] && it.answer; });
      var ok = done.filter(function (it) { return answers[it.key] === it.answer; }).length;
      $("tally").textContent = done.length ? ok + " / " + done.length + " right" : "";
    }
    var cur = grid.querySelector(".exam-grid-row.current");
    if (cur && cur.scrollIntoView) cur.scrollIntoView({ block: "nearest" });
  }

  // --- Question view ---
  var lastPassage = null;
  function show(i) {
    var prev = idx;
    idx = Math.max(0, Math.min(items.length - 1, i));
    var it = items[idx];
    $("instruction").innerHTML = "<strong>もんだい" + it.mondai + "</strong> " + it.instruction;
    var pass = $("passage");
    if (it.passage) {
      pass.hidden = false;
      if (lastPassage !== it.passageKey) { pass.innerHTML = it.passage; pass.scrollTop = 0; }
    } else {
      pass.hidden = true;
    }
    lastPassage = it.passageKey;
    $("qnum").textContent = String(it.number).padStart(2, "0");
    $("prompt").innerHTML = it.prompt || (document.getElementById("exam").dataset.kind === "listening"
      ? '<span class="text-body-secondary">Listen, then choose.</span>' : "");
    var box = $("choices");
    box.innerHTML = "";
    var labels = it.choices.length ? it.choices : ["", "", ""];
    labels.forEach(function (html, k) {
      var b = document.createElement("button");
      b.type = "button";
      var mine = answers[it.key];
      b.className = "exam-choice" + (mine === k + 1 ? " picked" : "") +
        (practice && mine && it.answer === k + 1 ? " right" : "") +
        (practice && mine === k + 1 && it.answer && it.answer !== k + 1 ? " wrong" : "");
      b.setAttribute("role", "radio");
      b.setAttribute("aria-checked", answers[it.key] === k + 1);
      b.innerHTML = '<span class="exam-choice-num">' + (k + 1) + '</span><span class="exam-choice-text" lang="ja">' + html + "</span>";
      b.addEventListener("click", function () { choose(idx, k + 1); show(idx); });
      box.appendChild(b);
    });
    feedback(it);
    $("pagenote").hidden = !(it.imageChoices && data.pdfUrl);
    if (!$("pdfbox").hidden) loadPage(it);
    $("prev").disabled = idx === 0;
    $("next").disabled = idx === items.length - 1;
    paintGrid();
    if (typeof onShowListening === "function") onShowListening(prev);
  }

  function loadPage(it) {
    if (!data.pdfUrl || !it.page) return;
    var url = data.pdfUrl + "#page=" + it.page + "&view=FitH";
    var f = $("pdf");
    if (f.getAttribute("src") !== url) f.setAttribute("src", url);
  }
  $("showpage").addEventListener("click", function () {
    var box = $("pdfbox");
    box.hidden = !box.hidden;
    if (!box.hidden) loadPage(items[idx]);
  });

  function feedback(it) {
    var fb = $("feedback");
    var mine = answers[it.key];
    if (!practice || !mine) { fb.hidden = true; fb.innerHTML = ""; return; }
    fb.hidden = false;
    if (!it.answer) { fb.className = "exam-feedback"; fb.innerHTML = "No answer in the key for this question."; return; }
    var ok = mine === it.answer;
    fb.className = "exam-feedback " + (ok ? "ok" : "bad");
    var html = "<strong>" + (ok ? "✓ Correct" : "✗ The answer is " + it.answer) + "</strong>";
    if (it.explanation) html += '<div class="small mt-1" lang="zh">' + esc(it.explanation) + "</div>";
    if (it.script) html += '<details class="small mt-1"><summary>Transcript</summary><div lang="ja" style="white-space:pre-wrap">' + esc(it.script) + "</div></details>";
    if (data.aiReady) html += '<div class="mt-2"><button type="button" class="btn btn-sm btn-outline-primary" id="askai">✨ Ask AI why</button><div class="ai-answer small mt-2" id="aians" hidden></div></div>';
    fb.innerHTML = html;
    var btn = $("askai");
    if (btn) btn.addEventListener("click", function () {
      btn.disabled = true; btn.textContent = "Thinking…";
      var body = new FormData(); body.append("chosen", String(mine));
      fetch(it.explainUrl, { method: "POST", headers: { "X-CSRFToken": csrf }, body: body })
        .then(function (r) { return r.json(); })
        .then(function (j) {
          var box = $("aians"); box.hidden = false;
          box.innerHTML = j.error ? '<span class="text-danger">' + esc(j.error) + "</span>" : esc(j.text).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/\n/g, "<br>");
          btn.remove();
        }).catch(function () { btn.disabled = false; btn.textContent = "Ask AI why"; });
    });
  }

  function choose(i, c) {
    var key = items[i].key;
    if (practice && answers[key]) return;  // practice: the first answer counts
    if (answers[key] === c) delete answers[key]; else answers[key] = c;
    dirty = true;
    try { localStorage.setItem(data.storageKey, JSON.stringify({ answers: answers })); } catch (e) {}
  }

  $("prev").addEventListener("click", function () { show(idx - 1); });
  $("next").addEventListener("click", function () { show(idx + 1); });
  document.addEventListener("keydown", function (e) {
    if (e.target.closest && e.target.closest("audio,input,textarea")) return;
    if (e.key === " " && audio && segmented) { e.preventDefault(); $("aplay").click(); return; }
    if (e.key === "ArrowRight") show(idx + 1);
    else if (e.key === "ArrowLeft") show(idx - 1);
    else if (/^[1-4]$/.test(e.key) && items[idx].choices.length >= +e.key) { choose(idx, +e.key); show(idx); }
  });

  // --- Saving ---
  function post(url, keepalive) {
    return fetch(url, {
      method: "POST", keepalive: !!keepalive, credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
      body: JSON.stringify({ answers: answers, secondsUsed: secondsUsed })
    });
  }
  setInterval(function () { if (dirty && !finished) { dirty = false; post(data.saveUrl).catch(function () { dirty = true; }); } }, 15000);
  window.addEventListener("pagehide", function () { if (!finished) post(data.saveUrl, true); });

  function finish(auto) {
    if (finished) return;
    var unanswered = items.filter(function (it) { return !answers[it.key]; }).length;
    if (!auto && !confirm(unanswered ? unanswered + " question(s) unanswered. Finish and see your score?" : "Finish and see your score?")) return;
    finished = true;
    post(data.submitUrl).then(function (r) { return r.json(); }).then(function (j) {
      try { localStorage.removeItem(data.storageKey); } catch (e) {}
      window.location.href = j.url;
    }).catch(function () { finished = false; alert("Could not save. Check that the app is still running and try again."); });
  }
  $("finish").addEventListener("click", function () { finish(false); });

  // --- Timer ---
  function tick() {
    if (practice) {
      var u = secondsUsed;
      $("timer").textContent = String(Math.floor(u / 3600)).padStart(2, "0") + ":" + String(Math.floor(u / 60) % 60).padStart(2, "0") + ":" + String(u % 60).padStart(2, "0");
      secondsUsed += 1; if (secondsUsed % 30 === 0) dirty = true;
      return;
    }
    var s = Math.max(0, secondsLeft);
    var t = $("timer");
    t.textContent = String(Math.floor(s / 3600)).padStart(2, "0") + ":" + String(Math.floor(s / 60) % 60).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0");
    t.classList.toggle("low", s <= 300);
    if (s <= 0) { finish(true); return; }
    secondsLeft -= 1;
    secondsUsed += 1;
    if (secondsUsed % 30 === 0) dirty = true;
  }
  tick();
  setInterval(tick, 1000);

  // --- Listening: one part of the recording per question ---
  var audio = $("audio"), segmented = !!(audio && items.some(function (it) { return it.audioStart != null; }));
  var started = false, segEnd = null, segStart = 0;
  function fmt(t) { t = Math.max(0, Math.round(t)); return Math.floor(t / 60) + ":" + String(t % 60).padStart(2, "0"); }
  function segFor(i) {
    var it = items[i];
    if (it.audioStart == null) return null;
    return { start: Math.max(0, it.audioStart - 0.4), end: it.audioEnd || it.audioStart + 60 };
  }
  function playSeg(i, from) {
    var seg = segFor(i);
    if (!seg) return;
    segStart = seg.start; segEnd = seg.end;
    audio.currentTime = from != null ? from : seg.start;
    var pr = audio.play(); if (pr && pr.catch) pr.catch(function () {});
    started = true;
  }
  function paintAudio() {
    if (!segmented) return;
    var seg = segFor(idx), len = seg ? seg.end - seg.start : 0, pos = seg ? audio.currentTime - seg.start : 0;
    $("aseek").max = String(Math.max(1, len));
    $("aseek").value = String(Math.max(0, Math.min(len, pos)));
    $("atime").textContent = fmt(pos) + " / " + fmt(len);
    $("aplay").textContent = audio.paused ? "▶" : "❚❚";
  }
  if (audio) {
    if (!segmented) {
      audio.controls = true;  // no times found: the whole recording, like the real test
      ["aplay", "aseek", "atime", "aback", "anext"].forEach(function (id) { var e = $(id); if (e) (e.closest("label") || e).hidden = true; });
    } else {
      audio.addEventListener("timeupdate", function () {
        if (segEnd != null && audio.currentTime >= segEnd) {
          audio.pause(); segEnd = null;
          if ($("anext").checked && idx < items.length - 1) { show(idx + 1); playSeg(idx); }
        }
        paintAudio();
      });
      audio.addEventListener("play", paintAudio); audio.addEventListener("pause", paintAudio);
      $("aplay").addEventListener("click", function () {
        if (!audio.paused) { audio.pause(); return; }
        var seg = segFor(idx);
        var inside = seg && audio.currentTime >= seg.start && audio.currentTime < seg.end - 0.3;
        playSeg(idx, inside ? audio.currentTime : null);
      });
      $("aseek").addEventListener("input", function () {
        var seg = segFor(idx); if (!seg) return;
        audio.currentTime = seg.start + parseFloat($("aseek").value); segEnd = seg.end; segStart = seg.start;
      });
      $("aback").addEventListener("click", function () { audio.currentTime = Math.max(segStart, audio.currentTime - 5); });
      $("aintro").addEventListener("click", function () {
        var it = items[idx]; if (it.introStart == null) return;
        segEnd = it.audioStart; audio.currentTime = it.introStart; audio.play(); started = true;
      });
    }
    $("arate").addEventListener("change", function () { audio.playbackRate = parseFloat($("arate").value); });
    var ts = $("ascript");
    if (ts) ts.addEventListener("click", function () {
      var box = $("transcript"); box.hidden = !box.hidden; ts.setAttribute("aria-expanded", String(!box.hidden));
      paintTranscript();
    });
  }
  function paintTranscript() {
    var box = $("transcript"); if (!box || box.hidden) return;
    var it = items[idx];
    box.textContent = it.script || "No transcript for this question.";
  }
  function onShowListening(prev) {
    if (!audio) return;
    paintTranscript();
    if (!segmented) return;
    var first = idx === 0 || items[idx - 1].mondai !== items[idx].mondai;
    $("aintro").hidden = !(first && items[idx].introStart != null);
    if (prev !== idx || !started) {
      if (started && !audio.paused) playSeg(idx);   // moving while playing: jump to the new question
      else { var seg = segFor(idx); if (seg) { audio.currentTime = seg.start; segEnd = seg.end; segStart = seg.start; } }
    }
    paintAudio();
  }
  show(0);
  // Start question 1 straight away; browsers may block sound until the first click, then ▶ starts it.
  if (audio && segmented) {
    var first = audio.play();
    if (first && first.then) first.then(function () { audio.pause(); playSeg(idx); }).catch(function () {
      $("aplay").classList.add("qa-pulse");
    });
  }
})();
