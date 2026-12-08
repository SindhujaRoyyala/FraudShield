// Fetch wrapper for the JSON API: CSRF header, structured errors, sane failures.

const csrfToken = () => document.querySelector('meta[name="csrf-token"]')?.content ?? "";

export class ApiError extends Error {
  constructor(message, status = 0, fields = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.fields = fields;
  }
}

async function parse(response) {
  if (response.status === 204) return null;
  const isJson = (response.headers.get("content-type") || "").includes("application/json");
  const data = isJson ? await response.json().catch(() => null) : null;
  if (response.ok) return data;
  if (response.status === 401) {
    window.location.assign(`/login?next=${encodeURIComponent(window.location.pathname)}`);
  }
  const error = data?.error ?? {};
  throw new ApiError(error.message || `Request failed (${response.status}).`, response.status, error.fields || {});
}

/**
 * @param {string} path
 * @param {{method?: string, body?: object, form?: FormData, signal?: AbortSignal}} options
 */
export async function api(path, { method = "GET", body, form, signal } = {}) {
  const headers = { Accept: "application/json", "X-CSRFToken": csrfToken() };
  let payload;
  if (form) payload = form;
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch(path, { method, headers, body: payload, signal, credentials: "same-origin" });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new ApiError("Can't reach the server. Check your connection and try again.");
  }
  return parse(response);
}

/** POST a FormData with upload progress (fetch has no upload progress events). */
export function upload(path, form, onProgress) {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", path);
    request.setRequestHeader("Accept", "application/json");
    request.setRequestHeader("X-CSRFToken", csrfToken());
    request.upload.addEventListener("progress", (event) => {
      if (event.lengthComputable) onProgress?.(event.loaded / event.total);
    });
    request.addEventListener("load", () => {
      let data = null;
      try { data = JSON.parse(request.responseText); } catch { /* non-JSON error page */ }
      if (request.status >= 200 && request.status < 300) resolve(data);
      else reject(new ApiError(data?.error?.message || `Upload failed (${request.status}).`, request.status, data?.error?.fields || {}));
    });
    request.addEventListener("error", () => reject(new ApiError("Can't reach the server. Check your connection and try again.")));
    request.send(form);
  });
}
