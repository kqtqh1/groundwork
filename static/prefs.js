"use strict";
// Source for static/prefs.js. Loaded without defer in <head> so the theme applies before first paint.
// Global script: app.ts calls these functions, so names carry a gw prefix.
const GW_PREFS_KEY = "groundwork.prefs";
const GW_DEFAULTS = { theme: "system", text: "standard", motion: "system", reranker: "server", cache: "server" };
const gwDarkQuery = matchMedia("(prefers-color-scheme: dark)");
const gwMotionQuery = matchMedia("(prefers-reduced-motion: reduce)");
function gwPrefs() {
    try {
        const saved = JSON.parse(localStorage.getItem(GW_PREFS_KEY) ?? "{}");
        const pick = (key, allowed) => allowed.includes(saved[key]) ? saved[key] : GW_DEFAULTS[key];
        return {
            theme: pick("theme", ["system", "light", "dark"]),
            text: pick("text", ["standard", "large", "larger"]),
            motion: pick("motion", ["system", "reduce"]),
            reranker: pick("reranker", ["server", "fusion", "cross-encoder"]),
            cache: pick("cache", ["server", "on", "off"]),
        };
    }
    catch {
        return { ...GW_DEFAULTS };
    } // storage blocked or corrupt: fall back to system settings
}
/** True when motion should be reduced, by preference or by the operating system. */
function gwReducedMotion() {
    return document.documentElement.classList.contains("reduce-motion");
}
function gwApplyPrefs(prefs = gwPrefs()) {
    const root = document.documentElement;
    const dark = prefs.theme === "dark" || (prefs.theme === "system" && gwDarkQuery.matches);
    root.dataset.theme = dark ? "dark" : "light";
    root.dataset.text = prefs.text;
    root.classList.toggle("reduce-motion", prefs.motion === "reduce" || gwMotionQuery.matches);
    dispatchEvent(new Event("gw-prefs"));
}
function gwSavePrefs(prefs) {
    try {
        localStorage.setItem(GW_PREFS_KEY, JSON.stringify(prefs));
    }
    catch { /* applies for this page only */ }
    gwApplyPrefs(prefs);
}
gwApplyPrefs();
gwDarkQuery.addEventListener("change", () => gwApplyPrefs());
gwMotionQuery.addEventListener("change", () => gwApplyPrefs());
addEventListener("storage", (e) => { if (e.key === GW_PREFS_KEY)
    gwApplyPrefs(); });
