// Overview: what RackCast does, the viability map, the best municipalities
// and the outlook for the next ten years.

import { get } from "../api.js";
import { sparkline } from "../charts.js";
import { $, escape, setHTML, viewToken } from "../dom.js";
import { change, number } from "../format.js";
import { icon } from "../icons.js";
import { choropleth } from "../map.js";

const COOLING = ["air", "adiabatic", "evaporative", "immersion"];

// The hero illustration: the RackCast mark enlarged, its bars extended
// into dashed forecasts.
function heroVisual() {
  const bars = [
    { y: 202, width: 150, delay: 250 },
    { y: 262, width: 105, delay: 350 },
    { y: 322, width: 75, delay: 450 },
  ];
  return `<svg viewBox="0 0 540 470" role="img" aria-label="The RackCast mark: server racks whose bars extend into forecasts">
    <path class="rack-band" d="M300 150 L530 70 L530 250 Z"/>
    <path class="rack-frame" d="M330 60H105a30 30 0 0 0-30 30v300a30 30 0 0 0 30 30h225"/>
    <rect class="rack-bar rack-bar--accent rack-delay-100" x="120" y="135" width="165" height="45" rx="15"/>
    <rect class="rack-bar rack-bar--accent rack-delay-500" x="307" y="135" width="38" height="45" rx="11"/>
    <rect class="rack-bar rack-bar--accent rack-delay-600" x="367" y="135" width="30" height="45" rx="11"/>
    <circle class="rack-dot rack-delay-750" cx="439" cy="157.5" r="26"/>
    ${bars.map((bar) => `<rect class="rack-bar rack-delay-${bar.delay}" x="120" y="${bar.y}" width="${bar.width}" height="38" rx="11"/>`).join("")}
    ${bars.map((bar, i) => `<path class="rack-forecast" d="M${120 + bar.width + 22} ${bar.y + 19}H${470 - i * 40}"/>`).join("")}
    <path class="rack-forecast" d="M470 157.5 L530 110"/>
    <path class="rack-forecast" d="M470 157.5 L530 205"/>
  </svg>`;
}

/**
 * A key figure: its value, label and an optional note.
 * @param {string} value
 * @param {string} label
 * @param {string} [note]
 */
function figureCard(value, label, note = "") {
  return `<div class="card stat stat-card reveal">
    <span class="stat-value">${value}</span>
    <span class="stat-label">${label}</span>
    ${note ? `<span class="stat-note">${note}</span>` : ""}
  </div>`;
}

/**
 * A forecast headline with its sparkline (drawn into ``#spark-<index>``).
 * @param {Headline} item
 * @param {number} index
 */
function forecastCard(item, index) {
  const value = number(item.last_forecast.value, item.digits);
  return `<a class="card forecast-card reveal" href="#/forecasts?variable=${item.variable}${item.variable === "co2_intensity_t_per_mwh" ? "&scope=PEN" : ""}">
    <div class="card-head">
      <div>
        <h3 class="card-title">${escape(item.label)}</h3>
        <p class="caption">${escape(item.scope_name)} &middot; ${item.last_forecast.year} forecast</p>
      </div>
      ${icon("arrow")}
    </div>
    <div class="stat">
      <span class="stat-value">${value}<small>${escape(item.unit)}</small></span>
      <span class="delta">${change(item.last_observed.value, item.last_forecast.value)} vs ${item.last_observed.year}</span>
    </div>
    <div class="sparkline" id="spark-${index}" aria-hidden="true"></div>
    <p class="caption">95 % interval: ${number(item.last_forecast.lower_95, item.digits)}–${number(item.last_forecast.upper_95, item.digits)} ${escape(item.unit)}</p>
  </a>`;
}

/**
 * One municipality of the top 10, linked to its profile.
 * @param {RankedMunicipality} item
 */
function rankItem(item) {
  return `<li><a class="rank-item" href="#/explore/${item.code}">
    <span class="rank-number">${String(item.rank).padStart(2, "0")}</span>
    <span class="rank-name"><strong>${escape(item.name)}</strong><span>${escape(item.province)}${item.data_centers ? ` &middot; ${item.data_centers} data center${item.data_centers > 1 ? "s" : ""} today` : ""}</span></span>
    <span class="meter"><meter min="0" max="100" value="${item.score}" aria-label="Viability score out of 100">${number(item.score, 1)}</meter><span>${number(item.score, 1)}</span></span>
  </a></li>`;
}

