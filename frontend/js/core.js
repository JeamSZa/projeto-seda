/* S.E.D.A. — núcleo compartilhado: estado, helpers de DOM, shell,
   notificações e utilidades usadas por todas as telas.
   As telas ficam em screen-*.js e se registram em window.SedaScreens;
   app.js só faz o roteamento e a inicialização. */
(() => {
  "use strict";

  const api = window.SedaApi;
  const session = window.SedaSession;
  const view = document.getElementById("view");
  const pageTitle = document.getElementById("pageTitle");
  const pageSubtitle = document.getElementById("pageSubtitle");

  const ROUTES = {
    nova: ["Nova extração", "Documento vira planilha conferida: envie, confira e aprove."],
    extracoes: ["Extrações", "Acompanhe, revise e exporte seus documentos."],
    revisar: ["Revisar documento", "Confira os dados ao lado do arquivo original antes de aprovar."],
    modelos: ["Modelos de colunas", "Reutilize estruturas de extração da empresa."],
    equipe: ["Equipe e acessos", "Gerencie usuários, papéis e senhas temporárias."],
    historico: ["Histórico", "Consulte documentos processados e registros de auditoria."],
    configuracoes: ["Configurações", "Conta, preferências e estado do sistema."],
  };
  const STATUS_LABELS = {
    review: "Pendente de revisão",
    approved: "Aprovado",
    rejected: "Rejeitado",
    erro_extracao: "Erro na extração",
    error: "Erro",
  };
  const SOURCE_LABELS = {
    gemini: "Gemini",
    local: "Tesseract local",
    local_fallback: "Fallback Tesseract",
  };
  const ROLE_LABELS = { super_admin: "Super Admin", admin: "Admin", user: "Usuário" };
  const MODE_LABELS = { auto: "Colunas automáticas", custom: "Colunas definidas", standard: "Campos padrão" };
  const DOCUMENT_TYPES = [
    ["generico", "Documento genérico"],
    ["extrato_bancario", "Extrato bancário"],
    ["informe_rendimentos", "Informe de rendimentos"],
    ["nota_corretagem", "Nota de corretagem"],
  ];

  const state = {
    user: session.getUser(),
    system: null,
    systemError: null,
    templates: null,
    dashboard: null,
    routeToken: 0,
    cleanups: [],
    objectUrls: new Set(),
    reviewDirty: false,
    notifications: [],
    unreadCount: 0,
  };

  /* ---------- DOM helpers seguros ---------- */
  function h(tag, attrs = {}, children = []) {
    const element = document.createElement(tag);
    Object.entries(attrs || {}).forEach(([key, value]) => {
      if (value === undefined || value === null || value === false) return;
      if (key === "class") element.className = value;
      else if (key === "text") element.textContent = String(value);
      else if (key === "dataset") Object.assign(element.dataset, value);
      else if (key.startsWith("on") && typeof value === "function") {
        element.addEventListener(key.slice(2).toLowerCase(), value);
      } else if (key in element && !key.startsWith("aria-") && !key.startsWith("data-")) {
        element[key] = value;
      } else {
        element.setAttribute(key, value === true ? "" : String(value));
      }
    });
    append(element, children);
    return element;
  }

  function append(parent, children) {
    const list = Array.isArray(children) ? children : [children];
    list.flat(Infinity).forEach((child) => {
      if (child === undefined || child === null || child === false) return;
      parent.appendChild(child instanceof Node ? child : document.createTextNode(String(child)));
    });
    return parent;
  }

  const ICON_PATHS = {
    plus: [["path", { d: "M12 5v14M5 12h14" }]],
    upload: [["path", { d: "M12 16V4m0 0 5 5m-5-5-5 5" }], ["path", { d: "M4 16v4h16v-4" }]],
    camera: [["path", { d: "M4 8h3l2-3h6l2 3h3v11H4z" }], ["circle", { cx: 12, cy: 13, r: 3.5 }]],
    file: [["path", { d: "M6 3h8l4 4v14H6z" }], ["path", { d: "M14 3v5h5" }]],
    search: [["circle", { cx: 11, cy: 11, r: 7 }], ["path", { d: "m20 20-3.5-3.5" }]],
    eye: [["path", { d: "M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6S2 12 2 12Z" }], ["circle", { cx: 12, cy: 12, r: 3 }]],
    download: [["path", { d: "M12 4v12m0 0 5-5m-5 5-5-5" }], ["path", { d: "M4 20h16" }]],
    trash: [["path", { d: "M4 7h16M9 7V4h6v3m-8 0 1 13h8l1-13" }]],
    check: [["path", { d: "m5 12 4 4L19 6" }]],
    x: [["path", { d: "m6 6 12 12M18 6 6 18" }]],
    refresh: [["path", { d: "M20 12a8 8 0 1 1-2.3-5.6M20 3v5h-5" }]],
    edit: [["path", { d: "M4 20h4L19 9l-4-4L4 16z" }], ["path", { d: "m13.5 6.5 4 4" }]],
    copy: [["rect", { x: 8, y: 8, width: 12, height: 12, rx: 2 }], ["path", { d: "M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" }]],
    locate: [["circle", { cx: 12, cy: 12, r: 7 }], ["circle", { cx: 12, cy: 12, r: 2 }], ["path", { d: "M12 2v3M12 19v3M2 12h3M19 12h3" }]],
    alert: [["path", { d: "M12 3 2 20h20L12 3Z" }], ["path", { d: "M12 10v4m0 3h.01" }]],
    clock: [["circle", { cx: 12, cy: 12, r: 9 }], ["path", { d: "M12 7v5l3 2" }]],
    layers: [["path", { d: "m12 3 9 5-9 5-9-5 9-5Z" }], ["path", { d: "m3 13 9 5 9-5" }]],
    users: [["circle", { cx: 9, cy: 8, r: 3 }], ["path", { d: "M3 20c0-3 3-5 6-5s6 2 6 5" }]],
    key: [["circle", { cx: 8, cy: 15, r: 4 }], ["path", { d: "m11 12 9-9m-4 4 3 3" }]],
    spark: [["path", { d: "M12 3l1.7 5.3L19 10l-5.3 1.7L12 17l-1.7-5.3L5 10l5.3-1.7L12 3Z" }], ["path", { d: "M19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8L19 16Z" }]],
    shield: [["path", { d: "M12 3 5 6v6c0 4.5 3 7.5 7 9 4-1.5 7-4.5 7-9V6l-7-3Z" }], ["path", { d: "m9 12 2 2 4-4" }]],
  };

  function icon(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    (ICON_PATHS[name] || ICON_PATHS.file).forEach(([tag, attrs]) => {
      const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
      Object.entries(attrs).forEach(([key, value]) => node.setAttribute(key, String(value)));
      svg.appendChild(node);
    });
    return svg;
  }

  function button(label, className = "btn btn-secondary", onClick, iconName) {
    return h("button", { type: "button", class: className, onclick: onClick }, [
      iconName ? icon(iconName) : null,
      h("span", { text: label }),
    ]);
  }

  function linkButton(label, href, className = "btn btn-secondary", iconName) {
    return h("a", { href, class: className }, [iconName ? icon(iconName) : null, h("span", { text: label })]);
  }

  function field(label, control, hint) {
    const id = control.id || `field-${Math.random().toString(36).slice(2, 9)}`;
    control.id = id;
    return h("div", { class: "field" }, [
      h("label", { for: id, text: label }),
      control,
      hint ? h("small", { class: "field-hint", text: hint }) : null,
    ]);
  }

  function textInput(attrs = {}) { return h("input", { class: "input", ...attrs }); }
  function textarea(attrs = {}) { return h("textarea", { class: "textarea", ...attrs }); }
  function selectInput(options, value, attrs = {}) {
    const select = h("select", { class: "select", ...attrs },
      options.map(([optionValue, label]) => h("option", { value: optionValue, text: label })));
    select.value = value ?? options[0]?.[0] ?? "";
    return select;
  }

  function badge(text, className = "") { return h("span", { class: `badge ${className}`.trim(), text }); }
  function statusBadge(status) { return badge(STATUS_LABELS[status] || status || "Pendente", `badge-${status || "review"}`); }
  function sourceBadge(source) {
    if (!source) return badge("Origem não informada");
    return badge(SOURCE_LABELS[source] || source, `badge-${source}`);
  }

  function alertBox(message, type = "info", action) {
    return h("div", { class: `alert alert-${type}`, role: type === "danger" ? "alert" : "status" }, [
      icon(type === "danger" || type === "warning" ? "alert" : "check"),
      h("p", { text: message }),
      action || null,
    ]);
  }

  function emptyState(title, message, action) {
    return h("div", { class: "empty-state" }, [
      h("div", { class: "empty-icon" }, [icon("file")]),
      h("h3", { text: title }),
      h("p", { text: message }),
      action || null,
    ]);
  }

  function loadingState(message = "Carregando…") {
    return h("div", { class: "loading-state", role: "status" }, [
      h("div", {}, [h("span", { class: "spinner dark", "aria-hidden": "true" }), h("span", { text: message })]),
    ]);
  }

  function pageHead(eyebrow, title, description, actions) {
    return h("div", { class: "page-head" }, [
      h("div", {}, [h("p", { class: "eyebrow", text: eyebrow }), h("h2", { text: title }), h("p", { text: description })]),
      actions ? h("div", { class: "page-actions" }, actions) : null,
    ]);
  }

  function steps(active) {
    const labels = [["Enviar", "Arquivos"], ["Extrair", "Gemini ou reserva"], ["Revisar", "Conferência humana"], ["Exportar", "Planilha aprovada"]];
    return h("ol", { class: "steps", "aria-label": "Etapas da extração" }, labels.map(([label, hint], index) => {
      const number = index + 1;
      return h("li", { class: `step${number === active ? " active" : number < active ? " done" : ""}`, "aria-current": number === active ? "step" : undefined }, [
        h("span", { class: "step-number", text: number < active ? "✓" : String(number) }),
        h("span", {}, [label, h("small", { text: hint })]),
      ]);
    }));
  }

  function toast(message, type = "info") {
    const region = document.getElementById("toastRegion");
    const item = h("div", { class: `toast ${type}`, role: type === "error" ? "alert" : "status" }, [
      icon(type === "success" ? "check" : type === "error" || type === "warning" ? "alert" : "file"),
      h("p", { text: message }),
      h("button", { type: "button", "aria-label": "Fechar aviso", text: "×", onclick: () => item.remove() }),
    ]);
    region.appendChild(item);
    window.setTimeout(() => item.remove(), type === "error" ? 9000 : 5500);
  }

  function openModal({ title, description = "", body, actions = [], wide = false, onClose }) {
    const root = document.getElementById("modalRoot");
    const previousFocus = document.activeElement;
    let closed = false;
    const close = () => {
      if (closed) return;
      closed = true;
      backdrop.remove();
      document.removeEventListener("keydown", onKeydown);
      if (typeof onClose === "function") onClose();
      if (previousFocus instanceof HTMLElement) previousFocus.focus();
    };
    const onKeydown = (event) => { if (event.key === "Escape") close(); };
    const backdrop = h("div", {
      class: "modal-backdrop",
      onclick: (event) => { if (event.target === backdrop) close(); },
    }, [
      h("section", {
        class: `modal${wide ? " modal-wide" : ""}`,
        role: "dialog",
        "aria-modal": "true",
        "aria-label": title,
      }, [
        h("div", { class: "modal-head" }, [
          h("div", {}, [h("h2", { text: title }), description ? h("p", { text: description }) : null]),
          h("button", { type: "button", class: "icon-button", "aria-label": "Fechar", onclick: close }, [icon("x")]),
        ]),
        h("div", { class: "modal-body" }, body),
        actions.length ? h("div", { class: "modal-foot" }, actions) : null,
      ]),
    ]);
    root.appendChild(backdrop);
    document.addEventListener("keydown", onKeydown);
    window.setTimeout(() => {
      const focusable = backdrop.querySelector(".modal-body input, .modal-body select, .modal-body textarea")
        || backdrop.querySelector(".modal-foot .btn-primary, .modal-foot .btn-danger, .modal-foot .btn")
        || backdrop.querySelector("button");
      if (focusable instanceof HTMLElement) focusable.focus();
    }, 0);
    return close;
  }

  function confirmModal({ title, message, confirmLabel = "Confirmar", danger = false }) {
    return new Promise((resolve) => {
      let settled = false;
      const finish = (value) => { if (!settled) { settled = true; close(); resolve(value); } };
      const close = openModal({
        title,
        body: h("p", { class: "muted", text: message }),
        actions: [
          button("Cancelar", "btn btn-secondary", () => finish(false)),
          button(confirmLabel, `btn ${danger ? "btn-danger" : "btn-primary"}`, () => finish(true)),
        ],
        onClose: () => finish(false),
      });
    });
  }

  /* ---------- Formatação e normalização ---------- */
  function formatDate(value, withTime = true) {
    if (!value) return "Não registrada";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return String(value);
    return date.toLocaleString("pt-BR", withTime ? { dateStyle: "short", timeStyle: "short" } : { dateStyle: "short" });
  }
  function formatBytes(value) {
    const size = Number(value) || 0;
    if (size < 1024) return `${size} B`;
    if (size < 1024 * 1024) return `${(size / 1024).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} KB`;
    return `${(size / (1024 * 1024)).toLocaleString("pt-BR", { maximumFractionDigits: 2 })} MB`;
  }
  function roleLabel(role) { return ROLE_LABELS[role] || role || "Usuário"; }
  function isAdmin() { return ["admin", "super_admin"].includes(state.user?.role); }
  function isSuperAdmin() { return state.user?.role === "super_admin"; }
  function parseColumns(text) {
    const seen = new Set();
    return String(text || "").split(/\r?\n/)
      .map((line) => line.replace(/^\s*(?:[-*•]|\d+[.)])\s*/, "").trim())
      .filter((line) => {
        const key = line.toLocaleLowerCase("pt-BR");
        if (!line || seen.has(key)) return false;
        seen.add(key);
        return true;
      }).slice(0, 20);
  }
  function slugify(text, fallback = "campo") {
    const slug = String(text || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "")
      .toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 80);
    return slug || fallback;
  }
  function uniqueKey(base, fields) {
    const keys = new Set(fields.map((item) => String(item.key).toLowerCase()));
    let key = slugify(base);
    let suffix = 2;
    while (keys.has(key.toLowerCase())) key = `${slugify(base)}_${suffix++}`;
    return key;
  }
  function makeUuid() {
    if (crypto.randomUUID) return crypto.randomUUID();
    return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (char) => {
      const random = Math.floor(Math.random() * 16);
      return (char === "x" ? random : (random & 0x3) | 0x8).toString(16);
    });
  }
  function clone(value) { return JSON.parse(JSON.stringify(value ?? null)); }
  function warningsOf(documentData) {
    const warnings = [];
    if (Array.isArray(documentData?.warnings)) warnings.push(...documentData.warnings.filter(Boolean));
    else if (documentData?.warnings) warnings.push(String(documentData.warnings));
    if (documentData?.warning) warnings.push(String(documentData.warning));
    if (documentData?.ocr_error) warnings.push(String(documentData.ocr_error));
    return [...new Set(warnings)];
  }
  function isLowConfidence(fieldData) {
    return typeof fieldData?.confidence === "number" && fieldData.confidence < 0.8;
  }
  function pendingLowRows(fieldData) {
    if (!Array.isArray(fieldData?.row_meta)) return [];
    return fieldData.row_meta
      .map((meta, index) => ({ meta, index }))
      .filter(({ meta }) => typeof meta?.confidence === "number"
        && meta.confidence < 0.8 && !meta.reviewed && !meta.manual)
      .map(({ index }) => index);
  }
  function needsReview(fieldData) {
    if (Array.isArray(fieldData?.row_meta) && fieldData.row_meta.length) {
      return pendingLowRows(fieldData).length > 0;
    }
    return isLowConfidence(fieldData) && !fieldData.reviewed && !fieldData.manual;
  }
  function listFromResponse(data) {
    if (Array.isArray(data)) return data;
    if (Array.isArray(data?.items)) return data.items;
    if (Array.isArray(data?.documents)) return data.documents;
    if (Array.isArray(data?.results)) return data.results;
    return [];
  }

  function findNestedValue(source, keys, depth = 0) {
    if (!source || typeof source !== "object" || depth > 4) return undefined;
    for (const key of keys) if (Object.prototype.hasOwnProperty.call(source, key)) return source[key];
    for (const value of Object.values(source)) {
      if (value && typeof value === "object") {
        const found = findNestedValue(value, keys, depth + 1);
        if (found !== undefined) return found;
      }
    }
    return undefined;
  }

  function normalizeSystemStatus(raw, error = null) {
    const tierRaw = findNestedValue(raw, ["data_tier", "gemini_tier", "tier", "billing_tier", "plan"]);
    const tier = typeof tierRaw === "string" ? tierRaw.toLowerCase() : null;
    const explicitPrivacy = findNestedValue(raw, [
      "free_tier_confirmation_required", "privacy_confirmation_required",
      "confirm_free_tier_privacy_required", "requires_privacy_confirmation",
    ]);
    const explicitGemini = findNestedValue(raw, [
      "gemini_configured", "gemini_available", "llm_configured", "ai_configured",
    ]);
    let explicitTesseract = findNestedValue(raw, [
      "tesseract_available", "ocr_available", "local_fallback_available", "fallback_available",
    ]);
    if (typeof explicitTesseract !== "boolean" && raw?.tesseract && typeof raw.tesseract === "object") {
      explicitTesseract = raw.tesseract.available;
    }
    const isFree = tier === "free" || tier === "gratuito" || tier === "free_tier";
    return {
      raw: raw || null,
      available: Boolean(raw) && !error,
      error,
      tier,
      isFree,
      privacyRequired: typeof explicitPrivacy === "boolean" ? explicitPrivacy : isFree,
      geminiConfigured: typeof explicitGemini === "boolean" ? explicitGemini : Boolean(tier && tier !== "disabled"),
      tesseractAvailable: typeof explicitTesseract === "boolean" ? explicitTesseract : null,
      model: findNestedValue(raw, ["gemini_model", "model", "llm_model"]) || null,
      database: findNestedValue(raw, ["database", "database_status", "db_status"]) || null,
      version: findNestedValue(raw, ["version", "api_version"]) || null,
    };
  }

  async function loadSystemStatus(force = false) {
    if (state.system && !force) return state.system;
    try {
      state.system = normalizeSystemStatus(await api.systemStatus());
      state.systemError = null;
    } catch (error) {
      state.system = normalizeSystemStatus(null, error);
      state.systemError = error;
    }
    renderSystemPill();
    return state.system;
  }

  function renderSystemPill() {
    const pill = document.getElementById("systemStatusPill");
    const engine = document.getElementById("sidebarEngine");
    if (!pill) return;
    const system = state.system;
    pill.className = "status-pill";
    if (!system) { pill.textContent = "Verificando sistema…"; return; }
    if (!system.available) {
      pill.classList.add("warning");
      pill.textContent = "Status indisponível";
      pill.title = "A rota /system/status ainda não respondeu.";
    } else if (system.geminiConfigured) {
      pill.classList.add(system.isFree ? "warning" : "ok");
      pill.textContent = system.isFree ? "Gemini gratuito" : "Gemini ativo";
      pill.title = system.model ? `Modelo: ${system.model}` : "Gemini é o motor principal.";
    } else {
      pill.classList.add("warning");
      pill.textContent = "Somente Tesseract";
      pill.title = "Gemini não configurado; a extração local será usada.";
    }
    if (engine) {
      const title = engine.querySelector("strong");
      const subtitle = engine.querySelector("small");
      if (title) title.textContent = system.geminiConfigured ? "Gemini principal" : "Tesseract local";
      if (subtitle) subtitle.textContent = system.geminiConfigured
        ? (system.isFree ? "Nível gratuito · leitura de reserva" : "Leitura de reserva ativa")
        : "Configure o Gemini para melhor qualidade";
    }
  }

  /* ---------- Shell, rota e notificações ---------- */
  function renderShellUser() {
    const user = state.user || {};
    document.getElementById("userName").textContent = user.name || "Usuário";
    document.getElementById("userRole").textContent = roleLabel(user.role);
    document.getElementById("userAvatar").textContent = (user.name || user.email || "S").trim().charAt(0).toUpperCase();
    document.getElementById("teamNavLink").hidden = !isSuperAdmin();
  }

  function parseRoute() {
    const raw = window.location.hash.replace(/^#/, "") || "extracoes";
    const [routePart, queryPart = ""] = raw.split("?");
    const aliases = {
      dashboard: "extracoes", documentos: "extracoes", exportacao: "extracoes",
      conferencia: "revisar", relatorios: "historico", notificacoes: "extracoes",
    };
    const route = aliases[routePart] || routePart;
    return { route: ROUTES[route] ? route : "extracoes", params: new URLSearchParams(queryPart) };
  }

  let routeRenderer = null;
  function setRouteRenderer(renderer) { routeRenderer = renderer; }
  function requestRender() { return routeRenderer ? routeRenderer() : undefined; }

  function navigate(hash) {
    if (window.location.hash === hash) requestRender();
    else window.location.hash = hash;
  }

  function replaceHash(route, params) {
    const query = params.toString();
    history.replaceState(null, "", `#${route}${query ? `?${query}` : ""}`);
  }

  function cleanupView() {
    state.cleanups.splice(0).forEach((cleanup) => { try { cleanup(); } catch { /* ignore */ } });
    state.objectUrls.forEach((url) => URL.revokeObjectURL(url));
    state.objectUrls.clear();
    state.reviewDirty = false;
  }

  function setView(route, content) {
    const [title, subtitle] = ROUTES[route];
    pageTitle.textContent = title;
    pageSubtitle.textContent = subtitle;
    document.title = `S.E.D.A. | ${title}`;
    document.querySelectorAll(".nav-link[data-route]").forEach((link) => {
      const active = link.dataset.route === route || (route === "revisar" && link.dataset.route === "extracoes");
      link.classList.toggle("active", active);
      if (active) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    });
    view.replaceChildren(...(Array.isArray(content) ? content : [content]));
    closeSidebar();
  }

  function closeSidebar() {
    document.getElementById("sidebar").classList.remove("open");
    document.getElementById("sidebarScrim").hidden = true;
    document.getElementById("menuButton").setAttribute("aria-expanded", "false");
  }

  async function refreshPendingCount() {
    try {
      const summary = await api.dashboardSummary();
      state.dashboard = summary;
      const counts = summary?.counts || summary || {};
      const pending = Number(counts.review || 0);
      const badgeElement = document.getElementById("pendingNavCount");
      badgeElement.textContent = pending > 99 ? "99+" : String(pending);
      badgeElement.hidden = pending <= 0;
      return summary;
    } catch {
      return null;
    }
  }

  function renderNotifications() {
    const list = document.getElementById("notificationList");
    const summary = document.getElementById("notificationSummary");
    const badgeElement = document.getElementById("notificationBadge");
    const preferences = session.getPreferences();
    badgeElement.textContent = state.unreadCount > 99 ? "99+" : String(state.unreadCount);
    badgeElement.hidden = !preferences.notifications || state.unreadCount <= 0;
    document.getElementById("notificationButton").setAttribute(
      "aria-label",
      state.unreadCount ? `Notificações: ${state.unreadCount} não lida(s)` : "Notificações: nenhuma não lida",
    );
    summary.textContent = !preferences.notifications
      ? "Notificações desativadas nas preferências"
      : state.unreadCount ? `${state.unreadCount} não lida(s)` : "Tudo lido";
    const visibleNotifications = state.notifications.filter((notification) =>
      preferences.processingNotifications || !/extract|process|fallback|ocr/i.test(notification.type || ""));
    if (!visibleNotifications.length) {
      list.replaceChildren(emptyState("Nenhuma notificação", "Avisos de extração, aprovação e revisão aparecerão aqui."));
      return;
    }
    list.replaceChildren(...visibleNotifications.map((notification) => h("button", {
      type: "button",
      class: `notification-item${notification.read_at ? "" : " unread"}`,
      onclick: async () => {
        try {
          if (!notification.read_at) await api.markNotificationRead(notification.id);
          notification.read_at = notification.read_at || new Date().toISOString();
          state.unreadCount = Math.max(0, state.unreadCount - 1);
          renderNotifications();
        } catch (error) { toast(error.message, "error"); }
        toggleNotifications(false);
        if (notification.document_id) navigate(`#revisar?id=${encodeURIComponent(notification.document_id)}`);
      },
    }, [
      h("strong", { text: notification.title || "Notificação" }),
      notification.message ? h("span", { text: notification.message }) : null,
      h("time", { datetime: notification.created_at || "", text: formatDate(notification.created_at) }),
    ])));
  }

  async function loadNotifications() {
    try {
      const [listResult, unreadResult] = await Promise.all([
        api.notifications({ limit: 30, offset: 0 }),
        api.unreadNotifications(),
      ]);
      state.notifications = listFromResponse(listResult);
      state.unreadCount = Number(unreadResult?.count ?? state.notifications.filter((item) => !item.read_at).length);
    } catch {
      state.notifications = [];
      state.unreadCount = 0;
    }
    renderNotifications();
  }

  function toggleNotifications(force) {
    const panel = document.getElementById("notificationPanel");
    const buttonElement = document.getElementById("notificationButton");
    const open = typeof force === "boolean" ? force : panel.hidden;
    panel.hidden = !open;
    buttonElement.setAttribute("aria-expanded", String(open));
    if (open) loadNotifications();
  }


  /* ---------- Modelos de colunas (compartilhado) ---------- */
  async function loadTemplates(force = false) {
    if (state.templates && !force) return state.templates;
    state.templates = listFromResponse(await api.templates());
    return state.templates;
  }


  window.SedaCore = {
    api,
    session,
    view,
    pageTitle,
    pageSubtitle,
    ROUTES,
    STATUS_LABELS,
    SOURCE_LABELS,
    ROLE_LABELS,
    MODE_LABELS,
    DOCUMENT_TYPES,
    state,
    h,
    append,
    ICON_PATHS,
    icon,
    button,
    linkButton,
    field,
    textInput,
    textarea,
    selectInput,
    badge,
    statusBadge,
    sourceBadge,
    alertBox,
    emptyState,
    loadingState,
    pageHead,
    steps,
    toast,
    openModal,
    confirmModal,
    formatDate,
    formatBytes,
    roleLabel,
    isAdmin,
    isSuperAdmin,
    parseColumns,
    slugify,
    uniqueKey,
    makeUuid,
    clone,
    warningsOf,
    isLowConfidence,
    pendingLowRows,
    needsReview,
    listFromResponse,
    findNestedValue,
    normalizeSystemStatus,
    loadSystemStatus,
    renderSystemPill,
    renderShellUser,
    parseRoute,
    navigate,
    replaceHash,
    cleanupView,
    setView,
    closeSidebar,
    refreshPendingCount,
    renderNotifications,
    loadNotifications,
    toggleNotifications,
    loadTemplates,
    setRouteRenderer,
    requestRender,
  };
})();
