// Simulator: describe a data center and see where it fits, what it takes
// from the territory and what it costs over its whole life.
//
// The form is generated from /api/simulator/schema, so limits and defaults
// live in one place (app/services.py). Every change re-runs the simulation
// after a short pause.

import { ApiError, get, post } from "../api.js";
import { costChart, emissionsChart } from "../charts.js";
import { $, $$, debounce, escape, setHTML, viewToken } from "../dom.js";
import { capitalise, energy, money, number, withUnit } from "../format.js";
import { icon } from "../icons.js";
import { choropleth } from "../map.js";

/** The page element. @type {HTMLElement} */
let root;
/** @type {SimulatorSchema} */
let schema;
/** @type {SimulatorState} */
let state;
/** The simulation in flight, aborted when another starts. @type {AbortController | null} */
let controller = null;

/** @type {Record<string, Status>} */
const STATUS = { enough: "good", low: "good", limited: "warning", medium: "warning", insufficient: "critical", high: "critical" };

/**
 * A status chip (its color comes with an icon and a label, never color alone).
 * @param {string} level a status (good, warning...) or a level (enough, low, high...)
 * @param {string} [label]
 */
function chip(level, label = capitalise(level)) {
  return `<span class="chip chip--${STATUS[level] || level || "warning"}">${escape(label)}</span>`;
}

/**
 * ``count`` and ``word``, in the plural unless the count is one.
 * @param {number} count
 * @param {string} word
 */
function plural(count, word) {
  return `${number(count)} ${word}${count === 1 ? "" : "s"}`;
}

/**
 * The inputs the simulator starts from.
 * @param {SimulatorSchema} source
 * @returns {SimulatorState}
 */
function defaultsFrom(source) {
  const d = source.defaults;
  return {
    center: { ...d.center },
    assumptions: Object.fromEntries(source.assumptions.map((field) => [field.name, d.assumptions[field.name]])),
    weights: { ...d.weights },
    suitability_weight: d.suitability_weight,
    start_year: d.start_year,
    exclude_high_regulatory_risk: d.exclude_high_regulatory_risk,
    municipality: null,
  };
}

// How far each slider's track is filled, kept as CSS rules (#id { --fill: 40% })
// in one stylesheet of the page rather than in style attributes.
/** @type {Map<string, number>} */
const fills = new Map();

/**
 * Color the track of a slider up to its value.
 * @param {HTMLInputElement} range
 */
function setFill(range) {
  const min = Number(range.min);
  const max = Number(range.max);
  fills.set(range.id, ((Number(range.value) - min) / (max - min)) * 100);
  let sheet = document.getElementById("range-fills");
  if (!sheet) {
    sheet = document.createElement("style");
    sheet.id = "range-fills";
    document.head.append(sheet);
  }
  sheet.textContent = [...fills].map(([id, share]) => `#${CSS.escape(id)}{--fill:${share.toFixed(2)}%}`).join("\n");
}

/**
 * The value of an input as shown beside it, with its unit.
 * @param {SchemaField} field
 * @param {FieldValue} value
 */
function display(field, value) {
  if (value === null || value === undefined) return "Auto";
  const step = field.step ?? 1;
  const digits = step < 0.1 ? 2 : step < 1 ? 1 : 0;
  return withUnit(field.percent ? Number(value) * 100 : Number(value), field.percent ? 0 : digits, field.unit);
}

// -- Form ------------------------------------------------------------------

/**
 * The markup of one input: slider, number, choice or switch.
 * @param {SchemaField} field
 * @param {FieldValue} value
 * @param {string} scope center, assumptions, weights or root
 */
