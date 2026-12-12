// Plotly charts in the RackCast style.
//
// Rules (from the data visualization method of the project): one brand color
// for single series, the two validated categorical colors for pairs, thin
// marks, a recessive grid, hover read-outs on every mark, and no chart that
// relies on color alone (series are also named in the card's legend).

import { escape, setHTML } from "./dom.js";
import { number } from "./format.js";
import { currentTheme, onThemeChange, tokens } from "./theme.js";

/** Each chart on the page and the function that draws it again. @type {Map<HTMLElement, () => Promise<void>>} */
const registry = new Map();
// The draw in progress of each chart: a chart is only purged once its draw has
// finished, because purging a chart (or a map) mid-draw makes Plotly throw.
/** @type {WeakMap<HTMLElement, Promise<unknown>>} */
const pending = new WeakMap();

/** @param {HTMLElement} element */
function purgeWhenIdle(element) {
  const draw = pending.get(element);
  const purge = () => {
    if (Plotly) Plotly.purge(element);
  };
  if (draw) draw.then(purge, purge);
  else purge();
}
const fontsReady = document.fonts ? document.fonts.ready : Promise.resolve();

onThemeChange(() => {
  for (const [element, render] of registry) {
    if (element.isConnected) render();
    else registry.delete(element);
  }
});

/** Forget every chart of the previous page. */
export function clearCharts() {
  for (const element of registry.keys()) purgeWhenIdle(element);
  registry.clear();
}

const CONFIG = { displayModeBar: false, responsive: true, scrollZoom: false };

// plotly.js is large: it is loaded with the first chart, not before the page,
// so text and figures appear at once and the charts follow. The partial bundle
// built by app/build/build.mjs holds only the traces RackCast draws, and the
// map traces, which bring MapLibre GL, load with the first map.
/** @type {Record<"charts" | "maps", string>} */
const BUNDLES = { charts: "/static/vendor/plotly/charts.js", maps: "/static/vendor/plotly/maps.js" };
/** @type {Record<string, Promise<any> | undefined>} */
const loading = {};
/** @type {any} The plotly.js module, once loaded. */
let Plotly = null;

/**
 * Load plotly.js once, with the map traces when ``maps`` is set.
 * @param {{ maps?: boolean }} [options]
 * @returns {Promise<any>}
 */
export function loadPlotly({ maps = false } = {}) {
  const key = maps ? "maps" : "charts";
  loading[key] ??= import(BUNDLES[key]).then(
    (module) => (Plotly = module.default),
    () => {
      delete loading[key];
      throw new Error("The charting library could not be loaded.");
    },
  );
  return loading[key];
}

// Sizes in a Plotly figure that follow the root font size on large screens.
const SCALED = new Set(["size", "height", "ticklen", "standoff", "xshift", "yshift", "cornerradius"]);
// Data, not sizes: returned untouched (and never copied, which keeps big GeoJSON fast).
const DATA_KEYS = new Set(["geojson", "x", "y", "z", "lon", "lat", "locations", "customdata", "text", "style"]);

/**
 * Multiply every size of a figure by ``k`` (fonts, margins, heights, lines, markers).
 * @param {any} value
 * @param {number} k
 * @param {string} [parent]
 * @returns {any}
 */
export function scaleFigure(value, k, parent = "") {
  if (k === 1 || value === null || typeof value !== "object") return value;
  if (Array.isArray(value)) return value.map((item) => scaleFigure(item, k, parent));
  /** @type {Record<string, unknown>} */
  const out = {};
  for (const [key, item] of Object.entries(value)) {
    if (DATA_KEYS.has(key)) {
      out[key] = item;
      continue;
    }
    const scalable = SCALED.has(key) || (parent === "margin" && "lrtb".includes(key) && key.length === 1) || (key === "width" && parent === "line");
    if (scalable && typeof item === "number") out[key] = item * k;
    else if (scalable && Array.isArray(item) && item.every((entry) => typeof entry === "number")) out[key] = item.map((entry) => entry * k);
    else out[key] = typeof item === "object" ? scaleFigure(item, k, key) : item;
  }
  return out;
}

