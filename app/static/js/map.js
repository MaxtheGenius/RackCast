// Choropleth maps of the 8,132 municipalities (WebGL, no map tiles needed:
// the municipalities themselves draw Spain on the card's background).

import { get } from "./api.js";
import { chartFailed, draw } from "./charts.js";
import { currentTheme } from "./theme.js";

/** @type {Promise<any> | null} */
let boundaries = null;

/**
 * The municipal boundaries (GeoJSON), downloaded once per session.
 * @returns {Promise<any>}
 */
export function loadBoundaries() {
  boundaries ??= fetch("/api/geo/municipalities").then((response) => {
    if (!response.ok) throw new Error("The municipal boundaries could not be loaded.");
    return response.json();
  });
  return boundaries;
}

/** @type {Map<string, Municipality> | null} */
let names = null;

/**
 * Municipality names by code, for the map read-outs.
 * @returns {Promise<Map<string, Municipality>>}
 */
export async function municipalityNames() {
  if (!names) {
    /** @type {Municipality[]} */
    const index = await get("/api/municipalities");
    names = new Map(index.map((item) => [item.code, item]));
  }
  return names;
}

// Peninsula, Balearic Islands, Ceuta, Melilla and the Canary inset.
const BOUNDS = { west: -13.3, east: 4.6, south: 34.0, north: 44.0 };

/** @param {number} lat */
function mercatorY(lat) {
  const radians = (lat * Math.PI) / 180;
  return Math.log(Math.tan(Math.PI / 4 + radians / 2));
}

/**
 * Center and zoom that fit Spain in a box of ``width`` × ``height`` pixels.
 * @param {number} width
 * @param {number} height
 */
export function fitSpain(width, height) {
  const lonZoom = Math.log2((width * 360) / (512 * (BOUNDS.east - BOUNDS.west)));
  const latZoom = Math.log2((height * 2 * Math.PI) / (512 * (mercatorY(BOUNDS.north) - mercatorY(BOUNDS.south))));
  const yMid = (mercatorY(BOUNDS.north) + mercatorY(BOUNDS.south)) / 2;
  const lat = (2 * Math.atan(Math.exp(yMid)) - Math.PI / 2) * (180 / Math.PI);
  return { center: { lon: (BOUNDS.west + BOUNDS.east) / 2, lat }, zoom: Math.min(lonZoom, latZoom) - 0.08 };
}

/**
 * Center of the bounding box of a municipality, for its marker.
 * @param {any} geo the boundaries (GeoJSON feature collection of multipolygons)
 * @param {string} code
 */
function centerOf(geo, code) {
  const feature = geo.features.find((/** @type {{ id: string }} */ item) => item.id === code);
  if (!feature) return null;
  let west = Infinity;
  let east = -Infinity;
  let south = Infinity;
  let north = -Infinity;
  for (const polygon of feature.geometry.coordinates) {
    for (const [lon, lat] of polygon[0]) {
      west = Math.min(west, lon);
      east = Math.max(east, lon);
      south = Math.min(south, lat);
      north = Math.max(north, lat);
    }
  }
  return { lon: (west + east) / 2, lat: (south + north) / 2 };
}

// One style object per theme, reused on every draw. Plotly compares the new
// style with the one it holds as JSON, and MapLibre adds fields to the style it
// is given: a fresh object would never compare equal, and Plotly would reload
// the style on every update (which MapLibre reports as "Map error").
/** @type {Map<string, object>} */
const styles = new Map();

/**
 * The background-only map style of the current theme (no tiles).
 * @param {string} background
 */
function mapStyle(background) {
  const key = `${currentTheme()}:${background}`;
  if (!styles.has(key)) {
    styles.set(key, {
      id: `rackcast-${currentTheme()}`,
      version: 8,
      sources: {},
      layers: [{ id: "background", type: "background", paint: { "background-color": background } }],
    });
  }
  return styles.get(key);
}

/**
 * The sequential color ramp of the viability scores.
 * @param {Tokens} t
 */
function ramp(t) {
  return [[0, t.mapLow], [0.5, t.mapMid], [1, t.mapHigh]];
}

/**
 * The ``q`` quantile of the values that are not missing.
 * @param {(number | null | undefined)[]} values
 * @param {number} q
 */
function quantile(values, q) {
  const sorted = /** @type {number[]} */ (values.filter((value) => value !== null && value !== undefined)).sort((a, b) => a - b);
  if (!sorted.length) return 0;
  return sorted[Math.min(sorted.length - 1, Math.max(0, Math.round(q * (sorted.length - 1))))];
}

/**
 * Resolve when ``element`` is near the viewport (maps below the fold wait).
 * @param {HTMLElement} element
 * @returns {Promise<void>}
 */
function whenVisible(element) {
  if (element.dataset.seen || !("IntersectionObserver" in window)) return Promise.resolve();
  return new Promise((/** @type {() => void} */ resolve) => {
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          observer.disconnect();
          element.dataset.seen = "true";
          resolve();
        }
      },
      { rootMargin: "300px 0px" },
    );
    observer.observe(element);
  });
}

