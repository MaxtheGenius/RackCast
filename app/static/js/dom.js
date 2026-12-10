// Small DOM helpers.

const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

/** Escape text for safe use inside HTML templates. */
export function escape(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => ESCAPES[character]);
}

/** The first element matching ``selector`` inside ``root``. */
export function $(selector, root = document) {
  return root.querySelector(selector);
}

/** Every element matching ``selector`` inside ``root``. */
export function $$(selector, root = document) {
  return [...root.querySelectorAll(selector)];
}

/** Call ``fn`` at most once every ``wait`` milliseconds of quiet. */
export function debounce(fn, wait) {
  let timer;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), wait);
  };
}

/** Reveal elements with the ``reveal`` class as they scroll into view. */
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

/** A notice shown when the data cannot be loaded. */
/**
 * Return a check that stays true while the page that ``container`` shows is
 * still the one requested. A page that loads slowly must not draw over the
 * page the reader moved to in the meantime.
 */
export function viewToken(container) {
  const view = container.dataset.view;
  return () => container.dataset.view === view;
}

export function errorNotice(error) {
  const missing = error && error.status === 503;
  return `<div class="container"><div class="notice">
    <h2 class="h3">${missing ? "The data has not been built yet" : "Something went wrong"}</h2>
    <p class="caption">${escape(error?.message || "The request failed.")}</p>
    ${missing ? "<p class=\"caption\">Run <code>python -m etl.run_pipeline</code> and reload this page.</p>" : ""}
  </div></div>`;
}