/**
 * One domain of the viability score and its weight.
 * @param {Domain} domain
 */
function domainCard(domain) {
  return `<article class="card domain-card reveal">
    <div class="card-head"><span class="domain-icon">${icon(domain.key)}</span><span class="pill">${domain.weight} % weight</span></div>
    <h3 class="h3">${escape(domain.label)}</h3>
    <p>${escape(domain.description)}</p>
  </article>`;
}

/**
 * Draw the overview page.
 * @param {HTMLElement} root
 */
export async function render(root) {
  const current = viewToken(root);
  const data = await get("/api/overview");
  if (!current()) return;
  const f = data.figures;
  setHTML(root, `
  <section class="hero" aria-labelledby="hero-title">
    <div class="container">
      <div class="hero-grid">
        <div class="hero-copy">
          <p class="eyebrow">Forecast your footprint</p>
          <h1 class="display" id="hero-title">Find where Spain&rsquo;s next <em>data center</em> belongs.</h1>
          <p class="hero-meta"><span>${number(f.municipalities)} municipalities</span><i aria-hidden="true"></i><span>Forecasts to ${data.headlines[0].last_forecast.year}</span></p>
          <p class="lead">RackCast scores every Spanish municipality on energy, connectivity, water, climate, land, natural risk, socioeconomics and the environment, then simulates what your data center would mean for each of them over its whole life.</p>
          <div class="hero-box" role="group" aria-label="Today at a glance">
            <div><strong>${escape(data.best.name)}</strong><span>Most viable today &middot; ${number(data.best.score, 1)}/100</span></div>
            <div><strong>${number(f.feasible_default)}</strong><span>Sites that fit 20 MW IT</span></div>
            <div><strong>${number(f.data_centers)}</strong><span>Data centers in Spain today</span></div>
          </div>
          <div class="actions">
            <a class="btn btn-primary" href="#/simulator">Run a simulation ${icon("arrow")}</a>
            <a class="btn btn-outline" href="#/explore">Explore municipalities</a>
          </div>
        </div>
        <div class="hero-visual">${heroVisual()}</div>
      </div>
      <form class="configurator" id="configurator" aria-label="Size your data center">
        <div class="configurator-title"><strong>Size your data center</strong><span>All ${number(f.municipalities)} municipalities re-ranked in a tenth of a second.</span></div>
        <label class="field"><span class="field-label">IT power</span>
          <span class="input-unit"><input class="input" name="it_power_mw" type="number" min="0.5" max="1000" step="0.5" value="20" required><span>MW</span></span></label>
        <label class="field"><span class="field-label">Cooling</span>
          <select class="select" name="cooling_type">${COOLING.map((kind) => `<option value="${kind}" ${kind === "adiabatic" ? "selected" : ""}>${kind.charAt(0).toUpperCase() + kind.slice(1)}</option>`).join("")}</select></label>
        <label class="field"><span class="field-label">Renewable energy</span>
          <span class="input-unit"><input class="input" name="renewable_required_pct" type="number" min="0" max="100" step="5" value="50" required><span>%</span></span></label>
        <button class="btn btn-primary" type="submit">Simulate ${icon("arrow")}</button>
      </form>
    </div>
  </section>

  <section class="section section--alt after-configurator" aria-labelledby="figures-title">
    <div class="container">
      <div class="section-head section-head--center">
        <p class="eyebrow">RackCast in numbers</p>
        <h2 class="h2" id="figures-title">Open data, turned into a <em>siting decision</em></h2>
        <p class="lead">Public sources on the grid, water, climate, land, hazards, people and the environment, cleaned, validated and joined in one Data Warehouse.</p>
      </div>
      <div class="figure-grid">
        ${figureCard(number(f.municipalities), "Municipalities scored", "Every municipality in Spain")}
        ${figureCard(number(f.pipelines), "Open-data pipelines", "Downloaded, cleaned and validated")}
        ${figureCard(number(f.indicators), "Territorial indicators", "In eight domains")}
        ${figureCard(number(f.municipalities_with_data_centers), "Municipalities with a data center", `${number(f.data_centers)} facilities today (PeeringDB)`)}
        ${figureCard(number(f.feasible_default), "Sites that fit 20 MW IT", "Grid, water and latency checks")}
        ${figureCard(number(f.forecasts), "Ten-year forecasts", "Demand, price, emissions, population")}
      </div>
    </div>
  </section>

  <section class="section" aria-labelledby="map-title">
    <div class="container">
      <div class="section-head">
        <p class="eyebrow">Viability map</p>
        <h2 class="h2" id="map-title">Where a data center fits <em>today</em></h2>
        <p class="lead">Seventy per cent suitability, scored indicator by indicator, and thirty per cent market fit, learned from the municipalities that already host one.</p>
      </div>
      <div class="split">
        <div class="card reveal">
          <div class="card-head">
            <div><h3 class="card-title">Viability score of every municipality</h3><p class="caption">Click a municipality to open its profile. The Canary Islands are shown in the inset.</p></div>
          </div>
          <div class="map" id="overview-map" role="img" aria-label="Map of the viability score of every Spanish municipality"></div>
          <div class="legend"><span class="legend-ramp">Lower<i></i>Higher viability</span></div>
        </div>
        <div class="card reveal">
          <div class="card-head">
            <div><h3 class="card-title">The ten most viable municipalities</h3><p class="caption">Viability score out of 100</p></div>
          </div>
          <ol class="rank-list">${data.top.map(rankItem).join("")}</ol>
          <a class="btn btn-outline btn-block" href="#/explore">Explore every municipality ${icon("arrow")}</a>
        </div>
      </div>
    </div>
  </section>

  <section class="section section--alt" aria-labelledby="outlook-title">
    <div class="container">
      <div class="section-head section-head--split">
        <div class="stack">
          <p class="eyebrow">Outlook to ${data.headlines[0].last_forecast.year}</p>
          <h2 class="h2" id="outlook-title">The next <em>ten years</em></h2>
        </div>
        <a class="btn btn-outline" href="#/forecasts">All forecasts ${icon("arrow")}</a>
      </div>
      <div class="grid grid-4">${data.headlines.map(forecastCard).join("")}</div>
    </div>
  </section>

  <section class="section" aria-labelledby="domains-title">
    <div class="container">
      <div class="section-head section-head--center">
        <p class="eyebrow">Methodology</p>
        <h2 class="h2" id="domains-title">Eight domains, <em>one score</em></h2>
        <p class="lead">Viability = ${Math.round(data.blend.suitability * 100)} % suitability + ${Math.round(data.blend.market_fit * 100)} % market fit. Suitability weighs eight domains; you can re-weigh them in the simulator.</p>
      </div>
      <div class="grid grid-4">${data.domains.map(domainCard).join("")}</div>
    </div>
  </section>

  <section class="cta-band" data-theme-invert aria-labelledby="cta-title">
    <div class="container">
      <p class="eyebrow">Scenario simulator</p>
      <h2 class="h2" id="cta-title">Size it. Place it. <em>Forecast it.</em></h2>
      <p class="lead">Describe your data center and see where it fits, what it takes from the territory and what it costs over its whole life.</p>
      <a class="btn btn-primary" href="#/simulator">Open the simulator ${icon("arrow")}</a>
    </div>
  </section>`);

  $("#configurator", root).addEventListener("submit", (event) => {
    event.preventDefault();
    const form = new FormData(/** @type {HTMLFormElement} */ (event.currentTarget));
    const query = new URLSearchParams(/** @type {[string, string][]} */ ([...form.entries()])).toString();
    location.hash = `#/simulator?${query}`;
  });

  /** @type {Headline[]} */ (data.headlines).forEach((item, index) => sparkline($(`#spark-${index}`, root), item));
  // The map draws when it scrolls into view; the page does not wait for it.
  /** @type {Municipality[]} */
  const index = await get("/api/municipalities");
  if (!current()) return;
  choropleth($("#overview-map", root), {
    codes: index.map((item) => item.code),
    values: index.map((item) => item.score),
    highlight: data.best.code,
    onSelect: (code) => {
      location.hash = `#/explore/${code}`;
    },
  });
}