function fieldMarkup(field, value, scope) {
  const id = `${scope}-${field.name}`;
  const data = `data-scope="${scope}" data-name="${field.name}"`;
  if (field.control === "segmented") {
    return `<div class="field"><span class="field-label" id="${id}-label">${escape(field.label)}</span>
      <div class="segmented" role="group" aria-labelledby="${id}-label">${(field.options || [])
        .map((option) => `<button type="button" ${data} data-value="${option}" aria-pressed="${option === value}">${escape(option)}</button>`)
        .join("")}</div></div>`;
  }
  if (field.control === "switch") {
    return `<label class="switch"><span>${escape(field.label)}</span><input type="checkbox" role="switch" ${data} ${value ? "checked" : ""}></label>`;
  }
  if (field.control === "range") {
    const shown = field.percent ? Math.round(Number(value) * 100) : Number(value);
    const max = Number(field.range_max || field.max);
    const number = field.range_max
      ? `<span class="input-unit"><input class="input" type="number" id="${id}-number" ${data} data-kind="number" min="${field.min}" max="${field.max}" step="${field.step}" value="${shown}" aria-label="${escape(field.label)} (${escape(field.unit)})"><span>${escape(field.unit)}</span></span>`
      : "";
    return `<div class="field">
      <div class="field-label"><label for="${id}">${escape(field.label)}</label>${field.range_max ? "" : `<output id="${id}-out" for="${id}">${display(field, value)}</output>`}</div>
      ${number}
      <input class="range" type="range" id="${id}" ${data} data-kind="range" min="${field.min}" max="${max}" step="${field.step}" value="${Math.min(shown, max)}">
    </div>`;
  }
  const optional = field.optional;
  return `<div class="field">
    <label class="field-label" for="${id}">${escape(field.label)}</label>
    <span class="input-unit"><input class="input" type="number" id="${id}" ${data} data-kind="number" min="${field.min}" max="${field.max}" step="${field.step}"
      value="${value ?? ""}" ${optional ? 'placeholder="Auto"' : "required"}><span>${escape(field.unit || "")}</span></span>
    ${optional ? `<span class="field-hint">${escape(field.hint || "Leave empty to derive it")}</span>` : ""}
  </div>`;
}

/**
 * A collapsible group of inputs.
 * @param {string} key
 * @param {string} label
 * @param {string} body
 * @param {boolean} [open]
 */
function group(key, label, body, open = false) {
  return `<details class="sim-group" ${open ? "open" : ""} data-group="${key}">
    <summary>${escape(label)}${icon("chevron")}</summary>
    <div class="sim-group-body">${body}</div>
  </details>`;
}

/** The sliders of the ranking weights and the suitability/market-fit blend. */
function weightFields() {
  const weights = schema.domains
    .map((domain) => {
      const value = state.weights[domain.key];
      return `<div class="field"><div class="field-label"><label for="w-${domain.key}">${escape(domain.label)}</label><output id="w-${domain.key}-out" for="w-${domain.key}">${value}</output></div>
        <input class="range" type="range" id="w-${domain.key}" data-scope="weights" data-name="${domain.key}" data-kind="range" min="0" max="50" step="1" value="${value}"></div>`;
    })
    .join("");
  const blend = Math.round(state.suitability_weight * 100);
  return `${weights}
    <div class="field"><div class="field-label"><label for="blend">Suitability vs market fit</label><output id="blend-out" for="blend">${blend} / ${100 - blend}</output></div>
      <input class="range" type="range" id="blend" data-scope="root" data-name="suitability_weight" data-kind="range" min="0" max="100" step="5" value="${blend}"></div>
    <label class="switch"><span>Exclude a high regulatory or environmental risk</span><input type="checkbox" role="switch" data-scope="root" data-name="exclude_high_regulatory_risk" ${state.exclude_high_regulatory_risk ? "checked" : ""}></label>`;
}

/** The adjustable assumptions and the first year of operation. */
function assumptionFields() {
  const [first, last] = schema.start_years;
  return `${schema.assumptions.map((field) => fieldMarkup(field, state.assumptions[field.name], "assumptions")).join("")}
    <div class="field"><div class="field-label"><label for="start-year">First year of operation</label><output id="start-year-out" for="start-year">${state.start_year}</output></div>
      <input class="range" type="range" id="start-year" data-scope="root" data-name="start_year" data-kind="range" min="${first}" max="${last}" step="1" value="${state.start_year}"></div>
    <p class="caption">Water use by cooling type, solar and wind yields, the electricity tax and the jobs per MW keep their documented defaults.</p>`;
}

