// Explore: the profile of one municipality, with a search over all 8,132.

import { get } from "../api.js";
import { barChart, clearCharts, fanChart, shapChart } from "../charts.js";
import { $, errorNotice, escape, setHTML, viewToken } from "../dom.js";
import { number, ordinal } from "../format.js";
import { icon } from "../icons.js";
import { choropleth, municipalityNames } from "../map.js";

/** The page element. @type {HTMLElement} */
let root;
/** Every municipality, most viable first. @type {Municipality[]} */
let index = [];

/**
 * Lower case without accents, so that "cadiz" finds Cádiz.
 * @param {string} text
 */
function normalise(text) {
  return text.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
}

/**
 * A search box that suggests municipalities as the user types (the ARIA 1.2
 * combobox pattern: arrow keys move through the list, Enter opens, Escape closes).
 * @param {HTMLElement} container
 * @param {Municipality[]} items
 * @param {(code: string) => void} onPick called with the code of the chosen municipality
 * @param {string} [placeholder]
 */
export function attachSearch(container, items, onPick, placeholder = "Search 8,132 municipalities") {
  setHTML(container, `<div class="search">
    ${icon("search")}
    <input class="input" type="search" role="combobox" aria-expanded="false" aria-controls="suggestions" aria-autocomplete="list" aria-label="Search a municipality" placeholder="${escape(placeholder)}" autocomplete="off">
    <ul class="suggestions" id="suggestions" role="listbox" aria-label="Municipalities" hidden></ul>
    <span class="visually-hidden search-status" role="status" aria-live="polite"></span>
  </div>`);
  const input = /** @type {HTMLInputElement} */ ($("input", container));
  const list = $("ul", container);
  const keyed = items.map((item) => ({ ...item, key: normalise(`${item.name} ${item.province}`) }));
  /** @type {typeof keyed} */
  let matches = [];
  let active = -1;

  const close = () => {
    list.hidden = true;
    input.setAttribute("aria-expanded", "false");
    active = -1;
  };
  const show = () => {
    setHTML(list, matches
      .map((item, i) => `<li role="option" id="option-${item.code}" data-code="${item.code}" aria-selected="${i === active}">
        <strong>${escape(item.name)}</strong><span>${escape(item.province)} &middot; #${item.rank}</span></li>`)
      .join(""));
    if (!matches.length) setHTML(list, '<li class="suggestions-empty" role="option" aria-disabled="true">No municipality matches this search</li>');
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
    input.setAttribute("aria-activedescendant", active >= 0 ? `option-${matches[active].code}` : "");
  };
  const pick = (/** @type {string} */ code) => {
    input.value = "";
    close();
    onPick(code);
  };

  input.addEventListener("input", () => {
    const query = normalise(input.value.trim());
    if (!query) {
      matches = [];
      close();
      return;
    }
    // Exact names first, then names that start with the query (shorter first),
    // then names with a word that starts with it, then any other match.
    const score = (/** @type {typeof keyed[number]} */ item) => {
      const name = normalise(item.name);
      if (name === query) return 0;
      if (name.startsWith(query)) return 1;
      if (name.split(/[\s/-]+/).some((word) => word.startsWith(query))) return 2;
      return item.key.includes(query) ? 3 : 9;
    };
    matches = keyed
      .map((item) => ({ item, rank: score(item) }))
      .filter((entry) => entry.rank < 9)
      .sort((a, b) => a.rank - b.rank || (a.rank === 1 ? a.item.name.length - b.item.name.length : 0) || a.item.rank - b.item.rank)
      .slice(0, 8)
      .map((entry) => entry.item);
    active = matches.length ? 0 : -1;
    show();
    const status = $(".search-status", container);
    if (status) status.textContent = matches.length ? `${matches.length} suggestions` : "No municipality matches this search";
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" && matches.length) {
      active = (active + 1) % matches.length;
      show();
      event.preventDefault();
    } else if (event.key === "ArrowUp" && matches.length) {
      active = (active - 1 + matches.length) % matches.length;
      show();
      event.preventDefault();
    } else if (event.key === "Enter" && active >= 0 && matches.length) {
      pick(matches[active].code);
      event.preventDefault();
    } else if (event.key === "Escape") {
      close();
    }
  });
  list.addEventListener("mousedown", (event) => {
    const option = event.target instanceof Element ? event.target.closest("li[data-code]") : null;
    if (option instanceof HTMLElement && option.dataset.code) pick(option.dataset.code);
  });
  input.addEventListener("blur", () => setTimeout(close, 120));
}

