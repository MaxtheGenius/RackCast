// Explore: the profile of one municipality, with a search over all 8,132.

import { get } from "../api.js";
import { barChart, clearCharts, fanChart, shapChart } from "../charts.js";
import { $, errorNotice, escape, viewToken } from "../dom.js";
import { number, ordinal } from "../format.js";
import { icon } from "../icons.js";
import { choropleth, municipalityNames } from "../map.js";

let root = null;
let index = [];

function normalise(text) {
  return text.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
}

/** A search box that suggests municipalities as the user types. */
export function attachSearch(container, items, onPick, placeholder = "Search 8,132 municipalities") {
  container.innerHTML = `<div class="search" role="combobox" aria-expanded="false" aria-haspopup="listbox" aria-owns="suggestions">
    ${icon("search")}
    <input class="input" type="search" placeholder="${escape(placeholder)}" aria-label="Search a municipality" aria-autocomplete="list" aria-controls="suggestions" autocomplete="off">
    <ul class="suggestions" id="suggestions" role="listbox" hidden></ul>
    <span class="visually-hidden search-status" role="status" aria-live="polite"></span>
  </div>`;
  const box = $(".search", container);
  const input = $("input", container);
  const list = $("ul", container);
  const keyed = items.map((item) => ({ ...item, key: normalise(`${item.name} ${item.province}`) }));
  let matches = [];
  let active = -1;

  const close = () => {
    list.hidden = true;
    box.setAttribute("aria-expanded", "false");
    active = -1;
  };
  const show = () => {
    list.innerHTML = matches
      .map((item, i) => `<li role="option" id="option-${item.code}" data-code="${item.code}" aria-selected="${i === active}">
        <strong>${escape(item.name)}</strong><span>${escape(item.province)} &middot; #${item.rank}</span></li>`)
      .join("");
    if (!matches.length) list.innerHTML = '<li class="suggestions-empty" role="option" aria-disabled="true">No municipality matches this search</li>';
    list.hidden = false;
    box.setAttribute("aria-expanded", "true");
    input.setAttribute("aria-activedescendant", active >= 0 ? `option-${matches[active].code}` : "");
  };
  const pick = (code) => {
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
    const score = (item) => {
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
    const option = event.target.closest("li[data-code]");
    if (option) pick(option.dataset.code);
  });
  input.addEventListener("blur", () => setTimeout(close, 120));
}

function formatIndicator(value) {
  if (value === null || value === undefined) return "–";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (Number.isInteger(value)) return number(value);
  return number(value, Math.abs(value) >= 100 ? 0 : Math.abs(value) >= 10 ? 1 : 2);
}

function profileCard(domain) {
  return `<article class="card reveal">
    <div class="card-head" style="align-items:center"><div class="row"><span class="domain-icon">${icon(domain.key)}</span><h3 class="card-title">${escape(domain.label)}</h3></div></div>
    <dl class="definition-list">${domain.items.map((item) => `<div><dt>${escape(item.label)}</dt><dd>${formatIndicator(item.value)}</dd></div>`).join("")}</dl>
  </article>`;
}

function stat(label, value, note = "") {
  return `<div class="card stat kpi"><span class="stat-label">${label}</span><span class="stat-value">${value}</span>${note ? `<span class="stat-note">${note}</span>` : ""}</div>`;
}