/** Draw the whole form from the schema and the current inputs. */
function renderForm() {
  const groups = schema.groups
    .map((g, i) => group(g.key, g.label, g.fields.map((field) => fieldMarkup(field, state.center[field.name], "center")).join(""), i < 2))
    .join("");
  setHTML($("#sim-form", root), `${groups}${group("weights", "Ranking weights", weightFields())}${group("assumptions", "Assumptions", assumptionFields())}`);
  $$(".range", root).forEach((range) => setFill(/** @type {HTMLInputElement} */ (range)));
}

/**
 * The schema of an input (null for the weights and the root settings).
 * @param {string | undefined} scope
 * @param {string | undefined} name
 * @returns {SchemaField | null | undefined}
 */
function fieldOf(scope, name) {
  if (scope === "center") return schema.groups.flatMap((g) => g.fields).find((field) => field.name === name);
  if (scope === "assumptions") return schema.assumptions.find((field) => field.name === name);
  return null;
}

/**
 * The value an input holds, converted as the API expects it (shares 0-1, empty = derived).
 * @param {HTMLInputElement} element
 * @returns {FieldValue}
 */
function readValue(element) {
  const { scope, name, kind } = element.dataset;
  const field = fieldOf(scope, name);
  if (element.type === "checkbox") return element.checked;
  if (element.value === "") return null;
  let value = Number(element.value);
  if (scope === "root" && name === "suitability_weight") value /= 100;
  if (field && field.percent) value /= 100;
  if (kind === "number" && field && !field.optional && Number.isNaN(value)) return null;
  return value;
}

/**
 * Keep an input's value in the state sent to the API.
 * @param {string} scope
 * @param {string} name
 * @param {FieldValue} value
 */
function store(scope, name, value) {
  if (scope === "center") state.center[name] = value;
  else if (scope === "assumptions") state.assumptions[name] = value;
  else if (scope === "weights") state.weights[name] = value;
  else if (name === "suitability_weight" || name === "start_year") state[name] = Number(value);
  else if (name === "exclude_high_regulatory_risk") state[name] = Boolean(value);
}

/**
 * Show a new value on the other controls of the same input (slider and box) and its output.
 * @param {HTMLInputElement} element
 * @param {FieldValue} value
 */
function syncSiblings(element, value) {
  const { scope, name, kind } = element.dataset;
  const field = fieldOf(scope, name);
  const shown = field && field.percent ? Math.round(Number(value) * 100) : value;
  $$(`[data-scope="${scope}"][data-name="${name}"]`, root).forEach((element2) => {
    const other = /** @type {HTMLInputElement} */ (element2);
    if (other === element) return;
    if (other.dataset.kind === "range") {
      other.value = String(Math.min(Number(shown), Number(other.max)));
      setFill(other);
    } else if (other.dataset.kind === "number") {
      other.value = shown === null ? "" : String(shown);
    }
  });
  if (kind === "range") setFill(element);
  const output = root.querySelector(`#${element.id}-out`);
  if (output) {
    if (name === "suitability_weight") output.textContent = `${Math.round(Number(value) * 100)} / ${100 - Math.round(Number(value) * 100)}`;
    else output.textContent = field ? display(field, value) : String(value);
  }
}

/** Re-run the simulation shortly after any input changes; Reset restores the defaults. */
function bindForm() {
  const form = $("#sim-form", root);
  form.addEventListener("input", (event) => {
    const element = event.target;
    if (!(element instanceof HTMLInputElement) || !element.dataset.name) return;
    const value = readValue(element);
    store(element.dataset.scope || "", element.dataset.name, value);
    syncSiblings(element, value);
    schedule();
  });
  form.addEventListener("click", (event) => {
    const button = event.target instanceof Element ? event.target.closest("button[data-value]") : null;
    if (!(button instanceof HTMLButtonElement)) return;
    const { scope = "", name = "", value = "" } = button.dataset;
    $$(`button[data-name="${name}"]`, form).forEach((other) => other.setAttribute("aria-pressed", String(other === button)));
    store(scope, name, value);
    schedule();
  });
  $("#sim-reset", root).addEventListener("click", () => {
    const keep = state.municipality;
    state = defaultsFrom(schema);
    state.municipality = keep;
    renderForm();
    run();
  });
}