/** @type {number | null} */
let lastScale = null;
window.addEventListener("resize", () => {
  const scale = tokens().scale;
  if (lastScale !== null && scale !== lastScale) {
    for (const [element, render] of registry) if (element.isConnected) render();
  }
  lastScale = scale;
});

/**
 * Say inside a chart's box why it could not be drawn; the rest of the page keeps working.
 * @param {HTMLElement} element
 * @param {unknown} error
 */
export function chartFailed(element, error) {
  console.error(error);
  if (!element.isConnected) return;
  element.classList.remove("skeleton");
  const reason = (error instanceof Error && error.message) || "This chart could not be drawn.";
  setHTML(element, `<p class="chart-failed" role="status">${escape(reason)} Reload the page to try again.</p>`);
}

/**
 * Draw with ``build(tokens)`` now and again whenever the theme changes.
 * A chart that cannot be drawn shows why in its place and resolves to null.
 *
 * Maps are drawn from scratch when the theme changes: MapLibre cannot swap
 * a whole style in place reliably, and a fresh map is just as fast. Maps pass
 * ``maps: true``, which loads the map traces with plotly.js.
 * @param {HTMLElement} element
 * @param {(t: Tokens) => Figure} build
 * @param {Record<string, unknown>} [config]
 * @param {{ redrawOnTheme?: boolean, afterRender?: (element: any) => void, maps?: boolean }} [options]
 * @returns {Promise<HTMLElement | null>}
 */
export async function draw(element, build, config = {}, { redrawOnTheme = false, afterRender, maps = false } = {}) {
  try {
    await Promise.all([fontsReady, loadPlotly({ maps })]);
  } catch (error) {
    chartFailed(element, error);
    return null;
  }
  const render = async () => {
    // Wait for a draw still in progress on this element before starting another.
    await (pending.get(element) || Promise.resolve()).catch(() => {});
    if (!element.isConnected) return;
    const t = tokens();
    lastScale = t.scale;
    const raw = build(t);
    const figure = { data: scaleFigure(raw.data, t.scale), layout: scaleFigure(raw.layout, t.scale) };
    const theme = currentTheme();
    if (redrawOnTheme && element.dataset.theme && element.dataset.theme !== theme) {
      Plotly.purge(element);
      delete element.dataset.bound; // purge also removes the event handlers
    }
    element.dataset.theme = theme;
    const drawing = Plotly.react(element, figure.data, figure.layout, { ...CONFIG, ...config });
    pending.set(element, drawing);
    await drawing;
    if (afterRender) afterRender(element);
  };
  registry.set(element, render);
  try {
    await render();
  } catch (error) {
    registry.delete(element);
    chartFailed(element, error);
    return null;
  }
  return element;
}

/**
 * A CSS color (hex or rgb) with the given opacity.
 * @param {string} color
 * @param {number} alpha
 */
export function rgba(color, alpha) {
  const value = color.trim();
  if (value.startsWith("rgba") || value.startsWith("rgb")) {
    const parts = value.replace(/rgba?\(|\)/g, "").split(",").map((part) => part.trim());
    return `rgba(${parts[0]}, ${parts[1]}, ${parts[2]}, ${alpha})`;
  }
  const hex = value.replace("#", "");
  const full = hex.length === 3 ? hex.split("").map((c) => c + c).join("") : hex;
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(full.slice(i, i + 2), 16));
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

/**
 * Shared layout: transparent, DM Sans, recessive axes.
 * @param {Tokens} t
 * @param {Record<string, any>} [extra] settings merged into the defaults
 * @returns {Record<string, any>}
 */