/**
 * An indicator value: Yes/No, an integer, or a number with sensible decimals.
 * @param {number | boolean | null | undefined} value
 */
function formatIndicator(value) {
  if (value === null || value === undefined) return "–";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (Number.isInteger(value)) return number(value);
  return number(value, Math.abs(value) >= 100 ? 0 : Math.abs(value) >= 10 ? 1 : 2);
}

/**
 * The indicators of one domain.
 * @param {MunicipalityDetail["profile"][number]} domain
 */
function profileCard(domain) {
  return `<article class="card reveal">
    <div class="card-head card-head--center"><div class="row"><span class="domain-icon">${icon(domain.key)}</span><h3 class="card-title">${escape(domain.label)}</h3></div></div>
    <dl class="definition-list">${domain.items.map((item) => `<div><dt>${escape(item.label)}</dt><dd>${formatIndicator(item.value)}</dd></div>`).join("")}</dl>
  </article>`;
}

/**
 * A key figure of the profile.
 * @param {string} label
 * @param {string} value
 * @param {string} [note]
 */
function stat(label, value, note = "") {
  return `<div class="card stat kpi"><span class="stat-label">${label}</span><span class="stat-value">${value}</span>${note ? `<span class="stat-note">${note}</span>` : ""}</div>`;
}

/**
 * Show the profile of one municipality in the page.
 * @param {string} code
 */
async function show(code) {
  /** @type {MunicipalityDetail} */
  const detail = await get(`/api/municipalities/${encodeURIComponent(code)}`);
  clearCharts();
  document.title = "RackCast";
  setHTML($("#muni-head", root), `
    <p class="eyebrow">Municipality profile</p>
    <div class="page-head-row">
      <div class="stack stack--sm">
        <h1 class="h1">${escape(detail.name)}</h1>
        <div class="row"><span class="pill">${ordinal(detail.rank)} of ${number(detail.total)}</span>
          <span class="muted">${escape(detail.province)} &middot; ${escape(detail.region)} &middot; INE ${escape(detail.code)}</span></div>
      </div>
      <div class="row">
        <a class="btn btn-primary" href="#/simulator?municipality=${detail.code}">Simulate here ${icon("arrow")}</a>
      </div>
    </div>`);

  const demand = detail.demand;
  const history = { x: demand.history.x.map((year) => `${year}-01-01`), y: demand.history.y.map((v) => v / 1e3) };
  const forecast = demand.forecast.year
    ? /** @type {Forecast} */ ({
        x: demand.forecast.year.map((year) => `${year}-01-01`),
        ...Object.fromEntries(["value", "lower_80", "upper_80", "lower_95", "upper_95"].map((key) => [key, demand.forecast[key].map((v) => v / 1e3)])),
      })
    : null;

  setHTML($("#muni-body", root), `
    <div class="grid grid-4">
      ${stat("Viability score", `${number(detail.viability, 1)}<small>/100</small>`, `${ordinal(detail.rank)} most viable in Spain`)}
      ${stat("Suitability", `${number(detail.suitability, 1)}<small>/100</small>`, "Eight weighted domains")}
      ${stat("Market fit", `${number(detail.market_fit, 1)}<small>/100</small>`, "Similarity to today's data center sites")}
      ${stat("Population", number(detail.population), detail.data_centers ? `${detail.data_centers} data center${detail.data_centers > 1 ? "s" : ""} today` : "No data center today")}
    </div>
    <div class="grid grid-2">
      <div class="card">
        <div class="card-head"><div><h2 class="card-title">Score of each domain</h2><p class="caption">0 is the worst municipality in Spain, 100 the best</p></div></div>
        <div class="chart chart--domains" id="domain-chart"></div>
      </div>
      <div class="card">
        <div class="card-head"><div><h2 class="card-title">What drives its market fit</h2><p class="caption">SHAP contributions of the market-fit model</p></div></div>
        <div class="legend"><span class="legend-swatch"><i class="swatch-series-1"></i>Raises it</span><span class="legend-swatch"><i class="swatch-series-2"></i>Lowers it</span></div>
        <div class="chart chart--drivers" id="shap-chart"></div>
      </div>
    </div>
    <div class="split">
      <div class="card">
        <div class="card-head"><div><h2 class="card-title">Estimated electricity consumption</h2><p class="caption">REE does not publish municipal consumption: the region's demand shared by population, forecast to ${forecast ? String(forecast.x[forecast.x.length - 1]).slice(0, 4) : "–"}</p></div></div>
        <div class="legend"><span class="legend-swatch legend-swatch--line"><i class="swatch-observed"></i>Observed</span><span class="legend-swatch legend-swatch--line"><i class="swatch-forecast"></i>Forecast</span><span class="legend-swatch"><i class="swatch-band"></i>80 % and 95 % intervals</span></div>
        <div class="chart" id="demand-chart"></div>
      </div>
      <div class="card">
        <div class="card-head"><div><h2 class="card-title">Location</h2><p class="caption">Click another municipality to open its profile</p></div></div>
        <div class="map map--short" id="locator-map" role="img" aria-label="Location of ${escape(detail.name)}"></div>
      </div>
    </div>
    <div class="section-head section-head--flush">
      <p class="eyebrow">Indicators</p>
      <h2 class="h2">The territory, <em>domain by domain</em></h2>
    </div>
    <div class="grid grid-4">${detail.profile.map(profileCard).join("")}</div>`);

  barChart($("#domain-chart", root), { labels: detail.domains.map((d) => d.label), values: detail.domains.map((d) => d.score) });
  shapChart($("#shap-chart", root), detail.drivers.slice(0, 8));
  if (forecast) fanChart($("#demand-chart", root), { history, forecast, unit: "GWh", digits: 1, height: 340 });
  choropleth($("#locator-map", root), {
    codes: index.map((item) => item.code),
    values: index.map((item) => item.score),
    highlight: detail.code,
    onSelect: (picked) => {
      location.hash = `#/explore/${picked}`;
    },
  });
  root.querySelectorAll(".reveal").forEach((element) => element.classList.add("is-visible"));
}

