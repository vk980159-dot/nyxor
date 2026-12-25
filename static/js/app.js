/* NEXUS AI dashboard · NYXOR front-end */
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  const CFG = {
    defaultName: "Vivek", // change this to your name
    statsEveryMs: 2000,
    weatherEveryMs: 10 * 60 * 1000,
    maxRecordMs: 8000,
    ringLength: 2 * Math.PI * 34,
  };

  const IS_MOBILE = /Android|iPhone|iPad|iPod|Mobi/i.test(navigator.userAgent);
  const TIMEZONE = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  const SpeechRecognitionImpl = window.SpeechRecognition || window.webkitSpeechRecognition || null;

  const el = {
    greeting: $("#greeting"),
    mic: $("#micBtn"),
    micLabel: $("#micLabel"),
    liveYou: $("#liveYou"),
    liveReply: $("#liveReply"),
    liveLink: $("#liveLink"),
    textForm: $("#textForm"),
    textInput: $("#textInput"),
    clockTime: $("#clockTime"),
    clockAmpm: $("#clockAmpm"),
    clockDate: $("#clockDate"),
    wxIcon: $("#wxIcon"),
    wxTemp: $("#wxTemp"),
    wxText: $("#wxText"),
    online: $("#onlineState"),
    sysDetails: $("#sysDetails"),
    shutdownBtn: $("#shutdownBtn"),
    cancelShutdownBtn: $("#cancelShutdownBtn"),
    sysNote: $("#sysNote"),
    searchForm: $("#searchForm"),
    searchInput: $("#searchInput"),
    nameInput: $("#nameInput"),
    voiceSetting: $("#voiceSetting"),
    saveSettings: $("#saveSettings"),
    settingsNote: $("#settingsNote"),
    helpModal: $("#helpModal"),
    helpClose: $("#helpClose"),
    helpList: $("#helpList"),
    canvas: $("#visualizer"),
  };
  const ctx2d = el.canvas.getContext("2d");

  const state = {
    busy: false,
    listening: false,
    recognition: null,
    recorder: null,
    chunks: [],
    stream: null,
    audioCtx: null,
    analyser: null,
    stopTimer: null,
    level: 0,
    phase: 0,
    voiceOn: localStorage.getItem("nyxor.voice") !== "off",
    shutdownEnabled: false,
    helpLoaded: false,
  };

  let canvasW = 0;
  let canvasH = 0;

  // ---------- Helpers ----------

  function getName() {
    return localStorage.getItem("nyxor.name") || CFG.defaultName;
  }

  function renderGreeting() {
    el.greeting.textContent = `Hello, ${getName()}!`;
  }

  function hostOf(url) {
    try {
      return new URL(url).hostname.replace(/^www\./, "");
    } catch {
      return "link";
    }
  }

  function showExchange(you, reply, ok = true) {
    el.liveYou.textContent = you;
    el.liveReply.textContent = reply;
    el.liveReply.classList.toggle("is-error", !ok);
    el.liveLink.hidden = true;
  }

  function notify(text, ok = false) {
    showExchange(el.liveYou.textContent, text, ok);
    speak(text);
  }

  function speak(text) {
    if (!state.voiceOn || !text || !("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "en-US";
    window.speechSynthesis.speak(utterance);
  }

  function stopSpeaking() {
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
  }

  function setBusy(on) {
    el.mic.disabled = on;
    el.textInput.disabled = on;
    $$("[data-cmd], [data-query], .action, #searchForm button, #textForm button").forEach((node) => {
      node.disabled = on;
    });
  }

  function setListening(on) {
    state.listening = on;
    el.mic.classList.toggle("listening", on);
    el.mic.setAttribute("aria-pressed", String(on));
    el.mic.setAttribute("aria-label", on ? "Stop listening" : "Start listening");
    el.micLabel.textContent = on ? "Listening… tap again to stop" : "Tap to talk";
  }

  // ---------- Navigation ----------

  function showPage(name) {
    $$(".page").forEach((page) => {
      page.hidden = page.dataset.page !== name;
    });
    $$(".nav-btn").forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.page === name);
    });
    if (name === "system") refreshStats();
    if (name === "search") el.searchInput.focus();
  }

  function runAction(name) {
    if (name === "search") return showPage("search");
    if (name === "apps") return showPage("apps");
    if (name === "music") return window.open("https://open.spotify.com", "_blank", "noopener");
    if (name === "shutdown") return requestShutdown();
    return undefined;
  }

  function searchFor(query) {
    const q = query.trim();
    if (!q) return;
    submit(`Search ${q} on Google`, false);
  }

  // ---------- Clock & greeting ----------

  function tickClock() {
    const now = new Date();
    const parts = now
      .toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", hour12: true })
      .split(/\s+/);
    el.clockTime.textContent = parts[0];
    el.clockAmpm.textContent = parts[1] || "";
    el.clockDate.textContent = now.toLocaleDateString("en-US", {
      weekday: "short",
      month: "short",
      day: "numeric",
      year: "numeric",
    });
  }

  // ---------- Weather ----------

  async function refreshWeather() {
    try {
      const res = await fetch("/api/weather", { cache: "no-store" });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Weather unavailable");
      el.wxTemp.textContent = `${data.temp_c}°C`;
      el.wxText.textContent = data.condition;
      el.wxIcon.textContent = data.is_day ? "☀" : "☾";
    } catch (err) {
      el.wxText.textContent = "Weather unavailable";
    }
  }

  // ---------- System stats ----------

  function setRing(key, value) {
    const card = $(`[data-stat="${key}"]`);
    if (!card) return;
    const pct = value == null ? null : Math.max(0, Math.min(100, value));
    card.querySelector(".fill").style.strokeDashoffset =
      pct == null ? CFG.ringLength : CFG.ringLength * (1 - pct / 100);
    card.querySelector("b").textContent = pct == null ? "N/A" : `${Math.round(pct)}%`;
  }

  function setOnline(on) {
    el.online.textContent = on ? "Online" : "Offline";
    el.online.classList.toggle("is-off", !on);
  }

  function renderDetails(s) {
    const rows = [
      ["Operating system", s.os],
      ["Computer", s.host],
      ["Memory", `${s.ram_used_gb} GB of ${s.ram_total_gb} GB used`],
      ["Disk free", `${s.disk_free_gb} GB`],
      ["GPU load", s.gpu == null ? "Not detected (needs NVIDIA drivers)" : `${Math.round(s.gpu)}%`],
    ];
    el.sysDetails.replaceChildren(
      ...rows.flatMap(([label, value]) => {
        const dt = document.createElement("dt");
        dt.textContent = label;
        const dd = document.createElement("dd");
        dd.textContent = value;
        return [dt, dd];
      })
    );
  }

  async function refreshStats() {
    try {
      const res = await fetch("/api/system/stats", { cache: "no-store" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const s = await res.json();
      setOnline(true);
      setRing("cpu", s.cpu);
      setRing("ram", s.ram);
      setRing("gpu", s.gpu);
      setRing("disk", s.disk);
      renderDetails(s);
    } catch (err) {
      setOnline(false);
    }
  }

  async function loadSystemInfo() {
    try {
      const res = await fetch("/api/system/info", { cache: "no-store" });
      const data = await res.json();
      state.shutdownEnabled = Boolean(data.shutdown_enabled);
      el.sysNote.textContent = state.shutdownEnabled
        ? "Shutdown is enabled. It starts after a short delay, and you can cancel it."
        : "Shutdown is disabled on this server. Set NYXOR_ALLOW_SHUTDOWN=1 to enable it.";
    } catch (err) {
      el.sysNote.textContent = "Couldn't read system settings from the server.";
    }
  }

  async function postSystem(path, body = {}) {
    try {
      const res = await fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await res.json().catch(() => ({}));
      return { ok: res.ok && data.ok !== false, message: data.response || "Request failed." };
    } catch (err) {
      return { ok: false, message: "I can't reach the NYXOR server." };
    }
  }

  async function requestShutdown() {
    if (!state.shutdownEnabled) {
      const msg = "Shutdown is disabled on this server. Set NYXOR_ALLOW_SHUTDOWN=1 to enable it.";
      el.sysNote.textContent = msg;
      notify(msg, false);
      return;
    }
    if (!window.confirm("Shut down this PC? A shutdown will be scheduled and you can cancel it.")) return;
    const res = await postSystem("/api/system/shutdown", { confirm: "SHUTDOWN" });
    el.sysNote.textContent = res.message;
    notify(res.message, res.ok);
  }

  async function cancelShutdown() {
    const res = await postSystem("/api/system/cancel-shutdown");
    el.sysNote.textContent = res.message;
    notify(res.message, res.ok);
  }

  // ---------- Settings ----------

  function saveSettings() {
    const name = el.nameInput.value.trim().slice(0, 30) || CFG.defaultName;
    localStorage.setItem("nyxor.name", name);
    state.voiceOn = el.voiceSetting.checked;
    localStorage.setItem("nyxor.voice", state.voiceOn ? "on" : "off");
    if (!state.voiceOn) stopSpeaking();
    renderGreeting();
    el.settingsNote.textContent = "Saved.";
  }

  function loadSettings() {
    el.nameInput.value = getName();
    el.voiceSetting.checked = state.voiceOn;
  }

  // ---------- Help modal ----------

  async function openHelp() {
    el.helpModal.hidden = false;
    el.helpClose.focus();
    if (state.helpLoaded) return;
    try {
      const res = await fetch("/api/commands");
      const { commands } = await res.json();
      el.helpList.replaceChildren(
        ...commands.map((c) => {
          const li = document.createElement("li");
          const strong = document.createElement("strong");
          strong.textContent = c.example;
          const span = document.createElement("span");
          span.textContent = c.description;
          li.append(strong, span);
          return li;
        })
      );
      state.helpLoaded = true;
    } catch (err) {
      el.helpList.textContent = "Couldn't load the command list.";
    }
  }

  function closeHelp() {
    el.helpModal.hidden = true;
  }

  // ---------- Microphone ----------

  async function acquireMic() {
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error("Microphone access isn't supported in this browser.");
    }
    state.stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true },
    });

    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    try {
      state.audioCtx = new AudioCtx();
      await state.audioCtx.resume();
      const source = state.audioCtx.createMediaStreamSource(state.stream);
      state.analyser = state.audioCtx.createAnalyser();
      state.analyser.fftSize = 512;
      source.connect(state.analyser);
    } catch (err) {
      console.warn("Visualizer unavailable:", err);
      state.analyser = null;
    }
  }

  function releaseMic() {
    clearTimeout(state.stopTimer);
    state.stopTimer = null;
    state.stream?.getTracks().forEach((track) => track.stop());
    state.stream = null;
    state.analyser = null;
    if (state.audioCtx) {
      state.audioCtx.close().catch(() => {});
      state.audioCtx = null;
    }
    state.level = 0;
  }

  async function startListening() {
    if (state.listening || state.busy) return;
    stopSpeaking();

    try {
      await acquireMic();
    } catch (err) {
      console.error(err);
      releaseMic();
      const denied = err.name === "NotAllowedError";
      notify(
        denied
          ? "Microphone permission was denied. Allow it in your browser settings."
          : err.message || "I couldn't access the microphone.",
        false
      );
      return;
    }

    showExchange("", "I'm listening…");
    if (SpeechRecognitionImpl) startSpeechMode();
    else startRecordMode();
  }

  function stopListening() {
    clearTimeout(state.stopTimer);
    state.stopTimer = null;

    if (state.recognition) {
      try {
        state.recognition.stop();
      } catch (_) {
        /* already stopped */
      }
      return;
    }
    if (state.recorder && state.recorder.state !== "inactive") {
      state.recorder.stop();
      return;
    }
    releaseMic();
    setListening(false);
  }

  function toggleListening() {
    if (state.busy) return;
    if (state.listening) stopListening();
    else startListening();
  }

  // Mode A: browser Web Speech API (instant transcript)
  function startSpeechMode() {
    const recognition = new SpeechRecognitionImpl();
    let finalText = "";
    let interimText = "";
    let lastError = null;
    let fallback = false;

    recognition.lang = "en-US";
    recognition.continuous = false;
    recognition.interimResults = true;
    recognition.maxAlternatives = 1;

    recognition.onresult = (event) => {
      finalText = "";
      interimText = "";
      for (let i = 0; i < event.results.length; i++) {
        const result = event.results[i];
        if (result.isFinal) finalText += result[0].transcript;
        else interimText += result[0].transcript;
      }
      el.liveYou.textContent = (finalText + interimText).trim();
    };

    recognition.onerror = (event) => {
      lastError = event.error;
      if (event.error === "network") fallback = true;
    };

    recognition.onend = () => {
      state.recognition = null;

      if (fallback && state.stream) {
        showExchange("", "Speech service unavailable. Recording audio instead…");
        startRecordMode();
        return;
      }

      const transcript = (finalText || interimText).trim();
      releaseMic();
      setListening(false);

      if (transcript) {
        submit(transcript, false);
        return;
      }

      const messages = {
        "no-speech": "I didn't hear anything. Tap the mic and try again.",
        "not-allowed": "Microphone access is blocked. Allow it in your browser settings.",
        "service-not-allowed": "Speech recognition is blocked by your browser settings.",
      };
      notify(messages[lastError] || "I didn't catch that. Please try again.", false);
    };

    state.recognition = recognition;
    try {
      recognition.start();
      setListening(true);
    } catch (err) {
      console.error(err);
      state.recognition = null;
      releaseMic();
      notify("Speech recognition couldn't start. Please try again.", false);
    }
  }

  function pickRecorderMime() {
    if (!window.MediaRecorder?.isTypeSupported) return "";
    const candidates = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
    return candidates.find((mime) => MediaRecorder.isTypeSupported(mime)) || "";
  }

  function extensionFor(mime) {
    if (mime.includes("mp4")) return "m4a";
    if (mime.includes("ogg")) return "ogg";
    return "webm";
  }

  // Mode B: record audio and send it to the server for transcription
  function startRecordMode() {
    if (!window.MediaRecorder || !state.stream) {
      releaseMic();
      setListening(false);
      notify("This browser can't record audio here. Please type your command instead.", false);
      return;
    }

    const mimeType = pickRecorderMime();
    const recorder = new MediaRecorder(state.stream, mimeType ? { mimeType } : undefined);
    state.chunks = [];
    state.recorder = recorder;

    recorder.ondataavailable = (event) => {
      if (event.data && event.data.size) state.chunks.push(event.data);
    };

    recorder.onstop = () => {
      const type = recorder.mimeType || mimeType || "audio/webm";
      const blob = new Blob(state.chunks, { type });
      state.recorder = null;
      state.chunks = [];
      releaseMic();
      setListening(false);

      if (blob.size < 1024) {
        notify("I didn't hear anything. Tap the mic and try again.", false);
        return;
      }

      const form = new FormData();
      form.append("audio", blob, `recording.${extensionFor(type)}`);
      submit(form, true);
    };

    recorder.start(250);
    setListening(true);
    showExchange("", "Recording…");
    state.stopTimer = setTimeout(stopListening, CFG.maxRecordMs);
  }

  // ---------- Command submission ----------

  async function submit(payload, isAudio) {
    if (state.busy) return;
    state.busy = true;
    setBusy(true);

    let body;
    let headers;
    if (isAudio) {
      payload.append("timezone", TIMEZONE);
      payload.append("prefer_client_browser", String(IS_MOBILE));
      payload.append("tts", "browser");
      body = payload;
      showExchange("", "Transcribing…");
    } else {
      showExchange(payload, "Thinking…");
      headers = { "Content-Type": "application/json" };
      body = JSON.stringify({
        text: payload,
        timezone: TIMEZONE,
        prefer_client_browser: IS_MOBILE,
        tts: "browser",
      });
    }

    try {
      const res = await fetch("/api/command", { method: "POST", headers, body });
      const data = await res.json().catch(() => ({}));
      if (isAudio) el.liveYou.textContent = data.transcript || "";
      renderResponse(data, res.ok);
    } catch (err) {
      console.error(err);
      notify("I can't reach the NYXOR server. Make sure it's running.", false);
    } finally {
      state.busy = false;
      setBusy(false);
    }
  }

  function renderResponse(data, httpOk) {
    const text = data.response || "Something went wrong. Please try again.";
    const info = data.data || {};
    const ok = httpOk && data.ok !== false;

    showExchange(el.liveYou.textContent, text, ok);
    speak(text);

    if (info.url) {
      el.liveLink.href = info.url;
      el.liveLink.textContent = `Open ${hostOf(info.url)}`;
      el.liveLink.hidden = false;
      if (!info.browser_opened) window.open(info.url, "_blank", "noopener");
    }

    if (data.intent === "help") openHelp();
  }

  // ---------- Visualizer ----------

  function fitCanvas() {
    const dpr = window.devicePixelRatio || 1;
    const rect = el.canvas.getBoundingClientRect();
    canvasW = rect.width;
    canvasH = rect.height;
    el.canvas.width = Math.round(canvasW * dpr);
    el.canvas.height = Math.round(canvasH * dpr);
    ctx2d.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  const timeDomain = new Uint8Array(512);

  function readLevel() {
    if (!state.analyser) return 0;
    state.analyser.getByteTimeDomainData(timeDomain);
    let sum = 0;
    for (let i = 0; i < timeDomain.length; i++) {
      const v = (timeDomain[i] - 128) / 128;
      sum += v * v;
    }
    return Math.min(1, Math.sqrt(sum / timeDomain.length) * 4);
  }

  function drawWave(color, amplitude, frequency, speed, offset, alpha) {
    ctx2d.beginPath();
    for (let x = 0; x <= canvasW; x += 2) {
      const t = x / canvasW;
      const envelope = Math.sin(Math.PI * t);
      const y =
        canvasH / 2 +
        Math.sin(t * frequency * Math.PI * 2 + state.phase * speed + offset) *
          amplitude *
          envelope *
          (canvasH / 2);
      if (x === 0) ctx2d.moveTo(x, y);
      else ctx2d.lineTo(x, y);
    }
    ctx2d.strokeStyle = color;
    ctx2d.globalAlpha = alpha;
    ctx2d.lineWidth = 2;
    ctx2d.stroke();
    ctx2d.globalAlpha = 1;
  }

  function frame() {
    requestAnimationFrame(frame);
    if (!canvasW) return;

    ctx2d.clearRect(0, 0, canvasW, canvasH);
    state.level = state.level * 0.85 + readLevel() * 0.15;

    const active = state.listening;
    const amp = active ? 0.15 + state.level * 0.85 : 0.05 + 0.02 * Math.sin(state.phase * 0.5);
    state.phase += active ? 0.08 : 0.03;

    drawWave("#8b5cf6", amp * 0.8, 1.6, 1.0, 1.2, 0.55);
    drawWave("#2de2ff", amp, 2.2, 1.4, 0, 0.9);
    drawWave("#ffffff", amp * 0.5, 2.8, -1.1, 0.6, 0.25);
  }

  // ---------- Events ----------

  function bindEvents() {
    $$(".nav-btn").forEach((btn) => btn.addEventListener("click", () => showPage(btn.dataset.page)));
    $$(".action").forEach((btn) => btn.addEventListener("click", () => runAction(btn.dataset.action)));
    $$("[data-cmd]").forEach((btn) =>
      btn.addEventListener("click", () => {
        if (!state.busy && !state.listening) submit(btn.dataset.cmd, false);
      })
    );
    $$("[data-url]").forEach((btn) =>
      btn.addEventListener("click", () => window.open(btn.dataset.url, "_blank", "noopener"))
    );
    $$("[data-query]").forEach((btn) => btn.addEventListener("click", () => searchFor(btn.dataset.query)));

    el.searchForm.addEventListener("submit", (event) => {
      event.preventDefault();
      searchFor(el.searchInput.value);
      el.searchInput.value = "";
    });

    el.textForm.addEventListener("submit", (event) => {
      event.preventDefault();
      const text = el.textInput.value.trim();
      if (!text) return;
      el.textInput.value = "";
      submit(text, false);
    });

    el.mic.addEventListener("click", toggleListening);
    el.shutdownBtn.addEventListener("click", requestShutdown);
    el.cancelShutdownBtn.addEventListener("click", cancelShutdown);
    el.saveSettings.addEventListener("click", saveSettings);
    $("#openHelp").addEventListener("click", openHelp);
    el.helpClose.addEventListener("click", closeHelp);
    el.helpModal.addEventListener("click", (event) => {
      if (event.target === el.helpModal) closeHelp();
    });

    document.addEventListener("keydown", (event) => {
      if (event.ctrlKey && event.code === "Space" && !event.repeat) {
        event.preventDefault();
        toggleListening();
      }
      if (event.key === "Escape" && !el.helpModal.hidden) closeHelp();
    });

    window.addEventListener("resize", fitCanvas);
  }

  // ---------- PWA ----------

  function registerServiceWorker() {
    if (!("serviceWorker" in navigator)) return;
    window.addEventListener("load", () => {
      navigator.serviceWorker
        .register("/service-worker.js")
        .catch((err) => console.warn("Service worker registration failed:", err));
    });
  }

  // ---------- Init ----------

  function init() {
    renderGreeting();
    loadSettings();
    bindEvents();
    showPage("home");

    fitCanvas();
    frame();

    tickClock();
    setInterval(tickClock, 1000);

    refreshStats();
    setInterval(refreshStats, CFG.statsEveryMs);

    refreshWeather();
    setInterval(refreshWeather, CFG.weatherEveryMs);

    loadSystemInfo();
    registerServiceWorker();

    if (!window.isSecureContext) {
      showExchange("", "Microphone needs HTTPS or localhost. Typing still works.", false);
    }
  }

  init();
})();