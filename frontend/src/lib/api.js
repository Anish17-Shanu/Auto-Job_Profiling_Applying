const API_ROOT = `${import.meta.env.VITE_API_BASE_URL || ""}/api/v1`;
const TOKEN_KEY = "autojob_token";

let accessToken = localStorage.getItem(TOKEN_KEY) || "";
let authExpiredHandler = () => {};

export function onAuthExpired(handler) {
  authExpiredHandler = handler;
}

export function getToken() {
  return accessToken;
}

export function setToken(token) {
  accessToken = token || "";
  if (accessToken) {
    localStorage.setItem(TOKEN_KEY, accessToken);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

async function parseError(response) {
  let detail = `Request failed (${response.status})`;
  try {
    const body = await response.json();
    if (typeof body.detail === "string") {
      detail = body.detail;
    } else if (Array.isArray(body.detail) && body.detail.length) {
      const first = body.detail[0];
      detail = first.msg || detail;
    }
  } catch {
    /* keep the status message */
  }
  return new Error(detail);
}

let refreshPromise = null;

async function refreshAccessToken() {
  if (!refreshPromise) {
    refreshPromise = fetch(`${API_ROOT}/auth/refresh`, {
      method: "POST",
      credentials: "include"
    })
      .then(async (response) => {
        if (!response.ok) {
          throw new Error("Session expired");
        }
        const data = await response.json();
        setToken(data.access_token);
        return data.access_token;
      })
      .finally(() => {
        refreshPromise = null;
      });
  }
  return refreshPromise;
}

async function authFetch(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (!(options.body instanceof FormData) && options.body !== undefined) {
    headers.set("Content-Type", "application/json");
  }
  if (accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }
  return fetch(`${API_ROOT}${path}`, { ...options, headers, credentials: "include" });
}

export async function api(path, options = {}, retried = false) {
  let response;
  try {
    response = await authFetch(path, options);
  } catch {
    throw new Error("The server could not be reached. Check your connection and try again.");
  }

  if (response.status === 401 && !retried && path !== "/auth/refresh") {
    try {
      await refreshAccessToken();
    } catch {
      setToken("");
      authExpiredHandler();
      throw new Error("Your session expired. Sign in again.");
    }
    return api(path, options, true);
  }

  if (!response.ok) {
    if (response.status === 401 && retried) {
      setToken("");
      authExpiredHandler();
    }
    throw await parseError(response);
  }

  if (response.status === 204) {
    return null;
  }
  const contentType = response.headers.get("content-type") || "";
  if (!contentType.includes("application/json")) {
    return response;
  }
  return response.json();
}

function withQuery(path, params = {}) {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "" && value !== false) {
      search.set(key, value);
    }
  });
  const query = search.toString();
  return query ? `${path}?${query}` : path;
}

export const auth = {
  register: (payload) => api("/auth/register", { method: "POST", body: JSON.stringify(payload) }),
  login: (payload) => api("/auth/login", { method: "POST", body: JSON.stringify(payload) }),
  logout: () => api("/auth/logout", { method: "POST" }),
  me: () => api("/auth/me"),
  updateProfile: (payload) => api("/auth/profile", { method: "PATCH", body: JSON.stringify(payload) }),
  changePassword: (payload) => api("/auth/password", { method: "POST", body: JSON.stringify(payload) })
};

export const dashboard = {
  summary: () => api("/dashboard")
};

export const candidates = {
  list: (params = {}) => api(withQuery("/candidates", params)),
  get: (id) => api(`/candidates/${id}`),
  create: (payload) => api("/candidates", { method: "POST", body: JSON.stringify(payload) }),
  update: (id, payload) => api(`/candidates/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),
  remove: (id) => api(`/candidates/${id}`, { method: "DELETE" }),
  previewResume: (file) => {
    const form = new FormData();
    form.append("file", file);
    return api("/candidates/resume-preview", { method: "POST", body: form });
  },
  uploadResume: (id, file) => {
    const form = new FormData();
    form.append("file", file);
    return api(`/candidates/${id}/resume`, { method: "POST", body: form });
  },
  removeResume: (id) => api(`/candidates/${id}/resume`, { method: "DELETE" })
};

export const sources = {
  providers: () => api("/sources/providers"),
  list: () => api("/sources"),
  create: (payload) => api("/sources", { method: "POST", body: JSON.stringify(payload) }),
  update: (id, payload) => api(`/sources/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),
  remove: (id) => api(`/sources/${id}`, { method: "DELETE" }),
  preview: (id) => api(`/sources/${id}/preview`, { method: "POST" }),
  sync: (id) => api(`/sources/${id}/sync`, { method: "POST" })
};

export const jobs = {
  search: (params = {}) => api(withQuery("/jobs", params)),
  providers: () => api("/jobs/providers"),
  get: (id) => api(`/jobs/${id}`),
  importUrl: (payload) => api("/jobs/import", { method: "POST", body: JSON.stringify(payload) }),
  createManual: (payload) => api("/jobs/manual", { method: "POST", body: JSON.stringify(payload) }),
  setStatus: (id, status) => api(`/jobs/${id}/status`, { method: "PATCH", body: JSON.stringify({ status }) }),
  remove: (id) => api(`/jobs/${id}`, { method: "DELETE" })
};

export const matches = {
  generate: (payload) => api("/matches/generate", { method: "POST", body: JSON.stringify(payload) }),
  list: (params = {}) => api(withQuery("/matches", params)),
  get: (id) => api(`/matches/${id}`),
  tailor: (id) => api(`/matches/${id}/tailor`, { method: "POST" }),
  approve: (id, approved) => api(`/matches/${id}/approve`, { method: "POST", body: JSON.stringify({ approved }) }),
  remove: (id) => api(`/matches/${id}`, { method: "DELETE" })
};

export const applications = {
  prepare: (matchRunIds) => api("/applications/prepare", { method: "POST", body: JSON.stringify({ match_run_ids: matchRunIds }) }),
  queue: (targetIds) => api("/applications/queue", { method: "POST", body: JSON.stringify({ application_target_ids: targetIds }) }),
  list: (params = {}) => api(withQuery("/applications", params)),
  get: (id) => api(`/applications/${id}`),
  markSubmitted: (id, payload) => api(`/applications/${id}/mark-submitted`, { method: "POST", body: JSON.stringify(payload) }),
  withdraw: (id) => api(`/applications/${id}/withdraw`, { method: "POST" }),
  retry: (id) => api(`/applications/${id}/retry`, { method: "POST" }),
  packet: (id) => api(`/applications/${id}/packet`)
};

export const users = {
  list: () => api("/users"),
  create: (payload) => api("/users", { method: "POST", body: JSON.stringify(payload) }),
  update: (id, payload) => api(`/users/${id}`, { method: "PATCH", body: JSON.stringify(payload) })
};

export const audit = {
  list: (params = {}) => api(withQuery("/audit", params))
};

export async function download(path, filename) {
  const response = await api(path);
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export const downloads = {
  resumePdf: (matchId, name = "resume") => download(`/matches/${matchId}/resume/pdf`, `${name}.pdf`),
  resumeDocx: (matchId, name = "resume") => download(`/matches/${matchId}/resume/docx`, `${name}.docx`),
  coverPdf: (matchId, name = "cover-letter") => download(`/matches/${matchId}/cover-letter/pdf`, `${name}.pdf`),
  coverDocx: (matchId, name = "cover-letter") => download(`/matches/${matchId}/cover-letter/docx`, `${name}.docx`),
  packet: (targetId, name = "application-packet") => download(`/applications/${targetId}/packet`, `${name}.zip`)
};