/**
 * Draw the Explore page: ``#/explore/<code>`` (the most viable municipality by default).
 * @param {HTMLElement} container
 * @param {string[]} params
 */
export async function render(container, params) {
  const current = viewToken(container);
  /** @type {Municipality[]} */
  const list = await get("/api/municipalities");
  await municipalityNames();
  // Fetch the profile before drawing the page, so it appears whole (no layout jump).
  await get(`/api/municipalities/${encodeURIComponent(params[0] || list[0].code)}`).catch(() => {});
  if (!current()) return;
  root = container;
  index = list;
  setHTML(root, `
    <section class="page-head">
      <div class="container">
        <div id="muni-head"></div>
        <div id="muni-search"></div>
      </div>
    </section>
    <section class="page-body">
      <div class="container stack stack--lg" id="muni-body"></div>
    </section>`);
  attachSearch($("#muni-search", root), index, (code) => {
    location.hash = `#/explore/${code}`;
  });
  try {
    await show(params[0] || index[0].code);
  } catch (error) {
    // Keep the page and its search, so another municipality can be picked.
    setHTML($("#muni-head", root), '<p class="eyebrow">Municipality profile</p><h1 class="h1">Municipality not found</h1>');
    setHTML($("#muni-body", root), errorNotice(error));
  }
}

/**
 * Show another municipality without drawing the page again.
 * @param {string[]} params
 */
export async function update(params) {
  const body = $("#muni-body", root);
  body.classList.add("is-updating");
  body.setAttribute("aria-busy", "true");
  try {
    await show(params[0] || index[0].code);
  } catch (error) {
    setHTML(body, errorNotice(error));
  } finally {
    body.classList.remove("is-updating");
    body.removeAttribute("aria-busy");
  }
  window.scrollTo({ top: 0, behavior: "smooth" });
}
