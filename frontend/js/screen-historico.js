/* S.E.D.A. — tela: Histórico. Registra renderHistorico em window.SedaScreens. */
(() => {
  "use strict";

  const {
    api,
    SOURCE_LABELS,
    state,
    h,
    icon,
    button,
    linkButton,
    field,
    textInput,
    selectInput,
    statusBadge,
    alertBox,
    emptyState,
    loadingState,
    pageHead,
    formatDate,
    isSuperAdmin,
    listFromResponse,
    navigate,
    setView,
  } = window.SedaCore;

  /* ---------- Histórico ---------- */
  async function renderHistorico(params, token) {
    const tab = params.get("tab") === "auditoria" && isSuperAdmin() ? "auditoria" : "documentos";
    const searchInput = textInput({ type: "search", value: params.get("search") || "", placeholder: tab === "auditoria" ? "Ação, usuário ou documento" : "Nome do arquivo ou responsável" });
    const statusSelect = selectInput([
      ["", "Todos os status"], ["review", "Pendente"], ["approved", "Aprovado"], ["rejected", "Rejeitado"], ["erro_extracao", "Erro"],
    ], params.get("status") || "");
    const sourceSelect = selectInput([
      ["", "Todas as origens"], ["gemini", "Gemini"], ["local", "Tesseract"], ["local_fallback", "Fallback"],
    ], params.get("extraction_source") || "");
    const listHost = h("div", {}, [loadingState("Carregando histórico…")]);
    let page = Math.max(1, Number(params.get("page")) || 1);
    const pageSize = 30;

    const tabs = h("div", { class: "segmented", role: "tablist", "aria-label": "Tipo de histórico" }, [
      h("label", {}, [
        h("input", { type: "radio", name: "history-tab", checked: tab === "documentos", onchange: () => navigate("#historico") }),
        h("span", { text: "Documentos" }),
      ]),
      isSuperAdmin() ? h("label", {}, [
        h("input", { type: "radio", name: "history-tab", checked: tab === "auditoria", onchange: () => navigate("#historico?tab=auditoria") }),
        h("span", { text: "Auditoria" }),
      ]) : null,
    ]);

    setView("historico", [
      pageHead("Histórico", tab === "auditoria" ? "Auditoria do sistema" : "Documentos processados",
        tab === "auditoria" ? "Ações relevantes registradas sem conteúdo dos documentos." : "Consulte o que entrou, quem revisou e o estado atual."),
      h("section", { class: "card" }, [
        h("div", { class: "toolbar" }, [
          tabs,
          h("div", { class: "field search-field" }, [h("label", { for: "historySearch", text: "Buscar" }), searchInput]),
          tab === "documentos" ? field("Status", statusSelect) : null,
          tab === "documentos" ? field("Origem", sourceSelect) : null,
        ]),
        listHost,
      ]),
    ]);
    searchInput.id = "historySearch";

    function pagination(total, hasNext) {
      return h("div", { class: "pagination" }, [
        h("span", { text: total === null ? `Página ${page}` : `${total} registro(s) · página ${page}` }),
        h("div", { class: "button-row" }, [
          button("Anterior", "btn btn-secondary btn-sm", () => { if (page > 1) { page -= 1; load(); } }),
          button("Próxima", "btn btn-secondary btn-sm", () => { if (hasNext) { page += 1; load(); } }),
        ]),
      ]);
    }

    async function loadDocuments() {
      const result = await api.documents({
        limit: pageSize,
        offset: (page - 1) * pageSize,
        search: searchInput.value.trim(),
        status: statusSelect.value,
        extraction_source: sourceSelect.value,
      });
      let items = listFromResponse(result.data);
      const headerTotal = result.headers.get("X-Total-Count");
      let total = headerTotal !== null ? Number(headerTotal) : null;
      if (total === null || !Number.isFinite(total)) {
        const term = searchInput.value.trim().toLocaleLowerCase("pt-BR");
        items = items.filter((item) =>
          (!statusSelect.value || item.status === statusSelect.value) &&
          (!sourceSelect.value || item.extraction_source === sourceSelect.value) &&
          (!term || `${item.filename} ${item.owner_name || ""}`.toLocaleLowerCase("pt-BR").includes(term)));
        total = items.length;
        items = items.slice((page - 1) * pageSize, page * pageSize);
      }
      if (!items.length) {
        listHost.replaceChildren(emptyState("Nenhum documento no histórico", "Ajuste os filtros ou envie uma nova extração."));
        return;
      }
      listHost.replaceChildren(
        h("div", { class: "timeline" }, items.map((item) => h("div", { class: "timeline-item" }, [
          h("span", { class: "timeline-icon" }, [icon("file")]),
          h("div", { class: "timeline-copy" }, [
            h("strong", { text: item.filename || "Documento" }),
            h("small", { text: `${formatDate(item.uploaded_at)}${item.owner_name ? ` · ${item.owner_name}` : ""} · ${SOURCE_LABELS[item.extraction_source] || "origem não informada"}` }),
          ]),
          statusBadge(item.status),
          linkButton("Abrir", `#revisar?id=${encodeURIComponent(item.id)}`, "btn btn-secondary btn-sm", "eye"),
        ]))),
        pagination(total, page * pageSize < total),
      );
      const [previous, next] = listHost.querySelectorAll(".pagination .btn");
      previous.disabled = page <= 1;
      next.disabled = page * pageSize >= total;
    }

    async function loadAudit() {
      const result = await api.auditLog({ limit: pageSize, offset: (page - 1) * pageSize });
      let items = listFromResponse(result);
      const rawCount = items.length;
      const term = searchInput.value.trim().toLocaleLowerCase("pt-BR");
      if (term) {
        items = items.filter((item) => `${item.action} ${item.user_name || ""} ${item.document_id || ""} ${item.ip || ""}`
          .toLocaleLowerCase("pt-BR").includes(term));
      }
      if (!items.length) {
        listHost.replaceChildren(emptyState("Nenhum registro de auditoria", "Nenhuma ação encontrada nesta página com o filtro atual."));
        return;
      }
      listHost.replaceChildren(
        h("div", { class: "table-wrap" }, [
          h("table", { class: "table" }, [
            h("thead", {}, [h("tr", {}, [
              h("th", { scope: "col", text: "Quando" }),
              h("th", { scope: "col", text: "Usuário" }),
              h("th", { scope: "col", text: "Ação" }),
              h("th", { scope: "col", text: "Documento" }),
              h("th", { scope: "col", text: "IP" }),
            ])]),
            h("tbody", {}, items.map((item) => h("tr", {}, [
              h("td", { text: formatDate(item.created_at) }),
              h("td", { text: item.user_name || (item.user_id ? `Usuário ${item.user_id}` : "Sistema") }),
              h("td", { class: "audit-action", text: item.action || "—" }),
              h("td", {}, item.document_id
                ? h("a", { href: `#revisar?id=${encodeURIComponent(item.document_id)}`, text: String(item.document_id).slice(0, 12) + "…" })
                : "—"),
              h("td", { text: item.ip || "—" }),
            ]))),
          ]),
        ]),
        pagination(null, rawCount >= pageSize),
      );
      const [previous, next] = listHost.querySelectorAll(".pagination .btn");
      previous.disabled = page <= 1;
      next.disabled = rawCount < pageSize;
    }

    async function load() {
      listHost.replaceChildren(loadingState("Carregando histórico…"));
      try {
        if (tab === "auditoria") await loadAudit();
        else await loadDocuments();
      } catch (error) {
        if (token === state.routeToken) listHost.replaceChildren(h("div", { class: "card-body" }, [alertBox(error.message, "danger")]));
      }
    }

    let timer;
    searchInput.addEventListener("input", () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => { page = 1; load(); }, 350);
    });
    statusSelect.addEventListener("change", () => { page = 1; load(); });
    sourceSelect.addEventListener("change", () => { page = 1; load(); });
    await load();
  }


  window.SedaScreens = window.SedaScreens || {};
  window.SedaScreens.renderHistorico = renderHistorico;
})();
