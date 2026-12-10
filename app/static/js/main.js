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
  main.innerHTML = "";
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
  }
}

function initMenu() {
  const toggle = $("#menu-toggle");
  toggle.addEventListener("click", () => {
    const open = !$("#nav").classList.contains("is-open");
    $("#nav").classList.toggle("is-open", open);
    toggle.setAttribute("aria-expanded", String(open));
    toggle.setAttribute("aria-label", open ? "Close the menu" : "Open the menu");
  });
  $$(".nav a").forEach((link) => link.addEventListener("click", closeMenu));
}

initTheme();
initMenu();
window.addEventListener("hashchange", route);
route();
