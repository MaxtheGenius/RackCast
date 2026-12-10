// RackCast single-page application: routing between the four pages.

import { clearCharts } from "./charts.js";
import { $, $$, errorNotice, revealOnScroll } from "./dom.js";
import { initTheme, refreshInverted } from "./theme.js";
import * as explore from "./pages/explore.js";
import * as forecasts from "./pages/forecasts.js";
import * as overview from "./pages/overview.js";
import * as simulator from "./pages/simulator.js";

const PAGES = { overview, explore, simulator, forecasts };
const main = $("#main");
let current = null;
let renderId = 0;

/** Split "#/simulator/24089?it_power_mw=50" into page, path parameters and query. */
export function parseHash(hash = location.hash) {
  const [path, query = ""] = hash.replace(/^#\/?/, "").split("?");
  const [page, ...rest] = path.split("/").filter(Boolean);
  return { page: PAGES[page] ? page : "overview", params: rest, query: new URLSearchParams(query) };
}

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
    <div class="skeleton" style="width:12rem;height:0.9rem"></div>
    <div class="skeleton" style="width:min(36rem,80%);height:3.2rem"></div>
    <div class="skeleton" style="width:min(44rem,90%);height:1.1rem"></div>
  </div></section>
  <section class="page-body"><div class="container grid grid-3">
    <div class="skeleton" style="height:9rem"></div><div class="skeleton" style="height:9rem"></div><div class="skeleton" style="height:9rem"></div>
  </div></section>
  <span class="visually-hidden">Loading</span>
</div>`;

async function route() {
  const { page, params, query } = parseHash();
  const id = ++renderId;
  const samePage = current && current.name === page;
  if (samePage && PAGES[page].update) {
    // Same page, new parameters (another municipality, another forecast).
    PAGES[page].update(params, query);
    return;
  }
  if (current && PAGES[current.name].leave) PAGES[current.name].leave();
  clearCharts();
  closeMenu();
  setActive(page);
  current = { name: page };
  main.innerHTML = LOADING;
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
    main.innerHTML = errorNotice(error);
    current = null; // the next address renders the page afresh
  } finally {
    if (id === renderId) main.removeAttribute("aria-busy");
  }
}

// A link to the page already on screen scrolls back to its top instead of doing nothing.
document.addEventListener("click", (event) => {
  const link = event.target.closest('a[href^="#/"]');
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
    if ($("#nav").classList.contains("is-open") && !event.target.closest("#nav, #menu-toggle")) closeMenu();
  });
}

initTheme();
initMenu();
window.addEventListener("hashchange", route);
route();