export function baseLayout(t, extra = {}) {
  /** @type {Record<string, any>} */
  const layout = {
    paper_bgcolor: "rgba(0,0,0,0)",
    plot_bgcolor: "rgba(0,0,0,0)",
    font: { family: t.font, size: 13, color: t.ink2 },
    margin: { l: 8, r: 12, t: 12, b: 8 },
    showlegend: false,
    hoverlabel: {
      bgcolor: t.surface,
      bordercolor: t.lineStrong,
      font: { family: t.font, color: t.ink, size: 13 },
      align: "left",
    },
    xaxis: {
      showgrid: false,
      zeroline: false,
      showline: true,
      linecolor: t.axis,
      ticks: "outside",
      tickcolor: t.axis,
      ticklen: 4,
      tickfont: { color: t.ink3, size: 12 },
      automargin: true,
      fixedrange: true,
    },
    yaxis: {
      gridcolor: t.grid,
      zeroline: false,
      showline: false,
      tickfont: { color: t.ink3, size: 12 },
      automargin: true,
      fixedrange: true,
    },
  };
  for (const [key, value] of Object.entries(extra)) {
    layout[key] = typeof value === "object" && !Array.isArray(value) && layout[key] ? { ...layout[key], ...value } : value;
  }
  return layout;
}

/**
 * History as a solid line and the forecast as a dashed median with its 80 %
 * and 95 % bands. The forecast starts from the last observed value, so the two
 * lines read as one continuous series.
 * @param {HTMLElement} element
 * @param {{ history: Observed, forecast: Forecast, unit: string, digits?: number, height?: number, tickformat?: string }} series
 */
export function fanChart(element, { history, forecast, unit, digits = 1, height = 380, tickformat }) {
  return draw(element, (t) => {
    const color = t.primary;
    const lastX = history.x[history.x.length - 1];
    const lastY = history.y[history.y.length - 1];
    const x = [lastX, ...forecast.x];
    /**
     * @param {"lower_80" | "lower_95"} lower
     * @param {"upper_80" | "upper_95"} upper
     * @param {number} alpha
     * @param {string} name
     */
    const band = (lower, upper, alpha, name) => ({
      x: [...x, ...[...x].reverse()],
      y: [lastY, ...forecast[upper], ...[...forecast[lower]].reverse(), lastY],
      type: "scatter",
      mode: "lines",
      fill: "toself",
      fillcolor: rgba(color, alpha),
      line: { width: 0 },
      hoverinfo: "skip",
      name,
    });
    const format = `,.${digits}f`;
    return {
      data: [
        band("lower_95", "upper_95", 0.12, "95 % interval"),
        band("lower_80", "upper_80", 0.22, "80 % interval"),
        {
          x: history.x, y: history.y, type: "scatter", mode: "lines", name: "Observed",
          line: { color: t.ink, width: 2 },
          hovertemplate: `<b>%{y:${format}} ${unit}</b><br>%{x|%Y}<br>Observed<extra></extra>`,
        },
        {
          x, y: [lastY, ...forecast.value], type: "scatter", mode: "lines", name: "Forecast",
          line: { color, width: 2.5, dash: "dash" },
          customdata: [[lastY, lastY], ...forecast.value.map((_, i) => [forecast.lower_95[i], forecast.upper_95[i]])],
          hovertemplate: `<b>%{y:${format}} ${unit}</b><br>%{x|%Y}<br>95 %: %{customdata[0]:${format}}–%{customdata[1]:${format}}<extra>Forecast</extra>`,
        },
      ],
      layout: baseLayout(t, {
        height,
        hovermode: "closest",
        xaxis: { type: "date", tickformat: tickformat || "%Y" },
        yaxis: { title: { text: unit, font: { size: 12, color: t.ink3 }, standoff: 8 }, tickformat: "," },
        shapes: [{
          type: "line", xref: "x", yref: "paper", x0: lastX, x1: lastX, y0: 0, y1: 1,
          line: { color: t.lineStrong, width: 1, dash: "dot" },
        }],
        annotations: [{
          x: lastX, y: 1, xref: "x", yref: "paper", text: "FORECAST", showarrow: false, xanchor: "left",
          xshift: 8, yanchor: "top", font: { size: 11, color: t.ink3, family: t.font },
        }],
      }),
    };
  });
}

