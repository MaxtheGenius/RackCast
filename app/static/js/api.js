// Calls to the RackCast API. GET responses are cached for the session.

const cache = new Map();

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

async function handle(response) {
  if (response.ok) return response.json();
  let detail = response.statusText;
  try {
    const body = await response.json();
    detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
  } catch (error) {
    // Keep the status text.
  }
  throw new ApiError(detail, response.status);
}

/** GET a JSON resource (cached unless ``fresh`` is set). */
export function get(path, { fresh = false } = {}) {
  if (!fresh && cache.has(path)) return cache.get(path);
  const promise = fetch(path, { headers: { Accept: "application/json" } }).then(handle);
  cache.set(path, promise);
  promise.catch(() => cache.delete(path));
  return promise;
}

/** POST a JSON body and return the JSON answer. */
export function post(path, body, signal) {
  return fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify(body),
    signal,
  }).then(handle);
}
