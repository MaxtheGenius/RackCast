// Calls to the RackCast API. GET responses are cached for the session.

/** @type {Map<string, Promise<any>>} */
const cache = new Map();

/** An answer of the API with an error status (``status`` is the HTTP code). */
export class ApiError extends Error {
  /**
   * @param {string} message
   * @param {number} status
   */
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

/**
 * A readable sentence from the validation errors of the API ("weights energy: Input should be a valid number").
 * @param {unknown} errors the ``detail`` of a 422 answer: a list of ``{loc, msg}``
 * @returns {string}
 */
export function describeErrors(errors) {
  if (!Array.isArray(errors)) return JSON.stringify(errors);
  return errors
    .map((error) => {
      const where = Array.isArray(error?.loc) ? error.loc.filter((/** @type {unknown} */ part) => part !== "body").join(" ") : "";
      const message = typeof error?.msg === "string" ? error.msg : "invalid value";
      return where ? `${where}: ${message}` : message;
    })
    .join("; ");
}

/**
 * The JSON body of a response, or an ApiError with the server's explanation.
 * @param {Response} response
 * @returns {Promise<any>}
 */
async function handle(response) {
  if (response.ok) return response.json();
  let detail = response.statusText;
  try {
    const body = await response.json();
    detail = typeof body.detail === "string" ? body.detail : describeErrors(body.detail);
  } catch {
    // Keep the status text.
  }
  throw new ApiError(detail, response.status);
}

/**
 * GET a JSON resource (cached unless ``fresh`` is set).
 * @param {string} path
 * @param {{ fresh?: boolean }} [options]
 * @returns {Promise<any>}
 */
export function get(path, { fresh = false } = {}) {
  const cached = cache.get(path);
  if (!fresh && cached) return cached;
  const promise = fetch(path, { headers: { Accept: "application/json" } }).then(handle);
  cache.set(path, promise);
  promise.catch(() => cache.delete(path));
  return promise;
}

/**
 * POST a JSON body and return the JSON answer.
 * @param {string} path
 * @param {unknown} body
 * @param {AbortSignal} [signal]
 * @returns {Promise<any>}
 */
export function post(path, body, signal) {
  return fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify(body),
    signal,
  }).then(handle);
}