// -- Simulation --------------------------------------------------------------

/**
 * Show whether the results are up to date, updating, or waiting for valid inputs.
 * @param {"busy" | "ready" | "error"} kind
 * @param {string} text
 */
function setStatus(kind, text) {
  const status = $("#sim-status", root);
  status.dataset.state = kind;
  $("span", status).textContent = text;
}

/** The body of POST /api/simulate for the current inputs (empty inputs are derived). */
function requestBody() {
  const center = Object.fromEntries(Object.entries(state.center).filter(([, value]) => value !== null && value !== ""));
  return {
    center,
    assumptions: state.assumptions,
    weights: state.weights,
    suitability_weight: state.suitability_weight,
    start_year: state.start_year,
    exclude_high_regulatory_risk: state.exclude_high_regulatory_risk,
    municipality: state.municipality,
    top: 25,
  };
}

/**
 * Simulate the current inputs (or show ``initial``, already simulated) and draw the results.
 * @param {SimulationResult | null} [initial]
 */
async function run(initial = null) {
  controller?.abort();
  controller = new AbortController();
  setStatus("busy", "Updating");
  try {
    const result = initial || (await post("/api/simulate", requestBody(), controller.signal));
    $("#sim-error", root).classList.remove("is-visible");
    setStatus("ready", "Up to date");
    renderResults(result);
  } catch (error) {
    if (error instanceof Error && error.name === "AbortError") return;
    const invalid = error instanceof ApiError && error.status === 422;
    setStatus("error", invalid ? "Check the inputs" : "Not updated");
    const box = $("#sim-error", root);
    box.textContent = failureMessage(error);
    box.classList.add("is-visible");
  }
}

/**
 * Why a simulation did not run, in the user's terms.
 * @param {unknown} error
 * @returns {string}
 */
function failureMessage(error) {
  if (!(error instanceof ApiError)) return "The simulation could not run. Is the server still running?";
  const reason = error.message.replace(/\.+$/, "");
  if (error.status === 422) return `Check the inputs: ${humanise(reason)}.`;
  if (error.status === 429) return "Too many simulations in a short time: wait a moment, then change an input again.";
  return `The simulation could not run: ${reason}.`;
}

const schedule = debounce(run, 280);

/**
 * Replace the technical input names in a server message with their labels.
 * @param {string} message
 */
function humanise(message) {
  const fields = [...schema.groups.flatMap((g) => g.fields), ...schema.assumptions];
  /** @type {Record<string, string>} */
  const names = Object.fromEntries(fields.map((field) => [field.name, field.label]));
  names.pue = "PUE";
  return message.replace(/\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b|\bpue\b/g, (name) => names[name] || name.replace(/_/g, " "));
}

/**
 * Detail the impact at another municipality.
 * @param {string} code
 */
function select(code) {
  state.municipality = code;
  run();
}

// -- Results ------------------------------------------------------------------

/**
 * A key figure card.
 * @param {string} label
 * @param {string} value
 * @param {string} [note]
 */
function kpi(label, value, note = "") {
  return `<div class="card stat kpi"><span class="stat-label">${label}</span><span class="stat-value">${value}</span>${note ? `<span class="stat-note">${note}</span>` : ""}</div>`;
}

/**
 * A figure of the strip that sums up the data center.
 * @param {string} label
 * @param {string} value
 * @param {string} note
 */
function strip(label, value, note) {
  return `<div class="stat"><span class="stat-label">${label}</span><span class="stat-value">${value}</span><span class="stat-note">${note}</span></div>`;
}

/**
 * The rows of the ranking table (wide screens).
 * @param {SimulationResult} result
 */
