(() => {
  "use strict";

  function resolveBaseUrl() {
    if (typeof window.SEDA_API_BASE_URL === "string" && window.SEDA_API_BASE_URL.trim()) {
      return window.SEDA_API_BASE_URL.trim().replace(/\/+$/, "");
    }
    const { protocol, hostname, port, origin } = window.location;
    if (protocol === "file:" || port === "5500") {
      return `http://${hostname || "localhost"}:8000`;
    }
    return origin.replace(/\/+$/, "");
  }

  const baseUrl = resolveBaseUrl();

  class ApiError extends Error {
    constructor(message, { status = 0, payload = null, retryAfter = null } = {}) {
      super(message);
      this.name = "ApiError";
      this.status = status;
      this.payload = payload;
      this.retryAfter = retryAfter;
      const detail = payload && typeof payload === "object" ? payload.detail : null;
      this.documentId = detail && typeof detail === "object"
        ? detail.document_id || detail.id || null
        : null;
    }
  }

  function detailMessage(detail, fallback) {
    if (typeof detail === "string" && detail.trim()) return detail;
    if (detail && typeof detail.message === "string" && detail.message.trim()) return detail.message;
    if (Array.isArray(detail)) {
      const messages = detail.map((item) => {
        if (!item || typeof item !== "object") return "";
        const location = Array.isArray(item.loc) ? item.loc.slice(1).join(" · ") : "";
        const message = typeof item.msg === "string" ? item.msg : "";
        return location && message ? `${location}: ${message}` : message;
      }).filter(Boolean);
      if (messages.length) return messages.join(" ");
    }
    return fallback;
  }

  function isLoginPage() {
    const path = window.location.pathname.toLowerCase();
    return path.endsWith("/index.html") || path.endsWith("/");
  }

  function handleUnauthorized() {
    window.SedaSession?.clearSession();
    if (!isLoginPage()) window.location.replace("./index.html");
  }

  function queryString(params = {}) {
    const query = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => {
      if (value === undefined || value === null || value === "") return;
      query.set(key, String(value));
    });
    const text = query.toString();
    return text ? `?${text}` : "";
  }

  async function parsePayload(response) {
    if (response.status === 204) return null;
    const contentType = response.headers.get("content-type") || "";
    if (contentType.includes("application/json")) {
      try { return await response.json(); } catch { return null; }
    }
    const text = await response.text();
    return text || null;
  }

  async function requestWithMeta(path, options = {}) {
    const { skipAuth = false, json, body, headers: providedHeaders, ...fetchOptions } = options;
    const headers = new Headers(providedHeaders || {});
    const token = window.SedaSession?.getToken();
    if (!skipAuth && token) headers.set("Authorization", `Bearer ${token}`);

    let requestBody = body;
    if (json !== undefined) {
      headers.set("Content-Type", "application/json");
      requestBody = JSON.stringify(json);
    }

    let response;
    try {
      response = await fetch(`${baseUrl}${path}`, {
        ...fetchOptions,
        headers,
        body: requestBody,
      });
    } catch {
      throw new ApiError("Não foi possível conectar à API. Verifique se o backend está em execução.");
    }

    const payload = await parsePayload(response);
    if (!response.ok) {
      const detail = payload && typeof payload === "object" ? payload.detail : payload;
      if (response.status === 401 && !skipAuth) handleUnauthorized();
      const fallback = response.status === 403
        ? "Você não tem permissão para executar esta ação."
        : response.status === 409
          ? "Este registro foi alterado por outra pessoa. Recarregue para continuar."
          : `Falha na comunicação com a API (${response.status}).`;
      throw new ApiError(detailMessage(detail, fallback), {
        status: response.status,
        payload,
        retryAfter: response.headers.get("Retry-After"),
      });
    }
    return { data: payload, headers: response.headers, status: response.status };
  }

  async function request(path, options) {
    return (await requestWithMeta(path, options)).data;
  }

  async function fetchBlob(path) {
    const headers = new Headers();
    const token = window.SedaSession?.getToken();
    if (token) headers.set("Authorization", `Bearer ${token}`);
    let response;
    try {
      response = await fetch(`${baseUrl}${path}`, { headers });
    } catch {
      throw new ApiError("Não foi possível conectar à API. Verifique se o backend está em execução.");
    }
    if (!response.ok) {
      const payload = await parsePayload(response);
      const detail = payload && typeof payload === "object" ? payload.detail : payload;
      if (response.status === 401) handleUnauthorized();
      throw new ApiError(detailMessage(detail, `Falha ao baixar o arquivo (${response.status}).`), {
        status: response.status,
        payload,
        retryAfter: response.headers.get("Retry-After"),
      });
    }
    return { blob: await response.blob(), headers: response.headers };
  }

  function filenameFromHeaders(headers, fallback) {
    const disposition = headers.get("content-disposition") || "";
    const utf8Match = disposition.match(/filename\*=UTF-8''([^;]+)/i);
    if (utf8Match) {
      try { return decodeURIComponent(utf8Match[1].replace(/^"|"$/g, "")); } catch { /* usa fallback */ }
    }
    const match = disposition.match(/filename="?([^";]+)"?/i);
    return match ? match[1] : fallback;
  }

  async function download(path, fallbackFilename) {
    const { blob, headers } = await fetchBlob(path);
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filenameFromHeaders(headers, fallbackFilename);
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  const api = {
    baseUrl,
    ApiError,
    request,
    requestWithMeta,

    login(email, password) {
      return request("/auth/login", { method: "POST", skipAuth: true, json: { email, password } });
    },
    me() { return request("/auth/me"); },
    changePassword(currentPassword, newPassword) {
      return request("/auth/change-password", {
        method: "POST",
        json: { current_password: currentPassword, new_password: newPassword },
      });
    },
    systemStatus() { return request("/system/status"); },
    dashboardSummary() { return request("/dashboard/summary"); },

    documents(params = {}) {
      return requestWithMeta(`/documents${queryString(params)}`);
    },
    document(id) { return request(`/documents/${encodeURIComponent(id)}`); },
    uploadDocument(file, options = {}) {
      const body = new FormData();
      body.append("file", file);
      body.append("confirm_free_tier_privacy", String(Boolean(options.confirmFreeTierPrivacy)));
      body.append("extraction_mode", options.extractionMode || "standard");
      body.append("requested_columns", JSON.stringify(options.requestedColumns || []));
      body.append("row_layout", options.rowLayout || "single");
      if (options.pdfPassword) body.append("pdf_password", options.pdfPassword);
      if (options.batchId) body.append("batch_id", options.batchId);
      return request("/documents", { method: "POST", body });
    },
    updateDocument(id, fields, status, expectedVersion) {
      const payload = { fields, status };
      if (expectedVersion !== undefined && expectedVersion !== null) payload.expected_version = expectedVersion;
      return request(`/documents/${encodeURIComponent(id)}`, { method: "PUT", json: payload });
    },
    reextractDocument(id, payload) {
      return request(`/documents/${encodeURIComponent(id)}/reextract`, { method: "POST", json: payload });
    },
    deleteDocument(id) {
      return request(`/documents/${encodeURIComponent(id)}`, { method: "DELETE" });
    },
    fileBlob(id) { return fetchBlob(`/files/${encodeURIComponent(id)}`); },
    pageImageBlob(id, page = 1, dpi = 150) {
      return fetchBlob(`/documents/${encodeURIComponent(id)}/pages/${encodeURIComponent(page)}/image${queryString({ dpi })}`);
    },
    locate(id, text) {
      return request(`/documents/${encodeURIComponent(id)}/locate${queryString({ text })}`);
    },
    exportDocument(id, fallbackFilename = "documento.xlsx") {
      return download(`/documents/${encodeURIComponent(id)}/export`, fallbackFilename);
    },
    exportDocuments({ ids = [], status = "approved", format = "xlsx", normalize = true } = {}) {
      const params = { status, format, normalize: String(Boolean(normalize)) };
      if (ids.length) params.ids = ids.join(",");
      return download(`/export${queryString(params)}`, `extracoes-aprovadas.${format}`);
    },

    templates() { return request("/templates"); },
    saveTemplate({ name, columns, row_layout: rowLayout = "single" }) {
      return request("/templates", { method: "POST", json: { name, columns, row_layout: rowLayout } });
    },
    deleteTemplate(id) { return request(`/templates/${encodeURIComponent(id)}`, { method: "DELETE" }); },

    notifications(params = {}) { return request(`/notifications${queryString(params)}`); },
    unreadNotifications() { return request("/notifications/unread-count"); },
    markNotificationRead(id) {
      return request(`/notifications/${encodeURIComponent(id)}/read`, { method: "POST" });
    },
    markAllNotificationsRead() { return request("/notifications/read-all", { method: "POST" }); },

    users() { return request("/users"); },
    createUser(payload) { return request("/users", { method: "POST", json: payload }); },
    updateUser(id, payload) { return request(`/users/${encodeURIComponent(id)}`, { method: "PUT", json: payload }); },
    deleteUser(id) { return request(`/users/${encodeURIComponent(id)}`, { method: "DELETE" }); },
    resetUserPassword(id) {
      return request(`/users/${encodeURIComponent(id)}/reset-password`, { method: "POST" });
    },
    auditLog(params = {}) { return request(`/audit-log${queryString(params)}`); },
  };

  window.SedaApi = api;
})();
