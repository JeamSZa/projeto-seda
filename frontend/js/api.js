const SEDA_API_BASE_URL = (
    window.SEDA_API_BASE_URL || "http://localhost:8000"
).replace(/\/+$/, "");

function sedaErrorMessage(detail, fallback) {
    if (typeof detail === "string" && detail) return detail;
    if (detail && typeof detail.message === "string" && detail.message) {
        return detail.message;
    }
    if (Array.isArray(detail)) {
        const messages = detail
            .map(item => item && typeof item.msg === "string" ? item.msg : "")
            .filter(Boolean);
        if (messages.length) return messages.join(" ");
    }
    return fallback;
}

function sedaHandleUnauthorized() {
    window.sedaClearSession?.();
    const isLoginPage = window.location.pathname.toLowerCase().endsWith("index.html") ||
        window.location.pathname.endsWith("/");
    if (!isLoginPage) window.location.href = "./index.html";
}

async function sedaRequest(path, options = {}) {
    const { skipAuth = false, ...fetchOptions } = options;
    const headers = new Headers(fetchOptions.headers || {});
    const token = window.sedaGetToken?.();
    if (!skipAuth && token) headers.set("Authorization", `Bearer ${token}`);
    let response;
    try {
        response = await fetch(`${SEDA_API_BASE_URL}${path}`, {
            ...fetchOptions,
            headers
        });
    } catch (error) {
        throw new Error(
            "Não foi possível conectar à API. Verifique se o backend está em execução."
        );
    }

    const contentType = response.headers.get("content-type") || "";
    let payload = null;
    if (response.status !== 204) {
        payload = contentType.includes("application/json")
            ? await response.json()
            : await response.text();
    }
    if (!response.ok) {
        const detail = payload && typeof payload === "object" ? payload.detail : payload;
        if (response.status === 401) sedaHandleUnauthorized();
        if (response.status === 403) {
            throw new Error(sedaErrorMessage(
                detail,
                "Você não tem permissão para executar esta ação."
            ));
        }
        const error = new Error(
            sedaErrorMessage(
                detail,
                `Falha na comunicação com a API (${response.status}).`
            )
        );
        error.status = response.status;
        error.retryAfter = response.headers.get("Retry-After");
        error.payload = payload;
        throw error;
    }
    return payload;
}

async function sedaFetchBlob(url) {
    const headers = new Headers();
    const token = window.sedaGetToken?.();
    if (token) headers.set("Authorization", `Bearer ${token}`);
    let response;
    try {
        response = await fetch(url, { headers });
    } catch (error) {
        throw new Error(
            "Não foi possível conectar à API. Verifique se o backend está em execução."
        );
    }
    if (!response.ok) {
        const contentType = response.headers.get("content-type") || "";
        const payload = contentType.includes("application/json")
            ? await response.json()
            : await response.text();
        const detail = payload && typeof payload === "object"
            ? payload.detail
            : payload;
        if (response.status === 401) sedaHandleUnauthorized();
        throw new Error(response.status === 403
            ? sedaErrorMessage(detail, "Você não tem permissão para executar esta ação.")
            : sedaErrorMessage(
                detail,
                `Falha na comunicação com a API (${response.status}).`
            ));
    }
    return response.blob();
}

function sedaReleaseBlobFromElement(element) {
    if (element.dataset.objectUrl) {
        URL.revokeObjectURL(element.dataset.objectUrl);
        delete element.dataset.objectUrl;
    }
    element.removeAttribute("src");
}

function sedaGetDocuments(includeFields = false) {
    const query = includeFields ? "?include_fields=true" : "";
    return sedaRequest(`/documents${query}`);
}

function sedaGetDocumentTypes() {
    return sedaRequest("/document-types");
}

function sedaUploadDocument(
    file,
    confirmFreeTierPrivacy = false,
    extraction = {}
) {
    const body = new FormData();
    body.append("file", file);
    body.append(
        "confirm_free_tier_privacy",
        String(confirmFreeTierPrivacy)
    );
    body.append("extraction_mode", extraction.mode || "standard");
    body.append(
        "requested_columns",
        JSON.stringify(extraction.requestedColumns || [])
    );
    body.append("row_layout", extraction.rowLayout || "single");
    if (extraction.pdfPassword) {
        body.append("pdf_password", extraction.pdfPassword);
    }
    return sedaRequest("/documents", { method: "POST", body });
}

function sedaReextractDocument(
    id,
    documentType,
    confirmFreeTierPrivacy = false,
    options = {}
) {
    return sedaRequest(`/documents/${encodeURIComponent(id)}/reextract`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            document_type: documentType,
            confirm_free_tier_privacy: confirmFreeTierPrivacy,
            ...options
        })
    });
}