/**
 * Break a long axis label into lines of about ``width`` characters.
 * @param {string} text
 * @param {number} width
 */
export function wrapLabel(text, width) {
  if (text.length <= width) return text;
  const lines = [""];
  for (const word of text.split(" ")) {
    const line = lines[lines.length - 1];
    if (line && line.length + word.length + 1 > width) lines.push(word);
    else lines[lines.length - 1] = line ? `${line} ${word}` : word;
  }
  return lines.join("<br>");
}

/**
 * Characters that fit beside a bar chart in ``element`` (labels take about 40 %).
 * @param {HTMLElement} element
 */
function labelWidth(element) {
  const width = element.clientWidth || 600;
  return width < 420 ? 16 : width < 640 ? 24 : 60;
}

/**
 * Horizontal bars of one series (scores 0-100, for example).
 * @param {HTMLElement} element
 * @param {{ labels: string[], values: number[], max?: number, suffix?: string, height?: number }} series
 */
export function barChart(element, { labels, values, max = 100, suffix = "", height }) {
  return draw(element, (t) => ({
    data: [{
      type: "bar", orientation: "h", x: values, y: labels,
      marker: { color: t.primary, cornerradius: 4 },
      text: values.map((value) => number(value, 0) + suffix), textposition: "outside", cliponaxis: false,
      textfont: { color: t.ink, size: 13, family: t.font },
      hovertemplate: `<b>%{x:.1f}${suffix}</b><br>%{y}<extra></extra>`,
    }],
    layout: baseLayout(t, {
      height: height || 64 + labels.length * 38,
      bargap: 0.42,
      margin: { l: 8, r: 36, t: 4, b: 8 },
      xaxis: { range: [0, max * 1.04], showline: false, ticks: "", showgrid: true, gridcolor: t.grid, tickfont: { color: t.ink3, size: 11 } },
      yaxis: { autorange: "reversed", showgrid: false, ticks: "outside", ticklen: 10, tickcolor: "rgba(0,0,0,0)", tickfont: { color: t.ink2, size: 13 } },
    }),
  }));
}

/**
 * SHAP contributions: right raises the market fit, left lowers it.
 * @param {HTMLElement} element
 * @param {Driver[]} drivers
 */
export function shapChart(element, drivers) {
  const items = [...drivers].reverse();
  return draw(element, (t) => ({
    data: [{
      type: "bar", orientation: "h",
      x: items.map((item) => item.shap), y: items.map((item) => wrapLabel(item.label, labelWidth(element))),
      marker: { color: items.map((item) => (item.shap >= 0 ? t.series1 : t.series2)), cornerradius: 4 },
      customdata: items.map((item) => [item.value, item.label]),
      hovertemplate: "<b>%{x:+.3f}</b> log-odds<br>%{customdata[1]}<br>Value: %{customdata[0]:,.2f}<extra></extra>",
    }],
    layout: baseLayout(t, {
      height: 64 + items.length * (labelWidth(element) < 30 ? 52 : 40),
      bargap: 0.42,
      margin: { l: 8, r: 16, t: 4, b: 8 },
      xaxis: { zeroline: true, zerolinecolor: t.axis, zerolinewidth: 1, showline: false, ticks: "", showgrid: true, gridcolor: t.grid, title: { text: "Effect on the market-fit log-odds", font: { size: 12, color: t.ink3 } } },
      yaxis: { showgrid: false, ticks: "outside", ticklen: 10, tickcolor: "rgba(0,0,0,0)", tickfont: { color: t.ink2, size: 13 } },
    }),
  }));
}

/**
 * A shaded band over the years beyond the forecasts, held at their last value.
 * @param {Tokens} t
 * @param {number[]} years
 * @param {boolean[]} flags true for the held years
 */
