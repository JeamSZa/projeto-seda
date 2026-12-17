/* S.E.D.A. — tela: Extrações. Registra renderExtracoes em window.SedaScreens. */
(() => {
  "use strict";

  const {
    api,
    session,
    MODE_LABELS,
    state,
    h,
    icon,
    button,
    linkButton,
    field,
    textInput,
    selectInput,
    statusBadge,
    sourceBadge,
    alertBox,
    emptyState,
    loadingState,
    pageHead,
    toast,
    confirmModal,
    formatDate,
    formatBytes,
    slugify,
    listFromResponse,
    replaceHash,
    setView,
    refreshPendingCount,
    toggleNotifications,
  } = window.SedaCore;

  /* ---------- Extrações ---------- */
  function summaryCards(counts, onFilter) {
    const definitions = [
      ["total", "Total", Number(counts.total) || 0, "", "documentos no seu alcance"],
      ["review", "Pendentes", Number(counts.review) || 0, "warning", "aguardando revisão"],
      ["approved", "Aprovados", Number(counts.approved) || 0, "success", "prontos para exportar"],
      ["rejected", "Rejeitados", Number(counts.rejected) || 0, "danger", "fora da planilha"],
      ["erro_extracao", "Erros", (Number(counts.erro_extracao) || 0) + (Number(counts.error) || 0), "danger", "precisam de nova tentativa"],
    ];
    return h("div", { class: "summary-grid" }, definitions.map(([status, label, value, tone, hint]) =>
      h("button", {
        type: "button", class: `stat-card ${tone}`, style: "text-align:left;cursor:pointer",
        "aria-label": `Filtrar por ${label.toLowerCase()}`,
        onclick: () => onFilter(status === "total" ? "" : status),
      }, [h("span", { text: label }), h("strong", { text: String(value) }), h("small", { text: hint })])));
  }

  async function renderExtracoes(params, token) {
    const preferences = session.getPreferences();
    const filters = {
      search: params.get("search") || "",
      status: params.get("status") || "",
      source: params.get("extraction_source") || params.get("source") || "",
      batchId: params.get("batch_id") || "",
      page: Math.max(1, Number(params.get("page")) || 1),
      pageSize: [10, 20, 50, 100].includes(Number(params.get("page_size"))) ? Number(params.get("page_size")) : preferences.pageSize,
    };
    const selected = new Set();
    let total = 0;
    let currentItems = [];

    const summaryHost = h("div", {}, [loadingState("Carregando resumo…")]);
    const tableHost = h("div", {}, [loadingState("Carregando extrações…")]);
    const searchInput = textInput({ type: "search", value: filters.search, placeholder: "Nome do arquivo ou responsável" });
    const statusSelect = selectInput([
      ["", "Todos os status"], ["review", "Pendente de revisão"], ["approved", "Aprovado"],
      ["rejected", "Rejeitado"], ["erro_extracao", "Erro na extração"],
    ], filters.status);
    const sourceSelect = selectInput([
      ["", "Todas as origens"], ["gemini", "Gemini"], ["local", "Tesseract local"], ["local_fallback", "Fallback Tesseract"],
    ], filters.source);
    const pageSizeSelect = selectInput([["10", "10"], ["20", "20"], ["50", "50"], ["100", "100"]], String(filters.pageSize));
    const formatSelect = selectInput([["xlsx", "Excel (.xlsx)"], ["csv", "CSV"], ["json", "JSON"], ["docx", "Word (.docx)"]], "xlsx");
    const normalizeCheckbox = h("input", { type: "checkbox", checked: true });
    const selectionInfo = h("span", { class: "muted", text: "Nenhum documento selecionado" });
    const exportButton = button("Exportar aprovados", "btn btn-primary", exportSelected, "download");
    const deleteButton = button("Excluir selecionados", "btn btn-danger-soft", deleteSelected, "trash");
    deleteButton.disabled = true;

    const batchChipHost = h("div", { class: "filter-chips" });
    const card = h("section", { class: "card" }, [
      h("div", { class: "toolbar" }, [
        h("div", { class: "field search-field" }, [h("label", { for: "documentSearch", text: "Buscar" }), searchInput]),
        field("Status", statusSelect),
        field("Origem", sourceSelect),
        field("Por página", pageSizeSelect),
        button("Limpar filtros", "btn btn-ghost", clearFilters),
      ]),
      batchChipHost,
      tableHost,
      h("div", { class: "export-bar" }, [
        selectionInfo,
        h("span", { class: "spacer" }),
        field("Formato", formatSelect),
        h("label", { class: "inline-check" }, [normalizeCheckbox, "Normalizar valores"]),
        deleteButton,
        exportButton,
      ]),
    ]);
    searchInput.id = "documentSearch";

    setView("extracoes", [
      pageHead("Extrações", "Documentos e lotes", "Revise pendências, acompanhe erros e exporte somente o que foi aprovado.", [
        linkButton("Nova extração", "#nova", "btn btn-primary", "plus"),
      ]),
      summaryHost,
      card,
    ]);
    if (params.get("notifications") === "open") window.setTimeout(() => toggleNotifications(true), 0);

    function syncHash() {
      const next = new URLSearchParams();
      if (filters.search) next.set("search", filters.search);
      if (filters.status) next.set("status", filters.status);
      if (filters.source) next.set("extraction_source", filters.source);
      if (filters.batchId) next.set("batch_id", filters.batchId);
      if (filters.page > 1) next.set("page", String(filters.page));
      if (filters.pageSize !== preferences.pageSize) next.set("page_size", String(filters.pageSize));
      replaceHash("extracoes", next);
    }

    function renderBatchChip() {
      batchChipHost.replaceChildren(...(filters.batchId ? [
        h("span", { class: "chip" }, [
          `Lote ${filters.batchId.slice(0, 8)}…`,
          h("button", { type: "button", "aria-label": "Remover filtro de lote", text: "×", onclick: () => { filters.batchId = ""; filters.page = 1; syncHash(); load(); } }),
        ]),
      ] : []));
      batchChipHost.hidden = !filters.batchId;
    }

    async function loadSummary() {
      try {
        const summary = state.dashboard || await refreshPendingCount();
        if (token !== state.routeToken) return;
        const counts = summary?.counts || summary || {};
        summaryHost.replaceChildren(summaryCards(counts, (status) => {
          filters.status = status;
          statusSelect.value = status;
          filters.page = 1;
          syncHash();
          load();
        }));
      } catch {
        summaryHost.replaceChildren(alertBox("Não foi possível carregar o resumo.", "warning"));
      }
    }

    function clientFilter(items) {
      const term = filters.search.trim().toLocaleLowerCase("pt-BR");
      return items.filter((item) => {
        if (filters.status && item.status !== filters.status) return false;
        if (filters.source && item.extraction_source !== filters.source) return false;
        if (filters.batchId && item.batch_id !== filters.batchId) return false;
        if (term && !`${item.filename || ""} ${item.owner_name || ""}`.toLocaleLowerCase("pt-BR").includes(term)) return false;
        return true;
      });
    }

    async function load() {
      renderBatchChip();
      tableHost.replaceChildren(loadingState("Carregando extrações…"));
      try {
        const result = await api.documents({
          limit: filters.pageSize,
          offset: (filters.page - 1) * filters.pageSize,
          search: filters.search,
          status: filters.status,
          extraction_source: filters.source,
          batch_id: filters.batchId,
        });
        if (token !== state.routeToken) return;
        let items = listFromResponse(result.data);
        const headerTotal = result.headers.get("X-Total-Count");
        if (headerTotal !== null && Number.isFinite(Number(headerTotal))) {
          total = Number(headerTotal);
        } else if (result.data && typeof result.data.total === "number") {
          total = result.data.total;
        } else {
          const filtered = clientFilter(items);
          total = filtered.length;
          items = filtered.slice((filters.page - 1) * filters.pageSize, filters.page * filters.pageSize);
        }
        currentItems = items;
        renderTable();
      } catch (error) {
        if (token !== state.routeToken) return;
        tableHost.replaceChildren(h("div", { class: "card-body" }, [
          alertBox(error.message, "danger", button("Tentar novamente", "btn btn-secondary btn-sm", load, "refresh")),
        ]));
      }
    }

    function updateSelectionInfo() {
      selectionInfo.textContent = selected.size
        ? `${selected.size} documento(s) selecionado(s)`
        : "Nenhum selecionado: a exportação usará todos os aprovados";
      exportButton.querySelector("span:last-child").textContent = selected.size
        ? `Exportar ${selected.size} selecionado(s)` : "Exportar aprovados";
      deleteButton.disabled = !selected.size;
      deleteButton.querySelector("span:last-child").textContent = selected.size
        ? `Excluir ${selected.size} selecionado(s)` : "Excluir selecionados";
    }

    async function deleteSelected() {
      if (!selected.size) return;
      const confirmed = await confirmModal({
        title: `Excluir ${selected.size} documento(s)?`,
        message: "Os documentos selecionados e seus dados extraídos serão removidos. Esta ação não pode ser desfeita.",
        confirmLabel: "Excluir selecionados", danger: true,
      });
      if (!confirmed) return;
      deleteButton.disabled = true;
      let removed = 0;
      const failures = [];
      for (const id of [...selected]) {
        try {
          await api.deleteDocument(id);
          selected.delete(id);
          removed += 1;
        } catch (error) { failures.push(error.message); }
      }
      state.dashboard = null;
      if (removed) toast(`${removed} documento(s) excluído(s).`, "success");
      if (failures.length) toast(`Não foi possível excluir ${failures.length}: ${failures[0]}`, "error");
      await Promise.all([load(), loadSummary()]);
      updateSelectionInfo();
    }

    async function exportSelected() {
      exportButton.disabled = true;
      try {
        await api.exportDocuments({
          ids: [...selected], status: "approved", format: formatSelect.value, normalize: normalizeCheckbox.checked,
        });
        toast("Exportação gerada.", "success");
      } catch (error) { toast(error.message, "error"); }
      finally { exportButton.disabled = false; }
    }

    function renderTable() {
      updateSelectionInfo();
      if (!currentItems.length) {
        tableHost.replaceChildren(emptyState(
          filters.search || filters.status || filters.source || filters.batchId ? "Nada encontrado" : "Nenhuma extração ainda",
          filters.search || filters.status || filters.source || filters.batchId
            ? "Ajuste a busca ou limpe os filtros para ver outros documentos."
            : "Envie o primeiro documento para o Gemini montar a tabela.",
          linkButton("Nova extração", "#nova", "btn btn-primary", "plus"),
        ));
        return;
      }
      const approvedOnPage = currentItems;
      const selectAll = h("input", {
        type: "checkbox",
        "aria-label": "Selecionar todos desta página",
        checked: approvedOnPage.length > 0 && approvedOnPage.every((item) => selected.has(String(item.id))),
        onchange: () => {
          approvedOnPage.forEach((item) => selectAll.checked ? selected.add(String(item.id)) : selected.delete(String(item.id)));
          renderTable();
        },
      });
      const rows = currentItems.map((item) => {
        const checkbox = h("input", {
          type: "checkbox",
          "aria-label": `Selecionar ${item.filename}`,
          checked: selected.has(String(item.id)),
          onchange: () => {
            if (checkbox.checked) selected.add(String(item.id)); else selected.delete(String(item.id));
            updateSelectionInfo();
          },
        });
        const lowCount = item.fields_error ? 0 : Number(item.low_confidence_count || 0);
        return h("tr", {}, [
          h("td", {}, [checkbox]),
          h("td", { class: "primary-cell" }, [
            item.filename || "Documento sem nome",
            h("span", { class: "sub-cell", text: `${formatDate(item.uploaded_at)} · ${formatBytes(item.size)}${item.page_count ? ` · ${item.page_count} página(s)` : ""}` }),
            item.fallback_reason ? h("span", { class: "sub-cell", text: item.fallback_reason }) : null,
            item.fields_error ? alertBox(`Falha ao carregar os campos: ${item.fields_error}`, "danger") : null,
          ]),
          h("td", {}, [statusBadge(item.status), lowCount ? h("span", { class: "sub-cell", text: `${lowCount} campo(s) duvidoso(s)` }) : null]),
          h("td", {}, [sourceBadge(item.extraction_source), h("span", { class: "sub-cell", text: MODE_LABELS[item.extraction_mode] || item.extraction_mode || "" })]),
          h("td", {}, [item.owner_name || "—", item.batch_id ? h("span", { class: "sub-cell", text: `Lote ${String(item.batch_id).slice(0, 8)}…` }) : null]),
          h("td", {}, [h("div", { class: "row-actions" }, [
            !item.fields_error ? linkButton(item.status === "approved" ? "Ver" : "Revisar", `#revisar?id=${encodeURIComponent(item.id)}`, "btn btn-secondary btn-sm", "eye") : null,
            item.status === "approved" && !item.fields_error ? button("Exportar", "btn btn-ghost btn-sm", async () => {
              try { await api.exportDocument(item.id, `${slugify(item.filename, "documento")}.xlsx`); }
              catch (error) { toast(error.message, "error"); }
            }, "download") : null,
            h("button", {
              type: "button", class: "mini-button danger", "aria-label": `Excluir ${item.filename}`,
              onclick: async () => {
                const confirmed = await confirmModal({
                  title: "Excluir documento?",
                  message: `“${item.filename}” e seus dados extraídos serão removidos. Esta ação não pode ser desfeita.`,
                  confirmLabel: "Excluir", danger: true,
                });
                if (!confirmed) return;
                try {
                  await api.deleteDocument(item.id);
                  selected.delete(String(item.id));
                  state.dashboard = null;
                  toast("Documento excluído.", "success");
                  await Promise.all([load(), loadSummary()]);
                } catch (error) { toast(error.message, "error"); }
              },
            }, [icon("trash")]),
          ])]),
        ]);
      });
      const pageCount = Math.max(1, Math.ceil(total / filters.pageSize));
      tableHost.replaceChildren(
        h("div", { class: "table-wrap" }, [
          h("table", { class: "table" }, [
            h("thead", {}, [h("tr", {}, [
              h("th", { scope: "col" }, [selectAll]),
              h("th", { scope: "col", text: "Documento" }),
              h("th", { scope: "col", text: "Status" }),
              h("th", { scope: "col", text: "Origem" }),
              h("th", { scope: "col", text: "Responsável" }),
              h("th", { scope: "col", style: "text-align:right", text: "Ações" }),
            ])]),
            h("tbody", {}, rows),
          ]),
        ]),
        h("div", { class: "pagination" }, [
          h("span", { text: `${total} documento(s) · página ${filters.page} de ${pageCount}` }),
          h("div", { class: "button-row" }, [
            button("Anterior", "btn btn-secondary btn-sm", () => { if (filters.page > 1) { filters.page -= 1; syncHash(); load(); } }),
            button("Próxima", "btn btn-secondary btn-sm", () => { if (filters.page < pageCount) { filters.page += 1; syncHash(); load(); } }),
          ]),
        ]),
      );
      const [previous, next] = tableHost.querySelectorAll(".pagination .btn");
      previous.disabled = filters.page <= 1;
      next.disabled = filters.page >= pageCount;
    }

    function clearFilters() {
      filters.search = ""; filters.status = ""; filters.source = ""; filters.batchId = ""; filters.page = 1;
      searchInput.value = ""; statusSelect.value = ""; sourceSelect.value = "";
      syncHash(); load();
    }

    let searchTimer;
    searchInput.addEventListener("input", () => {
      window.clearTimeout(searchTimer);
      searchTimer = window.setTimeout(() => {
        filters.search = searchInput.value.trim(); filters.page = 1; syncHash(); load();
      }, 350);
    });
    statusSelect.addEventListener("change", () => { filters.status = statusSelect.value; filters.page = 1; syncHash(); load(); });
    sourceSelect.addEventListener("change", () => { filters.source = sourceSelect.value; filters.page = 1; syncHash(); load(); });
    pageSizeSelect.addEventListener("change", () => { filters.pageSize = Number(pageSizeSelect.value); filters.page = 1; syncHash(); load(); });

    await Promise.all([loadSummary(), load()]);
    if (params.get("export") === "open" && token === state.routeToken) {
      card.querySelector(".export-bar")?.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }


  window.SedaScreens = window.SedaScreens || {};
  window.SedaScreens.renderExtracoes = renderExtracoes;
})();
