// Number formatting shared by every page (English locale, thin and consistent).

/** @type {Map<number, Intl.NumberFormat>} */
const cache = new Map();

/** @param {number} digits */
function formatter(digits) {
  if (!cache.has(digits)) {
    cache.set(digits, new Intl.NumberFormat("en-GB", { minimumFractionDigits: digits, maximumFractionDigits: digits }));
  }
  return /** @type {Intl.NumberFormat} */ (cache.get(digits));
}

/**
 * A number with thousands separators, or an en dash when it is missing.
 * @param {number | null | undefined} value
 * @param {number} [digits]
 */
export function number(value, digits = 0) {
  if (value === null || value === undefined || Number.isNaN(value)) return "–";
  return formatter(digits).format(value);
}

/**
 * A number followed by its unit.
 * @param {number | null | undefined} value
 * @param {number} digits
 * @param {string} [unit]
 */
export function withUnit(value, digits, unit) {
  const text = number(value, digits);
  return text === "–" || !unit ? text : `${text} ${unit}`;
}

/**
 * Euros in millions, or thousands below one million.
 * @param {number | null | undefined} value
 */
export function money(value) {
  if (value === null || value === undefined || Number.isNaN(value)) return "–";
  const absolute = Math.abs(value);
  if (absolute >= 1e9) return `${number(value / 1e9, 2)} bn EUR`;
  if (absolute >= 1e8) return `${number(value / 1e6, 0)} M EUR`;
  if (absolute >= 1e6) return `${number(value / 1e6, 1)} M EUR`;
  return `${number(value / 1e3, 0)} k EUR`;
}

/**
 * Energy from MWh to the most readable unit.
 * @param {number | null | undefined} mwh
 */
export function energy(mwh) {
  if (mwh === null || mwh === undefined) return "–";
  if (Math.abs(mwh) >= 1e6) return `${number(mwh / 1e6, 2)} TWh`;
  if (Math.abs(mwh) >= 1e3) return `${number(mwh / 1e3, 1)} GWh`;
  return `${number(mwh, 0)} MWh`;
}

/**
 * Signed percentage change between two values.
 * @param {number | null | undefined} from
 * @param {number | null | undefined} to
 * @param {number} [digits]
 */
export function change(from, to, digits = 1) {
  if (!from || to === null || to === undefined) return "–";
  const value = (100 * (to - from)) / from;
  return `${value > 0 ? "+" : value < 0 ? "−" : "±"}${number(Math.abs(value), digits)} %`;
}

/**
 * The ordinal of an integer: 1st, 2nd, 3rd, 4th...
 * @param {number} value
 */
export function ordinal(value) {
  const tens = value % 100;
  if (tens >= 11 && tens <= 13) return `${number(value)}th`;
  /** @type {Record<number, string>} */
  const suffixes = { 1: "st", 2: "nd", 3: "rd" };
  return `${number(value)}${suffixes[value % 10] || "th"}`;
}

/**
 * Capitalise the first letter.
 * @param {string} text
 */
export function capitalise(text) {
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : text;
}
