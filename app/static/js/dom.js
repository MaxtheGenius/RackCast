// Small DOM helpers.

/** @type {Record<string, string>} */
const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

/**
 * Escape text for safe use inside HTML templates.
 * @param {unknown} value
 */
export function escape(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => ESCAPES[character]);
}

/**
 * Put ``markup`` inside ``element``. The page templates are indented like the
 * code, which leaves blank lines and trailing spaces in the page; they are
 * dropped first (the browser collapses that whitespace anyway), so the
 * rendered HTML is as clean as hand-written HTML.
 * @param {Element} element
 * @param {string} markup
 */
export function setHTML(element, markup) {
  element.innerHTML = String(markup).replace(/[ \t]+$/gm, "").replace(/\n{2,}/g, "\n");
}

/**
 * The first element matching ``selector`` inside ``root``. The page templates
 * guarantee that it exists; optional elements use ``querySelector`` instead.
 * @template {HTMLElement} [T=HTMLElement]
 * @param {string} selector
 * @param {ParentNode} [root]
 * @returns {T}
 */
export function $(selector, root = document) {
  return /** @type {T} */ (root.querySelector(selector));
}

/**
 * Every element matching ``selector`` inside ``root``.
 * @template {HTMLElement} [T=HTMLElement]
 * @param {string} selector
 * @param {ParentNode} [root]
 * @returns {T[]}
 */
export function $$(selector, root = document) {
  return /** @type {T[]} */ ([...root.querySelectorAll(selector)]);
}

/**
 * Call ``fn`` at most once every ``wait`` milliseconds of quiet.
 * @template {unknown[]} A
 * @param {(...args: A) => unknown} fn
 * @param {number} wait
 * @returns {(...args: A) => void}
 */
export function debounce(fn, wait) {
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let timer;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), wait);
  };
}

/**
 * Reveal elements with the ``reveal`` class as they scroll into view.
 * @param {ParentNode} root
 */
export function revealOnScroll(root) {
  const items = $$(".reveal", root);
  if (!("IntersectionObserver" in window)) {
    items.forEach((item) => item.classList.add("is-visible"));
    return;
  }
  const observer = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          observer.unobserve(entry.target);
        }
      });
    },
    { rootMargin: "0px 0px -8% 0px" },
  );
  items.forEach((item) => observer.observe(item));
}

/**
 * Return a check that stays true while the page that ``container`` shows is
 * still the one requested. A page that loads slowly must not draw over the
 * page the reader moved to in the meantime.
 * @param {HTMLElement} container
 */
export function viewToken(container) {
  const view = container.dataset.view;
  return () => container.dataset.view === view;
}

/**
 * A notice shown when the data cannot be loaded.
 * @param {unknown} error
 */
export function errorNotice(error) {
  const missing = error instanceof Error && "status" in error && error.status === 503;
  return `<div class="container"><div class="notice">
    <h2 class="h3">${missing ? "The data has not been built yet" : "Something went wrong"}</h2>
    <p class="caption">${escape((error instanceof Error && error.message) || "The request failed.")}</p>
    ${missing ? "<p class=\"caption\">Run <code>python -m etl.run_pipeline</code> and reload this page.</p>" : ""}
  </div></div>`;
}