function extrapolatedShape(t, years, flags) {
  const held = years.filter((_, i) => flags[i]);
  if (!held.length) return { shapes: [], annotations: [] };
  return {
    shapes: [{
      type: "rect", xref: "x", yref: "paper", x0: held[0] - 0.5, x1: held[held.length - 1] + 0.5, y0: 0, y1: 1,
      fillcolor: t.muted, opacity: 0.45, line: { width: 0 }, layer: "below",
    }],
    annotations: [{
      x: held[0] - 0.5, y: 1, xref: "x", yref: "paper", xanchor: "left", yanchor: "top", xshift: 8, showarrow: false,
      text: "BEYOND THE FORECAST", font: { size: 10.5, color: t.ink3, family: t.font },
    }],
  };
}

/**
 * Yearly operating cost with its 80 % price range, and revenue.
 * @param {HTMLElement} element
 * @param {Outlook} outlook
 */
export function costChart(element, outlook) {
  return draw(element, (t) => {
    const years = outlook.year;
    const fixed = (/** @type {number} */ i) => outlook.staff_cost_eur[i] + outlook.other_cost_eur[i] + outlook.network_cost_eur[i];
    const low = years.map((_, i) => (outlook.electricity_cost_low_eur[i] + fixed(i)) / 1e6);
    const high = years.map((_, i) => (outlook.electricity_cost_high_eur[i] + fixed(i)) / 1e6);
    const extra = extrapolatedShape(t, years, outlook.extrapolated);
    return {
      data: [
        {
          x: [...years, ...[...years].reverse()], y: [...high, ...[...low].reverse()], type: "scatter", mode: "lines",
          fill: "toself", fillcolor: rgba(t.series2, 0.18), line: { width: 0 }, hoverinfo: "skip", name: "80 % price range",
        },
        {
          x: years, y: outlook.operating_cost_eur.map((v) => v / 1e6), type: "scatter", mode: "lines+markers", name: "Operating cost",
          line: { color: t.series2, width: 2.5 }, marker: { size: 7, color: t.series2 },
          customdata: years.map((_, i) => [low[i], high[i]]),
          hovertemplate: "<b>%{y:,.1f} M EUR</b> operating cost<br>80 %: %{customdata[0]:,.1f}–%{customdata[1]:,.1f}<extra>%{x}</extra>",
        },
        {
          x: years, y: outlook.revenue_eur.map((v) => v / 1e6), type: "scatter", mode: "lines+markers", name: "Revenue",
          line: { color: t.series1, width: 2.5 }, marker: { size: 7, color: t.series1, symbol: "diamond" },
          hovertemplate: "<b>%{y:,.1f} M EUR</b> revenue<extra>%{x}</extra>",
        },
      ],
      layout: baseLayout(t, {
        height: 340,
        hovermode: "x unified",
        xaxis: { dtick: years.length > 12 ? 4 : 2, tickformat: "d", tickangle: 0 },
        yaxis: { rangemode: "tozero", title: { text: "Million EUR per year", font: { size: 12, color: t.ink3 }, standoff: 8 } },
        ...extra,
      }),
    };
  });
}

/**
 * Yearly carbon footprint (after renewable purchases) and indirect emissions.
 * @param {HTMLElement} element
 * @param {Outlook} outlook
 */