/**
 * Draw a choropleth.
 *
 * @param {HTMLElement} element
 * @param {object} options
 * @param {string[]} options.codes      municipalities with a value
 * @param {number[]} options.values     their values (0-100 scores)
 * @param {string[]} [options.muted]    municipalities drawn in a neutral color (failed checks)
 * @param {string}   [options.highlight] municipality outlined
 * @param {string}   [options.label]    name of the value in the read-out
 * @param {(code: string) => void} [options.onSelect] called with the code of a clicked municipality
 * @returns {Promise<{ zmin: number, zmax: number } | null>} the color range, or null when not drawn
 */
export async function choropleth(element, { codes, values, muted = [], highlight, label = "Viability", onSelect }) {
  if (!element.querySelector(".main-svg")) element.classList.add("skeleton");
  await whenVisible(element);
  if (!element.isConnected) return null;
  let geo;
  let index;
  try {
    [geo, index] = await Promise.all([loadBoundaries(), municipalityNames()]);
  } catch (error) {
    chartFailed(element, error);
    return null;
  }
  element.classList.remove("skeleton");
  /** @type {[number, number][]} */
  const frame = geo.rackcast?.canary_frame || [];
  const zmin = quantile(values, 0.02);
  const zmax = quantile(values, 0.98);
  const marker = highlight ? centerOf(geo, highlight) : null;
  /** Name and province of a municipality, for the read-out. @param {string} code */
  const describe = (code) => {
    const item = index.get(code);
    return item ? [item.name, item.province] : [code, ""];
  };

  await draw(element, (t) => {
    const fit = fitSpain(element.clientWidth || 800, element.clientHeight || 560);
    /** @type {Record<string, any>[]} */
    const data = [];
    if (muted.length) {
      data.push({
        type: "choroplethmap", geojson: geo, featureidkey: "properties.municipality_code",
        locations: muted, z: muted.map(() => 0),
        colorscale: [[0, t.mapOff], [1, t.mapOff]], showscale: false,
        marker: { line: { color: t.mapLine, width: 0.25 } },
        customdata: muted.map(describe),
        hovertemplate: "<b>%{customdata[0]}</b><br>%{customdata[1]}<br>Does not pass the checks<extra></extra>",
      });
    }
    data.push({
      type: "choroplethmap", geojson: geo, featureidkey: "properties.municipality_code",
      locations: codes, z: values, zmin, zmax, colorscale: ramp(t), showscale: false,
      marker: { line: { color: t.mapLine, width: 0.25 } },
      customdata: codes.map(describe),
      hovertemplate: `<b>%{customdata[0]}</b><br>%{customdata[1]}<br>${label} %{z:.1f}<extra></extra>`,
    });
    if (highlight) {
      data.push({
        type: "choroplethmap", geojson: geo, featureidkey: "properties.municipality_code",
        locations: [highlight], z: [1], colorscale: [[0, "rgba(0,0,0,0)"], [1, "rgba(0,0,0,0)"]], showscale: false,
        marker: { line: { color: t.ink, width: 2.5 } }, hoverinfo: "skip",
      });
    }
    if (marker) {
      // A ring marks the highlighted municipality even when it is tiny on the map.
      const [name, province] = describe(/** @type {string} */ (highlight));
      data.push({
        type: "scattermap", mode: "markers", lon: [marker.lon], lat: [marker.lat],
        marker: { size: 22, color: t.ink, opacity: 0.25 }, hoverinfo: "skip",
      });
      data.push({
        type: "scattermap", mode: "markers", lon: [marker.lon], lat: [marker.lat],
        marker: { size: 11, color: t.accentInk }, customdata: [[name, province]],
        hovertemplate: "<b>%{customdata[0]}</b><br>%{customdata[1]}<extra></extra>",
      });
    }
    if (frame.length) {
      data.push({
        type: "scattermap", mode: "lines", lon: frame.map((p) => p[0]), lat: frame.map((p) => p[1]),
        line: { color: t.axis, width: 1 }, hoverinfo: "skip",
      });
    }
    return {
      data,
      layout: {
        paper_bgcolor: "rgba(0,0,0,0)",
        margin: { l: 0, r: 0, t: 0, b: 0 },
        showlegend: false,
        dragmode: "pan",
        hoverlabel: { bgcolor: t.surface, bordercolor: t.lineStrong, font: { family: t.font, color: t.ink, size: 13 } },
        map: {
          style: mapStyle(t.surface),
          center: fit.center,
          zoom: fit.zoom,
        },
      },
    };
  }, {}, { redrawOnTheme: true, afterRender: bindClicks, maps: true });
  return { zmin, zmax };

  /**
   * Open the municipality that is clicked (once per drawn map).
   * @param {any} target the chart element, with Plotly's event methods
   */
  function bindClicks(target) {
    if (!onSelect || target.dataset.bound) return;
    target.dataset.bound = "true";
    target.on("plotly_click", (/** @type {{ points?: { location?: string, lon?: number }[] }} */ event) => {
      const point = event.points && event.points[0];
      // The marker of the highlighted municipality lies over its shape: a click on it opens that municipality.
      const code = point && (point.location || (point.lon !== undefined ? highlight : undefined));
      if (code) onSelect(code);
    });
  }
}
