/* NYXOR appearance: theme, accent, background. Saved on the PC via /api/settings,
   with a localStorage copy so the page paints correctly before the server answers. */
(() => {
  "use strict";

  const KEYS = ["theme", "accent", "bg"];
  const DEFAULTS = { theme: "dark", accent: "cyan", bg: "grid" };
  const root = document.documentElement;
  const note = document.getElementById("settingsNote");
  const controls = {
    theme: document.getElementById("themeSelect"),
    accent: document.getElementById("accentSelect"),
    bg: document.getElementById("bgSelect"),
  };

  function apply(key, value) {
    root.dataset[key] = value;
    localStorage.setItem(`nyxor.${key}`, value);
    if (controls[key]) controls[key].value = value;
  }

  function setNote(text) {
    if (note) note.textContent = text;
  }

  async function loadFromServer() {
    KEYS.forEach((key) => apply(key, localStorage.getItem(`nyxor.${key}`) || DEFAULTS[key]));
    try {
      const res = await fetch("/api/settings", { cache: "no-store" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const saved = await res.json();
      KEYS.forEach((key) => {
        if (saved[key]) apply(key, saved[key]);
      });
    } catch (err) {
      setNote("Server not reachable. Showing browser copy of settings.");
    }
  }

  async function saveToServer(key, value) {
    apply(key, value);
    try {
      const res = await fetch("/api/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ [key]: value }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setNote("Saved on this PC.");
    } catch (err) {
      setNote("Couldn't save to the server. Check that NYXOR is running.");
    }
  }

  KEYS.forEach((key) => {
    const control = controls[key];
    if (control) {
      control.addEventListener("change", () => saveToServer(key, control.value));
    }
  });

  loadFromServer();
})();