// Line icons drawn on a 24 px grid with a 1.75 px stroke, so they share one
// visual weight (similarity) with the outlined logo.

/** @type {Record<string, string>} */
const paths = {
  energy: '<path d="M13 2.5 5.5 13.5h6l-1 8 8-11.5h-6l.5-7.5Z"/>',
  connectivity: '<path d="M5 12.5a10 10 0 0 1 14 0"/><path d="M8 15.5a5.6 5.6 0 0 1 8 0"/><path d="M2 9.3a14.2 14.2 0 0 1 20 0"/><circle cx="12" cy="19" r="1.4"/>',
  water: '<path d="M12 3c3.6 4.4 6 7.8 6 10.8a6 6 0 0 1-12 0C6 10.8 8.4 7.4 12 3Z"/><path d="M9.5 14.5a2.6 2.6 0 0 0 2.6 2.6"/>',
  climate: '<path d="M10 4.5a2.5 2.5 0 0 1 5 0v9.3a4.5 4.5 0 1 1-5 0Z"/><path d="M12.5 10v6"/><path d="M18.5 6h2.5M18.5 9.5h2"/>',
  land: '<path d="m3 7 6-2.5 6 2.5 6-2.5v12.5L15 19.5 9 17l-6 2.5Z"/><path d="M9 4.5V17M15 7v12.5"/>',
  risk: '<path d="M12 3 4.5 6v5.5c0 4.6 3.1 8.2 7.5 9.5 4.4-1.3 7.5-4.9 7.5-9.5V6Z"/><path d="M12 8.5v4.5"/><circle cx="12" cy="16" r=".6"/>',
  socioeconomic: '<circle cx="9" cy="8" r="3.2"/><path d="M3 19.5c.6-3.4 3-5.5 6-5.5s5.4 2.1 6 5.5"/><path d="M16 5.3a3.2 3.2 0 0 1 0 5.4M17.6 14.4c1.8.7 3 2.5 3.4 5.1"/>',
  environmental: '<path d="M5 19c0-8 5-13.5 15-14-.4 9.5-6 14.5-13 14"/><path d="M5 19c3-4.5 6-7 9.5-8.5"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 5 5"/>',
  arrow: '<path d="M4.5 12h14.5"/><path d="m13.5 6.5 5.5 5.5-5.5 5.5"/>',
  chevron: '<path d="m6 9 6 6 6-6"/>',
  reset: '<path d="M4 12a8 8 0 1 0 2.4-5.7"/><path d="M4 4.5v4h4"/>',
  pin: '<path d="M12 21s-6.5-6.2-6.5-11.2a6.5 6.5 0 0 1 13 0C18.5 14.8 12 21 12 21Z"/><circle cx="12" cy="9.8" r="2.3"/>',
  server: '<rect x="4" y="3.5" width="16" height="7" rx="1.6"/><rect x="4" y="13.5" width="16" height="7" rx="1.6"/><path d="M8 7h.01M8 17h.01M12 7h5M12 17h5"/>',
};

/**
 * Inline SVG markup of an icon (decorative: hidden from assistive technology).
 * @param {string} name
 * @param {string} [className]
 */
export function icon(name, className = "") {
  return `<svg class="${className}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name] || ""}</svg>`;
}