export function emissionsChart(element, outlook) {
  return draw(element, (t) => {
    const years = outlook.year;
    const extra = extrapolatedShape(t, years, outlook.extrapolated);
    return {
      data: [
        {
          x: [...years, ...[...years].reverse()],
          y: [...outlook.carbon_footprint_high_t, ...[...outlook.carbon_footprint_low_t].reverse()],
          type: "scatter", mode: "lines", fill: "toself", fillcolor: rgba(t.series2, 0.18), line: { width: 0 },
          hoverinfo: "skip", name: "80 % range",
        },
        {
          x: years, y: outlook.carbon_footprint_t, type: "scatter", mode: "lines+markers", name: "Carbon footprint",
          line: { color: t.series2, width: 2.5 }, marker: { size: 7, color: t.series2 },
          hovertemplate: "<b>%{y:,.0f} t CO2-eq</b> carbon footprint<extra>%{x}</extra>",
        },
        {
          x: years, y: outlook.indirect_emissions_t, type: "scatter", mode: "lines+markers", name: "Indirect emissions",
          line: { color: t.series1, width: 2.5 }, marker: { size: 7, color: t.series1, symbol: "diamond" },
          hovertemplate: "<b>%{y:,.0f} t CO2-eq</b> indirect emissions<extra>%{x}</extra>",
        },
      ],
      layout: baseLayout(t, {
        height: 340,
        hovermode: "x unified",
        xaxis: { dtick: years.length > 12 ? 4 : 2, tickformat: "d", tickangle: 0 },
        yaxis: { rangemode: "tozero", tickformat: ",", title: { text: "t CO2-eq per year", font: { size: 12, color: t.ink3 }, standoff: 8 } },
        ...extra,
      }),
    };
  });
}

/**
 * Backtest error of every candidate method; the selected one in the brand color.
 * @param {HTMLElement} element
 * @param {Accuracy[]} accuracy
 */
export function accuracyChart(element, accuracy) {
  const items = [...accuracy].sort((a, b) => b.mape_pct - a.mape_pct);
  return draw(element, (t) => ({
    data: [{
      type: "bar", orientation: "h", x: items.map((item) => item.mape_pct), y: items.map((item) => item.method.replace("_", " ")),
      marker: { color: items.map((item) => (item.selected ? t.primary : t.muted)), cornerradius: 4 },
      text: items.map((item) => `${number(item.mape_pct, 2)} %${item.selected ? "  SELECTED" : ""}`),
      textposition: "outside", cliponaxis: false, textfont: { color: t.ink, size: 12.5, family: t.font },
      hovertemplate: "<b>%{x:.2f} %</b> MAPE<br>%{y}<extra></extra>",
    }],
    layout: baseLayout(t, {
      height: 60 + items.length * 44,
      bargap: 0.4,
      margin: { l: 8, r: 16, t: 4, b: 8 },
      xaxis: { range: [0, Math.max(...items.map((item) => item.mape_pct)) * 1.65], showline: false, ticks: "", showgrid: true, gridcolor: t.grid, title: { text: "Backtest MAPE (%)", font: { size: 12, color: t.ink3 } } },
      yaxis: { showgrid: false, tickfont: { color: t.ink2, size: 13 } },
    }),
  }));
}

/**
 * A compact history-and-forecast line for the overview cards.
 * @param {HTMLElement} element
 * @param {{ history: Observed, forecast: Forecast }} series
 */
export function sparkline(element, { history, forecast }) {
  return draw(
    element,
    (t) => {
      const lastX = history.x[history.x.length - 1];
      const lastY = history.y[history.y.length - 1];
      const x = [lastX, ...forecast.x];
      return {
        data: [
          {
            x: [...x, ...[...x].reverse()], y: [lastY, ...forecast.upper_80, ...[...forecast.lower_80].reverse(), lastY],
            type: "scatter", mode: "lines", fill: "toself", fillcolor: rgba(t.primary, 0.16), line: { width: 0 }, hoverinfo: "skip",
          },
          { x: history.x, y: history.y, type: "scatter", mode: "lines", line: { color: t.ink, width: 1.8 }, hoverinfo: "skip" },
          { x, y: [lastY, ...forecast.value], type: "scatter", mode: "lines", line: { color: t.primary, width: 2.2, dash: "dash" }, hoverinfo: "skip" },
        ],
        layout: {
          ...baseLayout(t),
          height: 96,
          margin: { l: 0, r: 0, t: 6, b: 6 },
          xaxis: { visible: false, fixedrange: true },
          yaxis: { visible: false, fixedrange: true },
        },
      };
    },
    { staticPlot: true },
  );
}
