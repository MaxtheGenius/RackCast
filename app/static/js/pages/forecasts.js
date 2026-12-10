// Forecasts: every ten-year forecast with its intervals and its backtest.

import { get } from "../api.js";
import { accuracyChart, clearCharts, fanChart } from "../charts.js";
import { $, $$, errorNotice, escape, viewToken } from "../dom.js";
import { number } from "../format.js";

let root = null;
let catalog = null;
let choice = null;

const METHOD_NAMES = {
  sarima: "Seasonal ARIMA",
  arima: "ARIMA",
  ets: "Exponential smoothing (ETS)",
  naive: "Naive (last value)",
  seasonal_naive: "Seasonal naive",
  drift: "Drift (average change)",
  mean: "Historical mean",
};

function variableOf(key) {
  return catalog.variables.find((item) => item.variable === key) || catalog.variables[0];
}

function fromQuery(query) {
  const variable = variableOf(query.get("variable"));
  const scope = variable.scopes.some((s) => s.code === query.get("scope")) ? query.get("scope") : variable.scopes[0].code;
  const frequency = variable.frequencies.includes(query.get("frequency")) ? query.get("frequency") : variable.frequencies[0];
  return { variable: variable.variable, scope, frequency };
}

function go(next) {
  const query = new URLSearchParams(next).toString();
  history.replaceState(null, "", `#/forecasts?${query}`);
  choice = next;
  renderControls();
  renderSeries();
}

function renderControls() {
  const variable = variableOf(choice.variable);
  $("#fc-controls", root).innerHTML = `
    <div class="tabs" role="tablist" aria-label="Variable">
      ${catalog.variables.map((item) => `<button type="button" role="tab" data-variable="${item.variable}" aria-selected="${item.variable === choice.variable}">${escape(item.label)}</button>`).join("")}
    </div>
    <div class="toolbar">
      <label class="field" style="min-width:16.25rem"><span class="field-label">Scope</span>
        <select class="select" id="fc-scope">${variable.scopes.map((scope) => `<option value="${scope.code}" ${scope.code === choice.scope ? "selected" : ""}>${escape(scope.name)}</option>`).join("")}</select></label>
      <div class="field"><span class="field-label" id="fc-frequency-label">Frequency</span>
        <div class="segmented" role="group" aria-labelledby="fc-frequency-label" style="min-width:13.75rem">
          ${["year", "month"].map((frequency) => `<button type="button" data-frequency="${frequency}" aria-pressed="${frequency === choice.frequency}" ${variable.frequencies.includes(frequency) ? "" : "disabled"}>${frequency === "year" ? "Yearly" : "Monthly"}</button>`).join("")}
        </div></div>
    </div>`;
  $$("[data-variable]", root).forEach((button) =>
    button.addEventListener("click", () => {
      const next = variableOf(button.dataset.variable);
      go({ variable: next.variable, scope: next.scopes[0].code, frequency: next.frequencies[0] });
    }),
  );
  $("#fc-scope", root).addEventListener("change", (event) => go({ ...choice, scope: event.target.value }));
  $$("[data-frequency]", root).forEach((button) =>
    button.addEventListener("click", () => {
      if (!button.disabled) go({ ...choice, frequency: button.dataset.frequency });
    }),
  );
}

