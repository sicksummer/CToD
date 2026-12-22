export class ApiError extends Error {
  constructor(status, code, detail, data = null) {
    super(detail || code);
    this.status = status;
    this.code = code;
    this.detail = detail || code;
    this.data = data;
  }
}

let unauthorizedHandler = null;
let connectionHandler = null;
let saveActivityHandler = null;

export function setUnauthorizedHandler(fn) {
  unauthorizedHandler = fn;
}

export function setConnectionHandler(fn) {
  connectionHandler = fn;
}

export function setSaveActivityHandler(fn) {
  saveActivityHandler = fn;
}

function tracksAutoSave(method, path) {
  return method !== "GET" && path.startsWith("/api/v1/")
    && !path.startsWith("/api/v1/auth/");
}

async function request(method, path, { body, headers = {}, raw = null, auth = true } = {}) {
  const finalHeaders = { "X-Requested-With": "CToD", ...headers };
  let payload = raw;
  if (body !== undefined) {
    finalHeaders["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  const tracked = tracksAutoSave(method, path);
  if (tracked && saveActivityHandler) saveActivityHandler("start");
  let response;
  try {
    response = await fetch(path, {
      method,
      headers: finalHeaders,
      body: payload,
      credentials: "same-origin",
      cache: "no-store",
    });
  } catch (err) {
    if (connectionHandler) connectionHandler(false);
    if (tracked && saveActivityHandler) saveActivityHandler("error");
    throw new ApiError(0, "network_error", err && err.message ? err.message : "network error");
  }
  if (connectionHandler) connectionHandler(true);
  const text = await response.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }
  if (!response.ok) {
    if (tracked && saveActivityHandler) {
      saveActivityHandler(data && data.error === "conflict" ? "conflict" : "error");
    }
    if (response.status === 401 && auth && unauthorizedHandler) {
      unauthorizedHandler();
    }
    const code = data && data.error ? data.error : "http_" + response.status;
    const detail = data && data.detail ? data.detail : response.statusText;
    throw new ApiError(response.status, code, detail, data);
  }
  if (tracked && saveActivityHandler) saveActivityHandler("success");
  return data;
}

export function apiGet(path) {
  return request("GET", path);
}

export function apiPost(path, body, headers = {}) {
  return request("POST", path, { body, headers });
}

export function apiPut(path, body, headers = {}) {
  return request("PUT", path, { body, headers });
}

export function apiPatch(path, body, headers = {}) {
  return request("PATCH", path, { body, headers });
}

export function apiDelete(path, headers = {}) {
  return request("DELETE", path, { headers });
}

export function uploadImage(blob, type) {
  return request("POST", "/api/v1/images", {
    raw: blob,
    headers: { "Content-Type": type || "application/octet-stream" },
  });
}

export function apiLogin(username, password) {
  return request("POST", "/api/v1/auth/login", { body: { username, password }, auth: false });
}

export function apiLogout() {
  return request("POST", "/api/v1/auth/logout", { body: {} });
}

export function apiI18n(lang) {
  return request("GET", `/api/v1/i18n/${lang}`, { auth: false });
}
