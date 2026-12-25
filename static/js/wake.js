/* NYXOR voice wake: double clap or "Hello NYXOR", plus access-token support for remote use. */
(() => {
  "use strict";

  const CFG = {
    claps: 2,
    clapWindowMs: 700,
    clapRefractoryMs: 150,
    clapMinPeak: 0.28,
    clapNoiseMultiplier: 4,
    pollMs: 1200,
    wakeWord: /\b(hel+o+w?|hey|hi|hallo)\s+nyxor\b/i,
  };

  const $ = (sel) => document.querySelector(sel);
  const mic = $("#micBtn");
  const textInput = $("#textInput");
  const textForm = $("#textForm");
  const toggle = $("#wakeToggle");
  const statusEl = $("#wakeStatus");

  const freshClap = () => ({ stream: null, ctx: null, raf: 0, wasAbove: false, lastAt: 0, times: [], floor: 0.01 });

  const state = {
    enabled: localStorage.getItem("nyxor.wake") === "on",
    clap: freshClap(),
    recog: null,
  };

  function say(text) {
    if (statusEl) statusEl.textContent = text;
  }

  function micBusy() {
    return (
      mic.disabled ||
      mic.classList.contains("listening") ||
      ("speechSynthesis" in window && window.speechSynthesis.speaking)
    );
  }

  // ---------- Wake action ----------

  function wake(source, command = "") {
    if (micBusy()) return;
    stopWordListener();

    if (command) {
      say(`Heard: ${command}`);
      textInput.value = command;
      textForm.requestSubmit();
      return;
    }

    say(source === "clap" ? "Clap detected. Listening…" : "Hello NYXOR. Listening…");
    mic.click(); // reuses the normal listening flow in app.js
  }

  // ---------- Double clap detection ----------

  async function startClap() {
    const c = state.clap;
    if (c.ctx) return;

    try {
      c.stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
      });
    } catch (err) {
      say("Allow microphone access to use clap wake.");
      return;
    }

    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    c.ctx = new AudioCtx();
    await c.ctx.resume();

    const analyser = c.ctx.createAnalyser();
    analyser.fftSize = 1024;
    c.ctx.createMediaStreamSource(c.stream).connect(analyser);
    const buf = new Float32Array(analyser.fftSize);

    const loop = () => {
      c.raf = requestAnimationFrame(loop);
      analyser.getFloatTimeDomainData(buf);

      let peak = 0;
      let sum = 0;
      for (let i = 0; i < buf.length; i++) {
        const v = buf[i];
        const a = v < 0 ? -v : v;
        if (a > peak) peak = a;
        sum += v * v;
      }
      const rms = Math.sqrt(sum / buf.length);

      const above = peak > CFG.clapMinPeak && peak > c.floor * CFG.clapNoiseMultiplier;
      if (!above) c.floor = c.floor * 0.98 + rms * 0.02; // adapt to room noise slowly

      const now = performance.now();
      if (above && !c.wasAbove && now - c.lastAt > CFG.clapRefractoryMs) {
        c.lastAt = now;
        c.times = c.times.filter((t) => now - t <= CFG.clapWindowMs);
        c.times.push(now);
        if (c.times.length >= CFG.claps) {
          c.times = [];
          wake("clap");
        }
      }
      c.wasAbove = above;
    };
    loop();
  }

  function stopClap() {
    const c = state.clap;
    cancelAnimationFrame(c.raf);
    c.stream?.getTracks().forEach((t) => t.stop());
    if (c.ctx) c.ctx.close().catch(() => {});
    state.clap = freshClap();
  }

  // ---------- "Hello NYXOR" wake word ----------

  function startWordListener() {
    const Impl = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Impl || state.recog || micBusy()) return;

    const r = new Impl();
    r.lang = "en-US";
    r.continuous = true;
    r.interimResults = true;

    r.onresult = (event) => {
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const result = event.results[i];
        if (!result.isFinal) continue;

        const text = result[0].transcript.trim();
        const match = text.match(CFG.wakeWord);
        if (!match) continue;

        const command = text.slice(match.index + match[0].length).replace(/^[,.\s]+/, "").trim();
        wake("word", command);
        return;
      }
    };

    r.onerror = (event) => {
      if (event.error === "not-allowed" || event.error === "service-not-allowed") {
        state.enabled = false;
        localStorage.setItem("nyxor.wake", "off");
        setToggleUI();
        say("Speech recognition is blocked by the browser.");
      }
    };

    r.onend = () => {
      if (state.recog === r) state.recog = null;
    };

    try {
      r.start();
      state.recog = r;
    } catch (_) {
      state.recog = null;
    }
  }

  function stopWordListener() {
    if (!state.recog) return;
    const r = state.recog;
    state.recog = null;
    try {
      r.abort();
    } catch (_) {
      /* already stopped */
    }
  }

  // ---------- Coordinator ----------

  function tick() {
    if (!state.enabled) return;
    if (micBusy()) stopWordListener();
    else startWordListener();
  }

  function setToggleUI() {
    toggle.setAttribute("aria-pressed", String(state.enabled));
    toggle.textContent = state.enabled ? "Voice wake: On" : "Voice wake: Off";
  }

  function setEnabled(on) {
    state.enabled = on;
    localStorage.setItem("nyxor.wake", on ? "on" : "off");
    setToggleUI();

    if (on) {
      say('Say "Hello NYXOR" or clap twice.');
      startClap();
      tick();
    } else {
      stopClap();
      stopWordListener();
      say("");
    }
  }

  // ---------- Access token for remote use ----------

  const nativeFetch = window.fetch.bind(window);
  let askedForToken = false;

  window.fetch = async (input, init = {}) => {
    const url = typeof input === "string" ? input : input.url;
    const token = localStorage.getItem("nyxor.token");

    if (token && url.startsWith("/api/")) {
      const headers = new Headers(init.headers || {});
      headers.set("X-NYXOR-Token", token);
      init = { ...init, headers };
    }

    const res = await nativeFetch(input, init);

    if (res.status === 401 && url.startsWith("/api/") && !askedForToken) {
      askedForToken = true;
      const entered = window.prompt("NYXOR access token daalo:");
      if (entered) localStorage.setItem("nyxor.token", entered.trim());
      setTimeout(() => (askedForToken = false), 60000);
    }
    return res;
  };

  // ---------- Init ----------

  function init() {
    if (!toggle || !mic) return;
    toggle.addEventListener("click", () => setEnabled(!state.enabled));
    setToggleUI();

    if (state.enabled) {
      say('Say "Hello NYXOR" or clap twice.');
      startClap();
    }
    setInterval(tick, CFG.pollMs);
  }

  init();
})();