function rankingRows(result) {
  return result.ranking
    .map((item) => `<tr data-code="${item.code}" aria-selected="${item.code === result.selected.code}" tabindex="0">
      <td class="num"><strong>${item.recommended_rank}</strong></td>
      <td><span class="table-name"><strong>${escape(item.name)}</strong><span>${escape(item.province)}</span></span></td>
      <td><span class="meter meter--table"><meter min="0" max="100" value="${item.viability_score}" aria-label="Viability score out of 100">${number(item.viability_score, 1)}</meter><span>${number(item.viability_score, 1)}</span></span></td>
      <td>${chip(item.grid_status)}</td>
      <td>${chip(item.water_risk)}</td>
      <td>${chip(item.regulatory_risk)}</td>
      <td class="right num col-optional">${number(item.latency_ms, 1)} ms</td>
      <td class="right num col-optional">${number(item.energy_share_of_municipal_pct, 1)} %</td>
    </tr>`)
    .join("");
}

/**
 * The ranking as a list of cards, for phones, where the table does not fit:
 * each card is a button that details its municipality.
 * @param {SimulationResult} result
 */
function rankingCards(result) {
  return result.ranking
    .map((item) => `<li><button type="button" class="rank-card" data-code="${item.code}" aria-current="${item.code === result.selected.code}">
      <span class="rank-card-head"><span class="rank-card-rank num">${item.recommended_rank}</span>
        <span class="table-name"><strong>${escape(item.name)}</strong><span>${escape(item.province)}</span></span></span>
      <span class="rank-card-score"><span>Viability</span><span class="meter"><meter min="0" max="100" value="${item.viability_score}" aria-label="Viability score out of 100">${number(item.viability_score, 1)}</meter><span>${number(item.viability_score, 1)}</span></span></span>
      <span class="rank-card-checks"><span>Grid ${chip(item.grid_status)}</span><span>Water ${chip(item.water_risk)}</span><span>Regulatory ${chip(item.regulatory_risk)}</span></span>
      <span class="rank-card-meta num">${number(item.latency_ms, 1)} ms latency &middot; ${number(item.energy_share_of_municipal_pct, 1)} % of the local electricity</span>
    </button></li>`)
    .join("");
}

/**
 * The four checks of the selected municipality, one card each.
 * @param {string} label
 * @param {string} chipMarkup
 * @param {string} note
 */
function checkCard(label, chipMarkup, note) {
  return `<div class="card stat check-card"><span class="stat-label">${label}</span><span>${chipMarkup}</span><span class="stat-note">${note}</span></div>`;
}

/** @type {Record<string, string>} */
const DESIGN_CHIP = { good: "Within range", warning: "Check", critical: "Out of range" };

/**
 * The design checks: each value, its status (info rows only report) and why.
 * @param {DesignCheck[]} checks
 */
function designCard(checks) {
  const rows = checks
    .map((item) => `<div class="design-row">
      <span class="design-label">${escape(item.label)}</span>
      <span class="design-value num">${item.value === null ? "–" : withUnit(item.value, Number.isInteger(item.value) || item.value >= 100 ? 0 : item.value >= 10 ? 1 : 2, item.unit)}</span>
      ${item.status === "info" ? '<span class="design-chip-placeholder" aria-hidden="true"></span>' : chip(item.status, DESIGN_CHIP[item.status])}
      <span class="design-note">${escape(item.note)}</span>
    </div>`)
    .join("");
  return `<div class="card-head"><div><h2 class="card-title">Design checks</h2><p class="caption">Racks, servers, rooms, tier, storage and computing, checked before any location</p></div></div>
    <div class="design-list">${rows}</div>`;
}

/**
 * One figure of the territorial impact.
 * @param {string} label
 * @param {string} value
 */
function impactItem(label, value) {
  return `<div class="stat"><span class="stat-label">${label}</span><span class="stat-value stat-value--md">${value}</span></div>`;
}

/**
 * Draw every result of a simulation.
 * @param {SimulationResult} result
 */
