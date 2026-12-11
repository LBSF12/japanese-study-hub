/* Speaking practice.
 * Live mode: the browser streams the microphone (16 kHz PCM) to Gemini Live over a WebSocket opened with a
 * single-use token from the server, and plays the partner's voice (24 kHz PCM) as it arrives. Both directions run
 * at the same time, so the learner can interrupt. Gemini's own transcription of both sides is shown and saved.
 * Type mode: plain text turns through the server (also used when there is no microphone). */
(function () {
  "use strict";
  const data = JSON.parse(document.getElementById("talk-data").textContent);
  const $ = (id) => document.getElementById(id);
  const log = $("log"), stateEl = $("state"), statusEl = $("status"), orb = $("orb"), meter = $("meter");
  const csrf = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || document.querySelector("[name=csrfmiddlewaretoken]").value;
  const WS = "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1alpha.GenerativeService.BidiGenerateContentConstrained";

  let ws = null, micCtx = null, micStream = null, worklet = null, outCtx = null, outGain = null, analyser = null;
  let playing = new Set(), nextTime = 0, live = false, paused = false, muted = false, wantClose = false;
  let started = null, clockTimer = null, meBubble = null, aiBubble = null, meText = "", aiText = "", retries = 0;
  let showScript = localStorage.getItem("talk.script") !== "0";
  let hadTurns = data.turns.length > 0;

  // ---------- helpers ----------
  async function post(url, body, json = true) {
    const r = await fetch(url, {
      method: "POST", headers: Object.assign({"X-CSRFToken": csrf}, json ? {"Content-Type": "application/json"} : {}),
      body: json ? JSON.stringify(body || {}) : body,
    });
    const out = await r.json().catch(() => ({error: "Unexpected answer from the server."}));
    if (!r.ok && !out.error) out.error = "Request failed (" + r.status + ").";
    return out;
  }
  function setState(text, orbState) { stateEl.textContent = text; if (orbState) orb.dataset.state = orbState; }
  function error(msg) { statusEl.textContent = msg || ""; }
  function esc(s) { const d = document.createElement("div"); d.textContent = s; return d.innerHTML; }
  function scrollLog() { log.scrollTop = log.scrollHeight; }

  function bubble(role, html, turn) {
    const b = document.createElement("div");
    b.className = "talk-msg talk-" + (role === "ai" ? "ai" : "me");
    b.innerHTML = '<div class="talk-who">' + (role === "ai" ? "あおい" : "You") + '</div><div class="talk-text" lang="ja"></div>';
    b.querySelector(".talk-text").innerHTML = html;
    if (turn) attachTurn(b, turn);
    log.appendChild(b); scrollLog();
    return b;
  }
  function attachTurn(b, turn) {
    b.dataset.id = turn.id;
    if (turn.role !== "ai" || b.querySelector(".talk-tools")) { fillEnglish(b, turn); return; }
    const tools = document.createElement("div");
    tools.className = "talk-tools";
    tools.innerHTML = '<button type="button" class="btn btn-link btn-sm p-0 tr">Readings &amp; English</button>';
    tools.querySelector(".tr").addEventListener("click", async (e) => {
      e.target.disabled = true; e.target.textContent = "…";
      const out = await post(data.translateUrl.replace("/0/", "/" + b.dataset.id + "/"));
      if (out.error) { e.target.textContent = out.error; return; }
      b.querySelector(".talk-text").innerHTML = out.turn.html; fillEnglish(b, out.turn); e.target.remove();
    });
    b.appendChild(tools);
    fillEnglish(b, turn);
  }
  function fillEnglish(b, turn) {
    if (!turn.english || b.querySelector(".talk-en")) return;
    const en = document.createElement("div"); en.className = "talk-en"; en.textContent = turn.english; b.appendChild(en);
  }
  function applyScript() {
    log.classList.toggle("script-hidden", !showScript);
    $("script").textContent = showScript ? "Hide script" : "Show script";
    $("script").setAttribute("aria-pressed", String(showScript));
  }
  data.turns.forEach((t) => bubble(t.role, t.html, t));
  applyScript();
  $("script").addEventListener("click", () => { showScript = !showScript; localStorage.setItem("talk.script", showScript ? "1" : "0"); applyScript(); });
  log.addEventListener("click", (e) => { const m = e.target.closest(".talk-msg"); if (m && !showScript) m.classList.toggle("peek"); });

  // ---------- clock ----------
  function startClock() {
    if (clockTimer) return;
    started = Date.now() - (started ? 0 : 0);
    clockTimer = setInterval(() => {
      const s = Math.floor((Date.now() - started) / 1000);
      $("clock").textContent = Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
    }, 500);
  }

  // ---------- audio ----------
  const WORKLET = "class Rec extends AudioWorkletProcessor{constructor(){super();this.b=[];this.n=0}" +
    "process(i){const c=i[0]&&i[0][0];if(c){this.b.push(new Float32Array(c));this.n+=c.length;" +
    "if(this.n>=2048){const o=new Float32Array(this.n);let k=0;for(const x of this.b){o.set(x,k);k+=x.length}" +
    "this.port.postMessage(o,[o.buffer]);this.b=[];this.n=0}}return true}}registerProcessor('rec',Rec)";

  function toPcm16(f32, inRate) {
    const ratio = inRate / 16000, n = Math.floor(f32.length / ratio), out = new Int16Array(n);
    let sum = 0;
    for (let i = 0; i < n; i++) {
      const x = f32[Math.floor(i * ratio)];
      sum += x * x;
      out[i] = Math.max(-32768, Math.min(32767, x * 32767));
    }
    return {pcm: out, rms: Math.sqrt(sum / Math.max(1, n))};
  }
  function b64(buf) {
    const b = new Uint8Array(buf); let s = "";
    for (let i = 0; i < b.length; i += 0x8000) s += String.fromCharCode.apply(null, b.subarray(i, i + 0x8000));
    return btoa(s);
  }

  async function openMic() {
    micStream = await navigator.mediaDevices.getUserMedia({audio: {echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1}});
    const track = micStream.getAudioTracks()[0];
    $("device").textContent = track ? "🎙 " + track.label : "";
    micCtx = new AudioContext();
    const url = URL.createObjectURL(new Blob([WORKLET], {type: "application/javascript"}));
    await micCtx.audioWorklet.addModule(url);
    worklet = new AudioWorkletNode(micCtx, "rec");
    micCtx.createMediaStreamSource(micStream).connect(worklet);
    worklet.port.onmessage = (e) => {
      const {pcm, rms} = toPcm16(e.data, micCtx.sampleRate);
      if (!paused && !muted) meter.style.width = Math.min(100, rms * 400) + "%";
      if (!live || paused || muted || !ws || ws.readyState !== 1) return;
      ws.send(JSON.stringify({realtimeInput: {audio: {data: b64(pcm.buffer), mimeType: "audio/pcm;rate=16000"}}}));
    };
  }
  function closeMic() {
    if (micStream) micStream.getTracks().forEach((t) => t.stop());
    if (micCtx) micCtx.close().catch(() => {});
    micStream = micCtx = worklet = null; meter.style.width = "0";
  }
  function ensureOut() {
    if (outCtx) return;
    outCtx = new AudioContext({sampleRate: 24000});
    outGain = outCtx.createGain(); analyser = outCtx.createAnalyser(); analyser.fftSize = 256;
    outGain.connect(analyser); analyser.connect(outCtx.destination);
  }
  function play(b64data) {
    ensureOut();
    const bin = atob(b64data), bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    const pcm = new Int16Array(bytes.buffer, 0, bytes.length >> 1), f = new Float32Array(pcm.length);
    for (let i = 0; i < pcm.length; i++) f[i] = pcm[i] / 32768;
    const buf = outCtx.createBuffer(1, f.length, 24000); buf.copyToChannel(f, 0);
    const src = outCtx.createBufferSource(); src.buffer = buf; src.connect(outGain);
    nextTime = Math.max(nextTime, outCtx.currentTime + 0.03);
    src.start(nextTime); nextTime += buf.duration;
    playing.add(src); src.onended = () => { playing.delete(src); if (!playing.size && live && !paused) setState("Your turn: speak in Japanese", "listening"); };
    setState("あおい is speaking… (you can interrupt)", "speaking");
  }
  function stopPlayback() { playing.forEach((s) => { try { s.stop(); } catch (e) { /* already stopped */ } }); playing.clear(); nextTime = 0; }
  (function animate() {
    if (analyser && playing.size) {
      const a = new Uint8Array(analyser.frequencyBinCount); analyser.getByteFrequencyData(a);
      const v = a.reduce((x, y) => x + y, 0) / a.length / 255;
      orb.style.setProperty("--pulse", (1 + v * 0.35).toFixed(3));
    } else orb.style.setProperty("--pulse", "1");
    requestAnimationFrame(animate);
  })();

  // ---------- transcript of the live call ----------
  function addMe(t) {
    if (!t) return;
    if (aiTimer) flushAi(false);
    if (!meBubble) { meBubble = bubble("me", ""); meText = ""; }
    meText += t; meBubble.querySelector(".talk-text").textContent = meText; scrollLog();
  }
  let aiTimer = null;
  function addAi(t) {
    if (!t) return;
    if (meText.trim()) flushMe();           // the learner's line is finished once あおい answers
    if (!aiBubble) { aiBubble = bubble("ai", ""); aiText = ""; }
    aiText += t; aiBubble.querySelector(".talk-text").textContent = aiText; scrollLog();
  }
  async function flushMe() {
    const me = meText.trim(), mb = meBubble;
    meBubble = null; meText = "";
    if (!me) return;
    hadTurns = true;
    const out = await post(data.recordUrl, {role: "me", text: me, via: "voice"});
    if (out.turn && mb) mb.dataset.id = out.turn.id;
  }
  async function flushAi(interrupted) {
    clearTimeout(aiTimer); aiTimer = null;
    const ai = aiText.trim(), ab = aiBubble;
    aiBubble = null; aiText = "";
    if (!ai) return;
    hadTurns = true;
    const out = await post(data.recordUrl, {role: "ai", text: ai + (interrupted ? "…" : "")});
    if (out.turn && ab) attachTurn(ab, out.turn);
  }
  // Transcription can trail the audio slightly, so the partner's line is saved a moment after the turn ends.
  function laterAi() { clearTimeout(aiTimer); aiTimer = setTimeout(() => flushAi(false), 1200); }
  async function flush(interrupted) { await flushMe(); await flushAi(interrupted); }

  // ---------- live session ----------
  async function connect() {
    error(""); setState("Connecting…", "connecting");
    const info = await post(data.liveUrl);
    if (info.error) { setState("Could not start the voice call", "idle"); error(info.error); return false; }
    return new Promise((resolve) => {
      ws = new WebSocket(WS + "?access_token=" + encodeURIComponent(info.token));
      wantClose = false;
      ws.onopen = () => {
        ws.send(JSON.stringify({setup: {
          model: "models/" + info.model.replace(/^models\//, ""),
          generationConfig: {responseModalities: ["AUDIO"], speechConfig: {voiceConfig: {prebuiltVoiceConfig: {voiceName: info.voice}}}},
          systemInstruction: {parts: [{text: info.system}]},
          inputAudioTranscription: {}, outputAudioTranscription: {},
          realtimeInputConfig: {automaticActivityDetection: {endOfSpeechSensitivity: "END_SENSITIVITY_LOW", silenceDurationMs: 900}},
        }}));
      };
      ws.onmessage = async (ev) => {
        const msg = JSON.parse(typeof ev.data === "string" ? ev.data : await ev.data.text());
        if (msg.setupComplete) {
          live = true; retries = 0; resolve(true); startClock();
          setState("Connected", "listening");
          ws.send(JSON.stringify({clientContent: {turns: [{role: "user", parts: [{text: info.resume ? "（接続が戻りました。自然に続けてください）" : "（会話を始めてください）"}]}], turnComplete: true}}));
          return;
        }
        const sc = msg.serverContent;
        if (sc) {
          if (sc.inputTranscription) addMe(sc.inputTranscription.text);
          if (sc.modelTurn) {
            if (meText.trim()) flushMe();
            (sc.modelTurn.parts || []).forEach((p) => { if (p.inlineData && p.inlineData.data && !paused) play(p.inlineData.data); });
          }
          if (sc.outputTranscription) addAi(sc.outputTranscription.text);
          if (sc.interrupted) { stopPlayback(); setState("Listening…", "listening"); flushAi(true); }
          if (sc.turnComplete) laterAi();
        }
        if (msg.goAway) reconnect();
      };
      ws.onerror = () => { error("The voice connection failed."); };
      ws.onclose = (ev) => {
        const was = live; live = false; resolve(false);
        if (wantClose) return;
        if (was && retries < 3) { retries++; reconnect(); return; }
        setState("Disconnected", "idle");
        error(ev.reason ? "Gemini closed the call: " + ev.reason : "The voice call ended.");
        showStart(true);
      };
    });
  }
  async function reconnect() {
    if (ws) { wantClose = true; try { ws.close(); } catch (e) { /* ignore */ } }
    await flush(false);
    setState("Reconnecting…", "connecting");
    await connect();
  }
  function showStart(resume) {
    $("start").hidden = false; $("start").innerHTML = '<svg class="icon"><use href="#i-mic"/></svg> ' + (resume ? "Resume" : "Start");
    ["pause", "mute", "stop"].forEach((id) => { $(id).hidden = true; });
  }
  async function start() {
    if (!navigator.mediaDevices || !window.AudioWorkletNode || !window.WebSocket) {
      error("This browser cannot do live voice. Use Edge or Chrome, or Type instead."); return;
    }
    $("start").disabled = true;
    try { await openMic(); } catch (e) {
      $("start").disabled = false; error("Microphone not available (" + e.name + "). Allow the microphone, or use Type instead."); return;
    }
    ensureOut(); if (outCtx.state === "suspended") await outCtx.resume();
    const ok = await connect();
    $("start").disabled = false;
    if (!ok) { closeMic(); return; }
    $("start").hidden = true;
    ["pause", "mute", "stop"].forEach((id) => { $(id).hidden = false; });
  }
  async function stop() {
    wantClose = true; live = false;
    if (ws) try { ws.close(); } catch (e) { /* ignore */ }
    stopPlayback(); closeMic(); await flush(false);
    clearInterval(clockTimer); clockTimer = null;
    setState("Stopped. Resume, or End & review.", "idle"); showStart(true);
  }
  $("start").addEventListener("click", start);
  $("stop").addEventListener("click", stop);
  $("pause").addEventListener("click", async () => {
    paused = !paused;
    $("pause").textContent = paused ? "Resume" : "Pause";
    if (paused) { stopPlayback(); if (ws && ws.readyState === 1) ws.send(JSON.stringify({realtimeInput: {audioStreamEnd: true}})); setState("Paused", "idle"); }
    else setState("Your turn: speak in Japanese", "listening");
  });
  $("mute").addEventListener("click", () => {
    muted = !muted;
    $("mute").textContent = muted ? "Unmute mic" : "Mute mic";
    $("mute").setAttribute("aria-pressed", String(muted));
    meter.style.width = "0";
    if (muted && ws && ws.readyState === 1) ws.send(JSON.stringify({realtimeInput: {audioStreamEnd: true}}));
  });

  // ---------- hints ----------
  $("hint").addEventListener("click", async () => {
    const box = $("hints"); box.hidden = false; box.innerHTML = '<div class="small text-body-secondary">Thinking of something you could say…</div>';
    const out = await post(data.hintUrl);
    if (out.error) { box.innerHTML = '<div class="small text-danger">' + esc(out.error) + "</div>"; return; }
    box.innerHTML = '<div class="small fw-semibold mb-1">You could say:</div>' + out.suggestions.map((s) =>
      '<div class="live-hint"><div lang="ja">' + s.html + '</div><div class="small text-body-secondary">' + esc(s.english) + "</div></div>").join("") +
      '<button type="button" class="btn btn-link btn-sm p-0" id="hintClose">Close</button>';
    $("hintClose").addEventListener("click", () => { box.hidden = true; });
  });

  // ---------- typing ----------
  const form = $("form"), text = $("text");
  $("typeToggle").addEventListener("click", () => { form.hidden = !form.hidden; $("typeToggle").textContent = form.hidden ? "Type instead" : "Hide keyboard"; if (!form.hidden) text.focus(); });
  text.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const t = text.value.trim(); if (!t) return;
    text.value = ""; error("");
    if (live && ws && ws.readyState === 1) {
      // In a live call the typed line goes into the same call; あおい answers by voice.
      await flush(false);
      bubble("me", esc(t));
      post(data.recordUrl, {role: "me", text: t, via: "text"});
      ws.send(JSON.stringify({clientContent: {turns: [{role: "user", parts: [{text: t}]}], turnComplete: true}}));
      hadTurns = true;
      return;
    }
    const mine = bubble("me", esc(t));
    $("send").disabled = true; setState("あおい is thinking…", "connecting");
    const out = await post(data.sayUrl, {text: t, via: "text"});
    $("send").disabled = false;
    if (out.error) { error(out.error); setState("", "idle"); return; }
    if (out.me) mine.dataset.id = out.me.id;
    bubble("ai", out.ai.html, out.ai); setState("Your turn", "idle"); hadTurns = true;
  });

  // Text-only start when the conversation is empty and the learner chooses to type.
  $("typeToggle").addEventListener("click", async () => {
    if (hadTurns || live || form.hidden) return;
    setState("あおい is thinking…", "connecting");
    const out = await post(data.sayUrl, {text: ""});
    if (out.error) { error(out.error); return; }
    bubble("ai", out.ai.html, out.ai); hadTurns = true; setState("Your turn", "idle");
  });

  $("endform").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (live) await stop(); else await flush(false);
    setState("Writing your review…", "connecting");
    e.target.querySelector("button").disabled = true;
    e.target.submit();
  });
  window.addEventListener("pagehide", () => { if (live) { wantClose = true; ws.close(); } });
})();