function sedaUpdateDocument(id, fields, status) {
    return sedaRequest(`/documents/${encodeURIComponent(id)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ fields, status })
    });
}

function sedaGetTemplates() {
    return sedaRequest("/templates");
}

function sedaSaveTemplate(name, columns, rowLayout = "single") {
    return sedaRequest("/templates", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, columns, row_layout: rowLayout })
    });
}

function sedaDeleteTemplate(id) {
    return sedaRequest(`/templates/${encodeURIComponent(id)}`, {
        method: "DELETE"
    });
}

function sedaLocateText(id, text) {
    const query = new URLSearchParams({ text });
    return sedaRequest(
        `/documents/${encodeURIComponent(id)}/locate?${query.toString()}`
    );
}

function sedaPageImageUrl(id, page = 1, dpi = 130) {
    return `${SEDA_API_BASE_URL}/documents/${encodeURIComponent(id)}/pages/${page}/image?dpi=${dpi}`;
}

function sedaFileUrl(id) {
    return `${SEDA_API_BASE_URL}/files/${encodeURIComponent(id)}`;
}

function sedaExportUrl(id) {
    return `${SEDA_API_BASE_URL}/documents/${encodeURIComponent(id)}/export`;
}

async function sedaDownloadExport(url, filename) {
    const downloadUrl = URL.createObjectURL(await sedaFetchBlob(url));
    sedaDownload(downloadUrl, filename);
}

function sedaExportDocument(id, filename) {
    return sedaDownloadExport(sedaExportUrl(id), filename);
}

function sedaExportDocuments(
    ids = [],
    status = "approved",
    format = "xlsx",
    options = {}
) {
    const query = new URLSearchParams({ status, format });
    if (ids.length) query.set("ids", ids.join(","));
    if (options.normalize) query.set("normalize", "true");
    return sedaDownloadExport(
        `${SEDA_API_BASE_URL}/export?${query.toString()}`,
        `documentos_${status}.${format}`
    );
}

function sedaUserPreferences() {
    const defaults = {
        notifications: true,
        processingNotifications: true,
        confirmationBeforeReject: true
    };
    try {
        const saved = JSON.parse(
            localStorage.getItem("seda_user_preferences") || "{}"
        );
        return {
            notifications: typeof saved.notifications === "boolean"
                ? saved.notifications
                : defaults.notifications,
            processingNotifications:
                typeof saved.processingNotifications === "boolean"
                    ? saved.processingNotifications
                    : defaults.processingNotifications,
            confirmationBeforeReject:
                typeof saved.confirmationBeforeReject === "boolean"
                    ? saved.confirmationBeforeReject
                    : defaults.confirmationBeforeReject
        };
    } catch (error) {
        console.error("Não foi possível ler as preferências do S.E.D.A.", error);
        return defaults;
    }
}

function sedaNotificationsEnabled(type = "system") {
    if (type === "manual") return true;
    const preferences = sedaUserPreferences();
    return preferences.notifications && (
        type !== "processing" || preferences.processingNotifications
    );
}

function sedaFieldMap(fields = []) {
    return Object.fromEntries(fields.map(field => [field.key, field]));
}

function sedaStatusLabel(status) {
    return ({
        review: "Pendente",
        approved: "Aprovado",
        rejected: "Rejeitado",
        erro_extracao: "Erro na extração",
        error: "Erro"
    })[status] || status || "Pendente";
}

function sedaFormatDate(value, withTime = false) {
    if (!value) return "Não registrada";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "Não registrada";
    return date.toLocaleString("pt-BR", withTime
        ? { dateStyle: "short", timeStyle: "short" }
        : { dateStyle: "short" });
}

function sedaFormatBytes(value) {
    const size = Number(value) || 0;
    if (size < 1024 * 1024) {
        return `${(size / 1024).toLocaleString("pt-BR", {
            maximumFractionDigits: 1
        })} KB`;
    }
    return `${(size / (1024 * 1024)).toLocaleString("pt-BR", {
        maximumFractionDigits: 2
    })} MB`;
}

function sedaFormatCurrency(value) {
    if (value === "" || value === null || value === undefined) {
        return "Não informado";
    }
    const raw = String(value).trim();
    const normalized = typeof value === "number"
        ? value
        : Number(raw.includes(",")
            ? raw.replace(/\./g, "").replace(",", ".")
            : raw);
    if (!Number.isFinite(normalized)) return String(value);
    return normalized.toLocaleString("pt-BR", {
        style: "currency",
        currency: "BRL"
    });
}

function sedaDownload(url, filename) {
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    if (url.startsWith("blob:")) {
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
}

function sedaCsv(rows) {
    return "\uFEFF" + rows.map(row =>
        row.map(value => {
            const text = String(value ?? "");
            const safeText = /^[\t\r\n ]*[=+\-@]/.test(text)
                ? `'${text}`
                : text;
            return `"${safeText.replace(/"/g, '""')}"`;
        }).join(";")
    ).join("\r\n");
}

function sedaShowPageError(message) {
    let banner = document.getElementById("apiErrorBanner");
    if (!banner) {
        banner = document.createElement("div");
        banner.id = "apiErrorBanner";
        banner.className = "alert alert-danger";
        banner.setAttribute("role", "alert");
        const main = document.querySelector("main");
        if (main) main.prepend(banner);
    }
    banner.textContent = message;
    banner.hidden = false;
}

function sedaClearPageError() {
    const banner = document.getElementById("apiErrorBanner");
    if (banner) {
        banner.hidden = true;
        banner.textContent = "";
    }
}

function sedaSetUnreadNotifications(count) {
    const button = document.getElementById("notificationButton");
    const indicator = button?.querySelector(".notification-indicator");
    if (!button || !indicator) return;

    const unreadCount = Number.isFinite(count) ? Math.max(0, Math.floor(count)) : 0;
    const notificationsEnabled = sedaUserPreferences().notifications;
    indicator.hidden = unreadCount === 0 || !notificationsEnabled;
    button.setAttribute(
        "aria-label",
        !notificationsEnabled
            ? "Notificações desativadas nas preferências"
            : unreadCount
            ? `Notificações: ${unreadCount} documento(s) pendente(s) de leitura`
            : "Notificações: nenhuma pendência de leitura"
    );
}

function sedaShowPageMessage(message) {
    let banner = document.getElementById("apiMessageBanner");
    if (!banner) {
        banner = document.createElement("div");
        banner.id = "apiMessageBanner";
        banner.className = "alert alert-info";
        banner.setAttribute("role", "status");
        const main = document.querySelector("main");
        if (main) main.prepend(banner);
    }
    banner.textContent = message;
    banner.hidden = false;
}