function renderResults(result) {
  const b = result.balance;
  const s = result.selected;
  const row = s.row;
  const summary = s.summary;
  const life = s.outlook.year.length;
  const assumptions = result.assumptions;

  setHTML($("#sim-kpis", root), [
    strip("Consumption", energy(b.energy_mwh), "Per year"),
    strip("Peak power", withUnit(b.peak_mw, 1, "MW"), "IT power × PUE"),
    strip("From the grid", energy(b.grid_energy_mwh), b.own_generation_mwh ? `${energy(b.own_generation_mwh)} on site` : "No own generation"),
    strip("Water", withUnit(b.water_m3 / 1e3, 1, "k m³"), `Per year, WUE ${number(b.wue_l_per_kwh, 2)}`),
    strip("Investment", money(b.investment_eur), `${money(b.revenue_eur)} rent a year`),
  ].join(""));

  setHTML($("#sim-design", root), designCard(result.design));

  setHTML($("#sim-feasible", root), `<strong>${number(result.feasible)}</strong> of ${number(result.total)} municipalities pass the checks: enough grid capacity within 25 km, a round-trip latency within the maximum and no high water risk${state.exclude_high_regulatory_risk ? ", and no high regulatory risk" : ""}.`);
  // The ranking is drawn again: the focus returns to the municipality it was on.
  const active = document.activeElement;
  const focused = active instanceof HTMLElement && active.dataset.code && active.closest("#sim-ranking")
    ? `${active.tagName.toLowerCase()}[data-code="${active.dataset.code}"]`
    : null;
  setHTML($("#sim-table tbody", root), rankingRows(result));
  setHTML($("#sim-cards", root), rankingCards(result));
  const target = focused ? root.querySelector(`#sim-ranking ${focused}`) : null;
  if (target instanceof HTMLElement) target.focus({ preventScroll: true });

  /** @type {string[]} */
  const feasibleCodes = [];
  /** @type {number[]} */
  const feasibleScores = [];
  /** @type {string[]} */
  const muted = [];
  result.map.codes.forEach((code, i) => {
    if (result.map.feasible[i]) {
      feasibleCodes.push(code);
      feasibleScores.push(result.map.score[i]);
    } else {
      muted.push(code);
    }
  });
  choropleth($("#sim-map", root), { codes: feasibleCodes, values: feasibleScores, muted, highlight: s.code, onSelect: select });

  setHTML($("#sim-selected", root), `
    <div class="selected-head">
      <div class="stack stack--sm">
        <p class="eyebrow">Impact at</p>
        <h2 class="h2">${escape(s.name)}</h2>
        <div class="row"><span class="pill">${row.feasible ? "Passes the checks" : "Fails a check"}</span><span class="muted">${escape(s.province)} &middot; ${escape(s.region)} &middot; ${escape(systemName(summary.electricity_system))}</span></div>
      </div>
      <a class="btn btn-outline" href="#/explore/${s.code}">Municipality profile ${icon("arrow")}</a>
    </div>
    <div class="grid grid-4" id="sim-checks">
      ${checkCard("Grid connection", chip(row.grid_status), `${number(row.grid_capacity_mw)} MW usual connection within 25 km, for a ${number(b.peak_mw, 1)} MW peak; ${row.dual_feed ? "two independent feeds possible" : "a single feed only"}`)}
      ${checkCard("Water risk", chip(row.water_risk), `${number(row.water_share_of_municipal_use_pct, 1)} % of the municipal water use; ${plural(row.water_risk_points, "risk point")}`)}
      ${checkCard("Regulatory risk", chip(row.regulatory_risk), `${plural(row.regulatory_risk_points, "risk point")} from protected areas, floods and earthquakes`)}
      ${checkCard("Connectivity", row.latency_ok ? chip("good", "Within reach") : chip("critical", "Too far"), `${number(row.latency_ms, 1)} ms round trip to a major hub; ${row.operators_ok ? "enough" : "fewer than required"} network operators within 50 km`)}
    </div>
    <div class="grid grid-4" id="sim-money">
      ${kpi("Municipal electricity", withUnit(row.energy_share_of_municipal_pct, 1, "%"), `${number(row.energy_share_of_region_pct, 2)} % of the region's demand`)}
      ${kpi("Operating cost, first year", money(s.outlook.operating_cost_eur[0]), `${money(summary.operating_cost_total_eur)} over ${life} years`)}
      ${kpi("Return on investment", withUnit(summary.roi_pct, 1, "%"), summary.payback_year ? `Paid back in ${summary.payback_year}` : "Not paid back in its life")}
      ${kpi("Net present value", money(summary.npv_eur), `At a ${number(assumptions.discount_rate_pct, 1)} % discount rate`)}
    </div>
    <div class="grid grid-2">
      <div class="card">
        <div class="card-head"><div><h3 class="card-title">Operating cost and revenue</h3><p class="caption">Million EUR per year, with the 80 % range of the electricity price forecast</p></div></div>
        <div class="legend"><span class="legend-swatch"><i class="swatch-series-2"></i>Operating cost</span><span class="legend-swatch"><i class="swatch-series-1"></i>Revenue</span></div>
        <div class="chart" id="cost-chart"></div>
      </div>
      <div class="card">
        <div class="card-head"><div><h3 class="card-title">Emissions</h3><p class="caption">t CO2-eq per year from the forecast carbon intensity of the ${escape(systemName(summary.electricity_system).toLowerCase())}</p></div></div>
        <div class="legend"><span class="legend-swatch"><i class="swatch-series-2"></i>Carbon footprint (after renewable purchases)</span><span class="legend-swatch"><i class="swatch-series-1"></i>Indirect emissions (all grid energy)</span></div>
        <div class="chart" id="emissions-chart"></div>
      </div>
    </div>
    <div class="card">
      <div class="card-head"><div><h3 class="card-title">Territorial impact</h3><p class="caption">Jobs, investment, land, water and carbon over the data center's life</p></div></div>
      <div class="grid grid-4">
        ${impactItem("Direct jobs", number(row.direct_jobs))}
        ${impactItem("Indirect and induced jobs", number(row.indirect_jobs))}
        ${impactItem("Jobs per 1,000 inhabitants", number(row.jobs_per_1000_inhabitants, 1))}
        ${impactItem("Induced investment", money(row.induced_investment_eur))}
        ${impactItem("Local spending vs municipal income", withUnit(row.local_spending_share_of_income_pct, 2, "%"))}
        ${impactItem("Vacant urban land used", withUnit(row.land_share_of_vacant_pct, 1, "%"))}
        ${impactItem("Land at cadastral value", money(row.land_cost_eur))}
        ${impactItem(`Carbon footprint, ${life} years`, withUnit(summary.carbon_footprint_total_t, 0, "t"))}
      </div>
      <p class="caption" id="sim-impact-note">Indirect jobs from ${number(assumptions.local_jobs_per_mw, 2)} local jobs per MW; induced investment ${number(assumptions.local_spending_share * 100)} % of the investment; electricity cost = grid energy × (forecast price + ${number(assumptions.access_toll_eur_mwh)} EUR/MWh tolls) × (1 + ${number(assumptions.electricity_tax_pct, 2)} % electricity tax); IP transit ${money(b.network_cost_eur)} a year for a ${number(Number(state.center.traffic_peak_gbps))} Gbps peak (${number(b.data_transferred_pb, 0)} PB a year at the average traffic). Years after the forecast horizon keep its last value.</p>
    </div>`);
  costChart($("#cost-chart", root), s.outlook);
  emissionsChart($("#emissions-chart", root), s.outlook);
}

/** @type {Record<string, string>} */
const SYSTEMS = { PEN: "Peninsular system", "04": "Balearic system", "05": "Canary system", 18: "Ceuta system", 19: "Melilla system" };

/**
 * The name of an electricity system.
 * @param {string} code
 */
function systemName(code) {
  return SYSTEMS[code] || code;
}

// -- Page ------------------------------------------------------------------------

/**
 * Draw the simulator; the address can set inputs (``?it_power_mw=50``) and the municipality.
 * @param {HTMLElement} container
 * @param {string[]} _params
 * @param {URLSearchParams} query
 */
export async function render(container, _params, query) {
  const current = viewToken(container);
  /** @type {SimulatorSchema} */
  const form = await get("/api/simulator/schema");
  if (!current()) return;
  root = container;
  schema = form;
  state = defaultsFrom(schema);
  for (const [name, value] of query.entries()) {
    if (name === "municipality") state.municipality = value;
    else if (name in state.center) state.center[name] = Number.isNaN(Number(value)) ? value : Number(value);
  }

  // The first simulation runs while the loading skeleton shows, so the results
  // appear complete instead of growing under the reader's eyes.
  /** @type {SimulationResult | null} */
  let initial = null;
  try {
    initial = await post("/api/simulate", requestBody());
  } catch {
    // run() below tries again and reports the error in the page.
  }
  if (!current()) return;

  setHTML(root, `
    <section class="page-head">
      <div class="container">
        <p class="eyebrow">Scenario simulator</p>
        <div class="page-head-row">
          <h1 class="h1">Size it. Place it. <em>Forecast it.</em></h1>
        </div>
        <p class="lead">Describe your data center. All 8,132 municipalities are re-evaluated at once against the grid, water, risk and connectivity checks, with ten-year costs and emissions from the forecasts.</p>
      </div>
    </section>
    <section class="page-body">
      <div class="container sim-layout">
        <aside class="card sim-panel" aria-label="Data center inputs">
          <div class="sim-panel-head">
            <div class="stack stack--xs"><h2 class="card-title">Your data center</h2>
              <span class="sim-status" id="sim-status" data-state="busy" role="status"><i></i><span>Updating</span></span></div>
            <button class="btn btn-outline btn-sm" type="button" id="sim-reset">${icon("reset")} Reset</button>
          </div>
          <div class="sim-panel-body" id="sim-form" role="group" aria-label="Data center inputs"></div>
        </aside>
        <div class="sim-results">
          <div class="error-box" id="sim-error" role="alert"></div>
          <div class="card kpi-strip" id="sim-kpis" role="group" aria-label="Your data center in figures"></div>
          <div class="card" id="sim-design"></div>
          <div class="card">
            <div class="card-head"><div><h2 class="card-title">Where it fits</h2><p class="caption" id="sim-feasible"></p></div></div>
            <div class="map" id="sim-map" role="img" aria-label="Map of the municipalities that pass the checks"></div>
            <div class="legend"><span class="legend-ramp">Lower<i></i>Higher viability</span><span class="legend-swatch"><i></i>Fails a check</span><span class="caption">Click a municipality to see its impact.</span></div>
          </div>
          <div class="card" id="sim-ranking">
            <div class="card-head"><div><h2 class="card-title" id="sim-ranking-title">Recommended municipalities</h2><p class="caption">The 25 best municipalities that pass the checks, by re-weighted viability</p></div></div>
            <div class="table-wrap ranking-table"><table class="table table--compact" id="sim-table" aria-labelledby="sim-ranking-title">
              <thead><tr><th>#</th><th>Municipality</th><th>Viability</th><th>Grid</th><th>Water</th><th>Regulatory</th><th class="right col-optional">Latency</th><th class="right col-optional">Local electricity</th></tr></thead>
              <tbody></tbody>
            </table></div>
            <ol class="rank-cards" id="sim-cards" aria-labelledby="sim-ranking-title"></ol>
          </div>
          <div class="stack stack--lg" id="sim-selected"></div>
        </div>
      </div>
    </section>`);

  renderForm();
  bindForm();
  // A row of the table, or a card on phones, details its municipality.
  $("#sim-ranking", root).addEventListener("click", (event) => {
    const item = event.target instanceof Element ? event.target.closest("[data-code]") : null;
    if (item instanceof HTMLElement && item.dataset.code) select(item.dataset.code);
  });
  $("#sim-table", root).addEventListener("keydown", (event) => {
    const row = event.target instanceof Element ? event.target.closest("tr[data-code]") : null;
    if (row instanceof HTMLElement && row.dataset.code && (event.key === "Enter" || event.key === " ")) {
      event.preventDefault();
      select(row.dataset.code);
    }
  });
  await run(initial);
}

/** Stop the simulation in flight when the reader leaves the page, and drop the slider fills. */
export function leave() {
  controller?.abort();
  fills.clear();
  document.getElementById("range-fills")?.remove();
}