async function show(code) {
  const detail = await get(`/api/municipalities/${code}`);
  clearCharts();
  document.title = "RackCast";
  $("#muni-head", root).innerHTML = `
    <p class="eyebrow">Municipality profile</p>
    <div class="page-head-row">
      <div class="stack" style="gap:0.75rem">
        <h1 class="h1">${escape(detail.name)}</h1>
        <div class="row"><span class="pill">${ordinal(detail.rank)} of ${number(detail.total)}</span>
          <span class="muted">${escape(detail.province)} &middot; ${escape(detail.region)} &middot; INE ${escape(detail.code)}</span></div>
      </div>
      <div class="row">
        <a class="btn btn-primary" href="#/simulator?municipality=${detail.code}">Simulate here ${icon("arrow")}</a>
      </div>
    </div>`;

  const demand = detail.demand;
  const history = { x: demand.history.x.map((year) => `${year}-01-01`), y: demand.history.y.map((v) => v / 1e3) };
  const forecast = demand.forecast.year
    ? {
        x: demand.forecast.year.map((year) => `${year}-01-01`),
        ...Object.fromEntries(["value", "lower_80", "upper_80", "lower_95", "upper_95"].map((key) => [key, demand.forecast[key].map((v) => v / 1e3)])),
      }
    : null;

  $("#muni-body", root).innerHTML = `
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
        <div class="legend"><span class="legend-swatch"><i style="background:var(--chart-series-1)"></i>Raises it</span><span class="legend-swatch"><i style="background:var(--chart-series-2)"></i>Lowers it</span></div>
        <div class="chart chart--drivers" id="shap-chart"></div>
      </div>
    </div>
    <div class="split">
      <div class="card">
        <div class="card-head"><div><h2 class="card-title">Estimated electricity consumption</h2><p class="caption">REE does not publish municipal consumption: the region's demand shared by population, forecast to ${forecast ? forecast.x[forecast.x.length - 1].slice(0, 4) : "–"}</p></div></div>
        <div class="legend"><span class="legend-swatch legend-swatch--line"><i style="border-color:var(--ink)"></i>Observed</span><span class="legend-swatch legend-swatch--line"><i style="border-top:2px dashed var(--chart-primary)"></i>Forecast</span><span class="legend-swatch"><i style="background:var(--chart-primary);opacity:.35"></i>80 % and 95 % intervals</span></div>
        <div class="chart" id="demand-chart"></div>
      </div>
      <div class="card">
        <div class="card-head"><div><h2 class="card-title">Location</h2><p class="caption">Click another municipality to open its profile</p></div></div>
        <div class="map map--short" id="locator-map" role="img" aria-label="Location of ${escape(detail.name)}"></div>
      </div>
    </div>
    <div class="section-head" style="margin:1.5rem 0 0">
      <p class="eyebrow">Indicators</p>
      <h2 class="h2">The territory, <em>domain by domain</em></h2>
    </div>
    <div class="grid grid-4">${detail.profile.map(profileCard).join("")}</div>`;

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

export async function render(container, params) {
  const current = viewToken(container);
  const list = await get("/api/municipalities");
  await municipalityNames();
  // Fetch the profile before drawing the page, so it appears whole (no layout jump).
  await get(`/api/municipalities/${params[0] || list[0].code}`).catch(() => {});
  if (!current()) return;
  root = container;
  index = list;
  root.innerHTML = `
    <section class="page-head">
      <div class="container">
        <div id="muni-head"></div>
        <div id="muni-search"></div>
      </div>
    </section>
    <section class="page-body">
      <div class="container stack" id="muni-body" style="gap:1.5rem"></div>
    </section>`;
  attachSearch($("#muni-search", root), index, (code) => {
    location.hash = `#/explore/${code}`;
  });
  try {
    await show(params[0] || index[0].code);
  } catch (error) {
    // Keep the page and its search, so another municipality can be picked.
    $("#muni-head", root).innerHTML = '<p class="eyebrow">Municipality profile</p><h1 class="h1">Municipality not found</h1>';
    $("#muni-body", root).innerHTML = errorNotice(error);
  }
}

export async function update(params) {
  const body = $("#muni-body", root);
  body.classList.add("is-updating");
  body.setAttribute("aria-busy", "true");
  try {
    await show(params[0] || index[0].code);
  } catch (error) {
    body.innerHTML = errorNotice(error);
  } finally {
    body.classList.remove("is-updating");
    body.removeAttribute("aria-busy");
  }
  window.scrollTo({ top: 0, behavior: "smooth" });
}
