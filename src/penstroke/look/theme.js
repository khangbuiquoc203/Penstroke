"use strict";

// Runs in the head, before the styles, so that a dark page never flashes white.
(() => {
  const device = matchMedia("(prefers-color-scheme: dark)");
  let chosen = null; // "light", "dark", or anything else for: same as the device

  // A browser can refuse storage. Then the choice lasts for this page only.
  try { chosen = localStorage.getItem("theme"); } catch { /* nothing was kept */ }

  function apply() {
    const dark = chosen === "dark" || (chosen !== "light" && device.matches);
    document.documentElement.classList.toggle("dark", dark);
  }

  apply();
  device.addEventListener("change", apply);
  document.addEventListener("DOMContentLoaded", () => {
    const choice = document.getElementById("theme");
    if (!choice) return;
    choice.value = chosen === "light" || chosen === "dark" ? chosen : "";
    choice.addEventListener("change", () => {
      chosen = choice.value;
      apply();
      try {
        if (chosen) localStorage.setItem("theme", chosen);
        else localStorage.removeItem("theme");
      } catch { /* see above */ }
    });
  });
})();
