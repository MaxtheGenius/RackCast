// RackCast single-page application: routing between the four pages.

import { clearCharts } from "./charts.js";
import { $, $$, errorNotice, revealOnScroll, setHTML } from "./dom.js";
import { initTheme, refreshInverted } from "./theme.js";
import * as explore from "./pages/explore.js";
import * as forecasts from "./pages/forecasts.js";
import * as overview from "./pages/overview.js";
import * as simulator from "./pages/simulator.js";

/**
 * A page of the application: ``render`` draws it into the main element,
 * ``update`` shows new parameters without a new render, ``leave`` cleans up.
 * @typedef {object} Page
 * @property {(container: HTMLElement, params: string[], query: URLSearchParams) => Promise<void>} render
 * @property {(params: string[], query: URLSearchParams) => void} [update]
 * @property {() => void} [leave]
 */

/** @type {Record<string, Page>} */
const PAGES = { overview, explore, simulator, forecasts };
const main = $("#main");
/** @type {{ name: string } | null} */
let current = null;
let renderId = 0;

/**
 * Split "#/simulator/24089?it_power_mw=50" into page, path parameters and query.
 * @param {string} [hash]
 */
export function parseHash(hash = location.hash) {
  const [path, query = ""] = hash.replace(/^#\/?/, "").split("?");
  const [page, ...rest] = path.split("/").filter(Boolean);
  return { page: PAGES[page] ? page : "overview", params: rest, query: new URLSearchParams(query) };
}

/** @param {string} page */
function setActive(page) {
  $$(".nav a").forEach((link) => {
    if (link.dataset.route === page) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
}

function closeMenu() {
  $("#nav").classList.remove("is-open");
  const toggle = $("#menu-toggle");
  toggle.setAttribute("aria-expanded", "false");
  toggle.setAttribute("aria-label", "Open the menu");
}

// Shown while a page loads its data, with the shape of the page to come.
const LOADING = `<div class="page-loading" role="status" aria-live="polite">
  <section class="page-head"><div class="container">
    <div class="skeleton skeleton--eyebrow"></div>
    <div class="skeleton skeleton--title"></div>
    <div class="skeleton skeleton--lead"></div>
  </div></section>
  <section class="page-body"><div class="container grid grid-3">
    <div class="skeleton skeleton--card"></div><div class="skeleton skeleton--card"></div><div class="skeleton skeleton--card"></div>
  </div></section>
  <span class="visually-hidden">Loading</span>
</div>`;

async function route() {
  const { page, params, query } = parseHash();
  const id = ++renderId;
  const update = current && current.name === page ? PAGES[page].update : undefined;
  if (update) {
    // Same page, new parameters (another municipality, another forecast).
    update(params, query);
    return;
  }
  if (current) PAGES[current.name].leave?.();
  clearCharts();
  closeMenu();
  setActive(page);
  current = { name: page };
  setHTML(main, LOADING);
  main.dataset.view = String(id); // read by viewToken() in the pages
  main.setAttribute("aria-busy", "true");
  window.scrollTo({ top: 0, behavior: "instant" });
  try {
    await PAGES[page].render(main, params, query);
    if (id !== renderId) return;
    refreshInverted();
    revealOnScroll(main);
  } catch (error) {
    if (id !== renderId) return;
    console.error(error);
    setHTML(main, errorNotice(error));
    current = null; // the next address renders the page afresh
  } finally {
    if (id === renderId) main.removeAttribute("aria-busy");
  }
}

// A link to the page already on screen scrolls back to its top instead of doing nothing.
document.addEventListener("click", (event) => {
  const link = event.target instanceof Element ? event.target.closest('a[href^="#/"]') : null;
  if (!link || event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey) return;
  const target = link.getAttribute("href");
  const here = location.hash || "#/";
  if (target === here || (target === "#/" && here === "#")) {
    event.preventDefault();
    closeMenu();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }
});

function initMenu() {
  const toggle = $("#menu-toggle");
  toggle.addEventListener("click", () => {
    const open = !$("#nav").classList.contains("is-open");
    $("#nav").classList.toggle("is-open", open);
    toggle.setAttribute("aria-expanded", String(open));
    toggle.setAttribute("aria-label", open ? "Close the menu" : "Open the menu");
  });
  $$(".nav a").forEach((link) => link.addEventListener("click", closeMenu));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && $("#nav").classList.contains("is-open")) {
      closeMenu();
      toggle.focus();
    }
  });
  document.addEventListener("click", (event) => {
    const inside = event.target instanceof Element && event.target.closest("#nav, #menu-toggle");
    if ($("#nav").classList.contains("is-open") && !inside) closeMenu();
  });
}

initTheme();
initMenu();
window.addEventListener("hashchange", route);
route();
