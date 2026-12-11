// Light and dark themes. The choice is saved; the default follows the system.

const KEY = "rackcast-theme";
/** @typedef {"light" | "dark"} Theme */

/** @type {Set<(theme: Theme) => void>} */
const listeners = new Set();

/** @returns {Theme} */
export function currentTheme() {
  return document.documentElement.dataset.theme === "light" ? "light" : "dark";
}

/** @param {Theme} theme */
function applyInverted(theme) {
  // Bands that invert the page theme for rhythm (a lime band on petrol, a petrol band on lime).
  /** @type {NodeListOf<HTMLElement>} */ (document.querySelectorAll("[data-theme-invert]")).forEach((element) => {
    element.dataset.theme = theme === "light" ? "dark" : "light";
  });
}

/** @param {Theme} theme */
export function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  try {
    localStorage.setItem(KEY, theme);
  } catch {
    // Private browsing: the choice lasts for the session only.
  }
  const meta = /** @type {HTMLMetaElement | null} */ (document.querySelector('meta[name="theme-color"]'));
  if (meta) meta.content = theme === "light" ? "#C8F135" : "#0B3C49";
  const toggle = document.getElementById("theme-toggle");
  if (toggle) toggle.setAttribute("aria-label", theme === "light" ? "Switch to dark theme" : "Switch to light theme");
  applyInverted(theme);
  listeners.forEach((listener) => listener(theme));
}

/**
 * Call ``listener(theme)`` whenever the theme changes.
 * @param {(theme: Theme) => void} listener
 */
export function onThemeChange(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function initTheme() {
  setTheme(currentTheme());
  document.getElementById("theme-toggle")?.addEventListener("click", () => {
    setTheme(currentTheme() === "light" ? "dark" : "light");
  });
  const media = window.matchMedia?.("(prefers-color-scheme: light)");
  media?.addEventListener?.("change", (event) => {
    let saved = null;
    try {
      saved = localStorage.getItem(KEY);
    } catch {
      // Private browsing: no choice was saved, so the system decides.
    }
    if (!saved) setTheme(event.matches ? "light" : "dark");
  });
}

/** Mark inverted bands inside a freshly rendered page. */
export function refreshInverted() {
  applyInverted(currentTheme());
}

/**
 * The design tokens of the active theme, read from the CSS.
 * @param {Element} [element]
 */
export function tokens(element = document.documentElement) {
  const style = getComputedStyle(element);
  const read = (/** @type {string} */ name) => style.getPropertyValue(name).trim();
  return {
    // Charts scale with the root font size, like the rest of the interface.
    scale: parseFloat(getComputedStyle(document.documentElement).fontSize) / 16 || 1,
    font: read("--font"),
    bg: read("--bg"),
    surface: read("--surface"),
    ink: read("--ink"),
    ink2: read("--ink-2"),
    ink3: read("--ink-3"),
    line: read("--line"),
    lineStrong: read("--line-strong"),
    accentInk: read("--accent-ink"),
    primary: read("--chart-primary"),
    series1: read("--chart-series-1"),
    series2: read("--chart-series-2"),
    grid: read("--chart-grid"),
    axis: read("--chart-axis"),
    muted: read("--chart-muted"),
    mapLow: read("--map-low"),
    mapMid: read("--map-mid"),
    mapHigh: read("--map-high"),
    mapOff: read("--map-off"),
    mapLine: read("--map-line"),
  };
}