async function renderSeries() {
  const request = { ...choice };
  const body = $("#fc-body", root);
  body.classList.add("is-updating");
  body.setAttribute("aria-busy", "true");
  let series;
  try {
    series = await get(`/api/forecasts/series?variable=${request.variable}&scope=${request.scope}&frequency=${request.frequency}`);
  } catch (error) {
    body.innerHTML = errorNotice(error);
    return;
  } finally {
    body.classList.remove("is-updating");
    body.removeAttribute("aria-busy");
  }
  if (choice.variable !== request.variable || choice.scope !== request.scope || choice.frequency !== request.frequency) return;
  clearCharts();
  const selected = series.accuracy.find((item) => item.selected) || series.accuracy[0];
  const f = series.forecast;
  const last = f.value.length - 1;
  const lastObserved = series.history.y[series.history.y.length - 1];
  const monthly = series.frequency === "month";
  const tableRows = f.x
    .map((x, i) => `<tr><td>${monthly ? x.slice(0, 7) : x.slice(0, 4)}</td><td class="right"><strong>${number(f.value[i], series.digits)}</strong></td>
      <td class="right">${number(f.lower_80[i], series.digits)}–${number(f.upper_80[i], series.digits)}</td>
      <td class="right">${number(f.lower_95[i], series.digits)}–${number(f.upper_95[i], series.digits)}</td></tr>`)
    .join("");

  $("#fc-body", root).innerHTML = `
    <div class="card">
      <div class="card-head">
        <div><h2 class="card-title">${escape(series.label)} &middot; ${escape(series.scope_name)}</h2>
          <p class="caption">${monthly ? "Monthly" : "Yearly"} values in ${escape(series.unit)}, observed and forecast to ${f.x[last].slice(0, 4)}</p></div>
      </div>
      <div class="legend"><span class="legend-swatch legend-swatch--line"><i style="border-color:var(--ink)"></i>Observed</span><span class="legend-swatch legend-swatch--line"><i style="border-top:2px dashed var(--chart-primary)"></i>Forecast (median)</span><span class="legend-swatch"><i style="background:var(--chart-primary);opacity:.4"></i>80 % interval</span><span class="legend-swatch"><i style="background:var(--chart-primary);opacity:.2"></i>95 % interval</span></div>
      <div class="chart chart--tall" id="fc-chart"></div>
    </div>
    <div class="grid grid-4">
      <div class="card stat kpi"><span class="stat-label">Last observed</span><span class="stat-value">${number(lastObserved, series.digits)}<small>${escape(series.unit)}</small></span><span class="stat-note">${series.history.x[series.history.x.length - 1].slice(0, monthly ? 7 : 4)}</span></div>
      <div class="card stat kpi"><span class="stat-label">Forecast ${f.x[last].slice(0, monthly ? 7 : 4)}</span><span class="stat-value">${number(f.value[last], series.digits)}<small>${escape(series.unit)}</small></span><span class="stat-note">95 %: ${number(f.lower_95[last], series.digits)}–${number(f.upper_95[last], series.digits)}</span></div>
      <div class="card stat kpi"><span class="stat-label">Backtest error</span><span class="stat-value">${number(selected.mape_pct, 2)}<small>% MAPE</small></span><span class="stat-note">${selected.forecasts} forecasts checked against reality</span></div>
      <div class="card stat kpi"><span class="stat-label">Interval coverage</span><span class="stat-value">${number(selected.coverage_95_pct, 0)}<small>%</small></span><span class="stat-note">Actual values inside the 95 % interval</span></div>
    </div>
    <div class="grid grid-2">
      <div class="card">
        <div class="card-head"><div><h2 class="card-title">Selected model</h2><p class="caption">Chosen by the lowest backtest error among the candidates of its group</p></div></div>
        <dl class="definition-list">
          <div><dt>Method</dt><dd>${escape(METHOD_NAMES[series.method] || series.method)}</dd></div>
          <div><dt>Specification</dt><dd>${escape(series.specification)}</dd></div>
          <div><dt>80 % interval coverage</dt><dd>${number(selected.coverage_80_pct, 0)} %</dd></div>
          <div><dt>95 % interval coverage</dt><dd>${number(selected.coverage_95_pct, 0)} %</dd></div>
          <div><dt>Simulated paths</dt><dd>1,000</dd></div>
        </dl>
      </div>
      <div class="card">
        <div class="card-head"><div><h2 class="card-title">Backtest of every candidate</h2><p class="caption">Mean absolute percentage error on past origins (lower is better)</p></div></div>
        <div class="chart chart--short" id="fc-accuracy"></div>
      </div>
    </div>
    <div class="card">
      <div class="card-head"><div><h2 class="card-title">Forecast values</h2><p class="caption">${escape(series.unit)}; medians of 1,000 simulated paths with their intervals</p></div></div>
      <div class="table-wrap" style="max-height:${monthly ? "26.25rem" : "none"}"><table class="table table--static">
        <thead><tr><th>${monthly ? "Month" : "Year"}</th><th class="right">Forecast</th><th class="right">80 % interval</th><th class="right">95 % interval</th></tr></thead>
        <tbody>${tableRows}</tbody>
      </table></div>
    </div>`;
  fanChart($("#fc-chart", root), {
    history: series.history,
    forecast: f,
    unit: series.unit,
    digits: series.digits,
    height: 440,
    tickformat: "%Y",
  });
  accuracyChart($("#fc-accuracy", root), series.accuracy);
}

export async function render(container, params, query) {
  const current = viewToken(container);
  const list = await get("/api/forecasts");
  if (!current()) return;
  root = container;
  catalog = list;
  choice = fromQuery(query);
  root.innerHTML = `
    <section class="page-head">
      <div class="container">
        <p class="eyebrow">Ten-year forecasts</p>
        <h1 class="h1">What the next decade <em>looks like</em></h1>
        <p class="lead">Electricity demand, wholesale prices, the renewable share, the carbon intensity of each electricity system and the population, forecast with statistical models chosen by backtesting, with 80 % and 95 % intervals.</p>
      </div>
    </section>
    <section class="page-body">
      <div class="container stack" style="gap:1.5rem">
        <div class="stack" id="fc-controls" style="gap:1.25rem"></div>
        <div class="stack" id="fc-body" style="gap:1.5rem"></div>
      </div>
    </section>`;
  renderControls();
  await renderSeries();
}

export async function update(params, query) {
  choice = fromQuery(query);
  renderControls();
  await renderSeries();
}
