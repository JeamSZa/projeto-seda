/* S.E.D.A. — tela: Revisão. Registra renderRevisar em window.SedaScreens. */
(() => {
  "use strict";

  const {
    api,
    session,
    DOCUMENT_TYPES,
    state,
    h,
    append,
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
    parseColumns,
    slugify,
    uniqueKey,
    clone,
    warningsOf,
    isLowConfidence,
    pendingLowRows,
    needsReview,
    listFromResponse,
    loadSystemStatus,
    navigate,
    setView,
    refreshPendingCount,
    requestRender,
  } = window.SedaCore;

  /* ---------- Revisão ---------- */
  async function renderRevisar(params, token) {
    const id = params.get("id");
    if (!id) {
      setView("revisar", [
        pageHead("Revisão", "Escolha um documento", "Abra uma extração pendente para conferir os dados ao lado do original."),
        h("section", { class: "card" }, [emptyState("Nenhum documento selecionado", "Volte para Extrações e clique em Revisar.", linkButton("Ver extrações", "#extracoes", "btn btn-primary", "layers"))]),
      ]);
      return;
    }

    setView("revisar", [steps(3), loadingState("Carregando documento e dados extraídos…")]);
    let documentData;
    try {
      documentData = await api.document(id);
    } catch (error) {
      if (token !== state.routeToken) return;
      setView("revisar", [
        pageHead("Revisão", "Não foi possível abrir", "O documento pode ter sido excluído ou você não tem acesso a ele."),
        h("section", { class: "card card-pad" }, [
          alertBox(error.message, "danger"),
          h("div", { class: "button-row", style: "margin-top:16px" }, [
            linkButton("Voltar para extrações", "#extracoes", "btn btn-primary", "layers"),
            button("Tentar novamente", "btn btn-secondary", () => requestRender(), "refresh"),
          ]),
        ]),
      ]);
      return;
    }
    if (token !== state.routeToken) return;

    const system = await loadSystemStatus();
    if (token !== state.routeToken) return;

    documentData.version = Number(documentData.version) || 1;
    const allFields = (Array.isArray(documentData.fields) ? clone(documentData.fields) : []).map((fieldData) => ({
      ...fieldData,
      confidence: fieldData.confidence === null || fieldData.confidence === undefined || fieldData.confidence === ""
        ? null : Number(fieldData.confidence),
      value: Array.isArray(fieldData.value)
        ? fieldData.value.map((row) => Object.fromEntries(
            Object.entries(row || {}).map(([key, value]) => [key, value === null || value === undefined ? "" : String(value)]),
          ))
        : fieldData.value === null || fieldData.value === undefined ? "" : String(fieldData.value),
      row_meta: Array.isArray(fieldData.value) && Array.isArray(fieldData.row_meta)
        ? fieldData.value.map((_, index) => {
            const meta = fieldData.row_meta[index] || {};
            return {
              confidence: meta.confidence === null || meta.confidence === undefined || meta.confidence === ""
                ? null : Number(meta.confidence),
              source_snippet: meta.source_snippet || "",
              manual: Boolean(meta.manual),
              reviewed: Boolean(meta.reviewed),
            };
          })
        : undefined,
    }));
    const rejectionField = allFields.find((item) => item.key === "justificativa_rejeicao");
    const review = {
      doc: documentData,
      fields: allFields.filter((item) => item.key !== "justificativa_rejeicao"),
      rejectionReason: typeof rejectionField?.value === "string" ? rejectionField.value : "",
      dirty: false,
      saving: false,
      page: 1,
      pageCount: Math.max(1, Number(documentData.page_count) || 1),
      zoom: 100,
      highlights: [],
      highlightPage: null,
      previewUrl: null,
      onlyPending: false,
    };

    const bannerHost = h("div", { class: "grid", style: "gap:10px;margin-bottom:14px" });
    const previewHost = h("div", { class: "preview-scroll" });
    const pageInput = textInput({ type: "number", min: "1", value: "1", "aria-label": "Página atual" });
    const pageTotal = h("span", { text: `de ${review.pageCount}` });
    const zoomLabel = h("span", { class: "small muted", text: "100%" });
    const dataHost = h("div", { class: "data-panel" });
    const dirtyIndicator = h("span", { class: "dirty-dot", text: "Alterações não salvas", hidden: true });
    let summaryHost = null;

    function markDirty() {
      review.dirty = true;
      state.reviewDirty = true;
      dirtyIndicator.hidden = false;
    }
    function markClean() {
      review.dirty = false;
      state.reviewDirty = false;
      dirtyIndicator.hidden = true;
    }

    const previewCard = h("section", { class: "card preview-card", "aria-label": "Documento original" }, [
      h("div", { class: "preview-toolbar" }, [
        h("strong", { text: "Original" }),
        h("span", { class: "spacer" }),
        h("div", { class: "page-control" }, [
          h("button", { type: "button", class: "mini-button", "aria-label": "Página anterior", text: "‹", onclick: () => goToPage(review.page - 1) }),
          pageInput,
          pageTotal,
          h("button", { type: "button", class: "mini-button", "aria-label": "Próxima página", text: "›", onclick: () => goToPage(review.page + 1) }),
        ]),
        h("button", { type: "button", class: "mini-button", "aria-label": "Diminuir zoom", text: "−", onclick: () => setZoom(review.zoom - 25) }),
        zoomLabel,
        h("button", { type: "button", class: "mini-button", "aria-label": "Aumentar zoom", text: "+", onclick: () => setZoom(review.zoom + 25) }),
        button("Ampliar", "btn btn-primary btn-sm", () => openViewer(), "eye"),
        button("Nova aba", "btn btn-ghost btn-sm", openOriginal, "eye"),
      ]),
      previewHost,
    ]);
    pageInput.addEventListener("change", () => goToPage(Number(pageInput.value) || 1));

    const rejectReasonInput = textarea({
      rows: 3,
      value: review.rejectionReason,
      placeholder: "Ex.: documento ilegível, duplicado ou fora do período solicitado",
    });
    rejectReasonInput.addEventListener("input", () => { review.rejectionReason = rejectReasonInput.value; markDirty(); });

    const reextractMode = selectInput([
      ["auto", "Extrair a tabela automaticamente"], ["custom", "Usar minhas colunas"], ["standard", "Resumo rápido do documento"],
    ], documentData.extraction_mode || "standard");
    const initialColumns = Array.isArray(documentData.requested_columns) && documentData.requested_columns.length
      ? documentData.requested_columns
      : tableColumns(review.fields.find((item) => Array.isArray(item.value)));
    const reextractColumns = textarea({ rows: 5, value: initialColumns.join("\n"), placeholder: "Uma coluna por linha" });
    const reextractLayout = selectInput([["multiple", "Vários lançamentos"], ["single", "Um resumo por documento"]], documentData.row_layout || "single");
    const reextractType = selectInput(DOCUMENT_TYPES, documentData.document_type || "generico");
    const preserveCheckbox = h("input", { type: "checkbox", checked: true });
    const reextractPrivacyCheckbox = h("input", { type: "checkbox" });
    const reextractPrivacy = h("label", { class: "checkbox-row" }, [
      reextractPrivacyCheckbox,
      h("span", {}, [
        h("strong", { text: "Este documento é de teste ou está anonimizado" }),
        h("small", { text: "Necessário para ler novamente no nível gratuito." }),
      ]),
    ]);
    reextractPrivacy.hidden = !(system.privacyRequired || !system.available);
    const canReextract = ["review", "erro_extracao", "error"].includes(documentData.status);

    const queueHost = h("div", { class: "review-queue-host" });
    const splitReview = h("div", { class: "split-review" });
    const layoutButton = button("Ocultar original", "btn btn-secondary", () => {
      const wide = splitReview.classList.toggle("data-wide");
      layoutButton.querySelector("span:last-child").textContent = wide ? "Mostrar original" : "Ocultar original";
    }, "eye");
    const actionBar = h("div", { class: "sticky-actions" }, [
      dirtyIndicator,
      button("Salvar e continuar depois", "btn btn-secondary", () => save("review"), "check"),
      button("Rejeitar", "btn btn-danger-soft", () => save("rejected"), "x"),
      h("span", { class: "spacer" }),
      documentData.status === "approved" && !review.dirty
        ? button("Exportar Excel", "btn btn-secondary", exportApproved, "download") : null,
      button("Aprovar e ir para o próximo", "btn btn-success btn-lg", () => save("approved", { next: true }), "check"),
    ]);

    setView("revisar", [
      steps(3),
      h("div", { class: "review-head" }, [
        h("div", { class: "review-title" }, [
          h("p", { class: "eyebrow", text: "Conferência humana" }),
          h("h2", { text: documentData.filename || "Documento" }),
          h("div", { class: "meta-row" }, [
            statusBadge(documentData.status),
            sourceBadge(documentData.extraction_source),
            h("span", { text: formatDate(documentData.uploaded_at) }),
            documentData.owner_name ? h("span", { text: `por ${documentData.owner_name}` }) : null,
            documentData.owner_name ? null : null,
          ]),
        ]),
        h("div", { class: "page-actions" }, [
          layoutButton,
          linkButton("Voltar", "#extracoes", "btn btn-secondary"),
          button("Próximo documento pendente", "btn btn-secondary", goToNextPending, "clock"),
        ]),
      ]),
      queueHost,
      bannerHost,
      splitReview,
    ]);
    splitReview.append(previewCard, h("div", { class: "grid", style: "align-content:start" }, [
          dataHost,
          h("details", { class: "advanced-review" }, [
            h("summary", { text: "A leitura veio errada? Ler o documento novamente" }),
            h("div", { class: "advanced-review-body" }, [
            h("p", { class: "muted", text: "Use quando a estrutura veio errada. Suas correções podem ser preservadas." }),
            canReextract ? h("div", { class: "form" }, [
              h("div", { class: "reextract-grid" }, [
                field("Como ler", reextractMode),
                field("Cada documento gera", reextractLayout),
                field("Tipo documental", reextractType),
                field("Colunas", reextractColumns, "Usadas quando você escolhe suas colunas."),
              ]),
              h("label", { class: "checkbox-row" }, [
                preserveCheckbox,
                h("span", {}, [h("strong", { text: "Manter minhas correções" }), h("small", { text: "A nova leitura não sobrescreve o que você editou ou confirmou." })]),
              ]),
              reextractPrivacy,
              h("div", { class: "button-row" }, [
                button("Ler novamente", "btn btn-primary", () => reextract(false), "spark"),
                button("Ler neste computador (reserva)", "btn btn-secondary", () => reextract(true), "shield"),
              ]),
              h("p", { class: "small muted", text: "A leitura de reserva mantém as colunas pedidas, mas costuma preencher pior. Confira cada item." }),
            ]) : alertBox("Para ler novamente, salve e continue depois para voltar o documento ao estado pendente.", "info"),
            ]),
          ]),
          h("details", { class: "advanced-review" }, [
            h("summary", { text: "Este documento não deve entrar na planilha" }),
            h("div", { class: "advanced-review-body" }, [
              h("p", { class: "muted", text: "Informe o motivo e use o botão Rejeitar na barra de ações." }),
              field("Motivo da rejeição", rejectReasonInput),
            ]),
          ]),
          actionBar,
    ]));

    renderBanners();
    renderData();
    loadPreview();
    loadQueue();

    async function loadQueue() {
      try {
        const result = await api.documents({ limit: 100, offset: 0 });
        if (token !== state.routeToken) return;
        const items = listFromResponse(result.data)
          .slice()
          .sort((a, b) => String(a.uploaded_at || "").localeCompare(String(b.uploaded_at || "")));
        if (items.length < 2) { queueHost.replaceChildren(); return; }
        const index = items.findIndex((item) => String(item.id) === String(id));
        const labels = { review: "pendente", approved: "aprovado", rejected: "rejeitado", erro_extracao: "erro", error: "erro" };
        const select = selectInput(
          items.map((item, i) => [String(item.id), `${i + 1}. ${item.filename || "Documento"} (${labels[item.status] || item.status})`]),
          String(id),
        );
        select.setAttribute("aria-label", "Alternar documento em revisão");
        const goTo = (targetId) => {
          if (String(targetId) === String(id)) return;
          if (review.dirty && !window.confirm("Há alterações não salvas neste documento. Trocar mesmo assim?")) {
            select.value = String(id);
            return;
          }
          navigate(`#revisar?id=${encodeURIComponent(targetId)}`);
        };
        select.addEventListener("change", () => goTo(select.value));
        queueHost.replaceChildren(h("div", { class: "review-queue card" }, [
          h("strong", { text: index >= 0 ? `Documento ${index + 1} de ${items.length}` : `${items.length} documentos` }),
          select,
          button("Anterior", "btn btn-secondary btn-sm", () => { if (index > 0) goTo(items[index - 1].id); }),
          button("Próximo", "btn btn-secondary btn-sm", () => { if (index >= 0 && index < items.length - 1) goTo(items[index + 1].id); }),
        ]));
      } catch {
        queueHost.replaceChildren();
      }
    }

    function renderBanners() {
      const banners = [];
      warningsOf(review.doc).forEach((warning) => banners.push(alertBox(warning, "warning")));
      if (review.doc.fallback_reason) {
        banners.push(alertBox(`A leitura automática não concluiu e a leitura de reserva foi usada. Confira com atenção. ${review.doc.fallback_reason}`, "warning"));
      }
      if (review.doc.status === "erro_extracao") {
        banners.push(alertBox("A leitura falhou, mas o arquivo foi preservado. Tente ler novamente nas opções abaixo ou preencha os campos manualmente.", "danger"));
      }
      bannerHost.replaceChildren(...banners);
      bannerHost.hidden = !banners.length;
    }

    function showConflict(message) {
      bannerHost.hidden = false;
      bannerHost.replaceChildren(alertBox(
        message || "Este documento foi alterado por outra pessoa. Recarregue para ver a versão atual antes de salvar.",
        "danger",
        button("Recarregar documento", "btn btn-secondary btn-sm", () => requestRender(), "refresh"),
      ));
      bannerHost.scrollIntoView({ behavior: "smooth", block: "center" });
    }

    function setZoom(value) {
      review.zoom = Math.min(250, Math.max(50, value));
      zoomLabel.textContent = `${review.zoom}%`;
      const stage = previewHost.querySelector(".preview-stage");
      if (stage) stage.style.width = `${review.zoom}%`;
    }

    async function goToPage(page) {
      const next = Math.min(review.pageCount, Math.max(1, page));
      if (next === review.page && previewHost.querySelector("img")) { pageInput.value = String(next); return; }
      review.page = next;
      pageInput.value = String(next);
      await loadPreview();
    }

    async function loadPreview() {
      previewHost.replaceChildren(h("div", { class: "preview-empty" }, [loadingState(`Carregando página ${review.page}…`)]));
      try {
        const { blob } = await api.pageImageBlob(id, review.page, 150);
        if (token !== state.routeToken) return;
        if (review.previewUrl) { URL.revokeObjectURL(review.previewUrl); state.objectUrls.delete(review.previewUrl); }
        review.previewUrl = URL.createObjectURL(blob);
        state.objectUrls.add(review.previewUrl);
        const image = h("img", {
          class: "preview-image", src: review.previewUrl,
          alt: `Página ${review.page} de ${review.doc.filename || "documento"}`,
        });
        const stage = h("div", { class: "preview-stage", style: `width:${review.zoom}%` }, [image]);
        if (review.highlightPage === review.page) {
          review.highlights.forEach((rect) => {
            stage.appendChild(h("span", {
              class: "highlight-box",
              style: `left:${rect.x * 100}%;top:${rect.y * 100}%;width:${rect.w * 100}%;height:${rect.h * 100}%`,
              "aria-hidden": "true",
            }));
          });
        }
        previewHost.replaceChildren(stage);
      } catch (error) {
        if (token !== state.routeToken) return;
        const isImage = String(review.doc.content_type || "").startsWith("image/");
        if (isImage) {
          try {
            const { blob } = await api.fileBlob(id);
            if (token !== state.routeToken) return;
            review.previewUrl = URL.createObjectURL(blob);
            state.objectUrls.add(review.previewUrl);
            previewHost.replaceChildren(h("div", { class: "preview-stage", style: `width:${review.zoom}%` }, [
              h("img", { class: "preview-image", src: review.previewUrl, alt: review.doc.filename || "Documento original" }),
            ]));
            return;
          } catch { /* mostra o erro abaixo */ }
        }
        previewHost.replaceChildren(h("div", { class: "preview-empty" }, [
          h("div", {}, [
            h("div", { class: "empty-icon", style: "margin:0 auto 12px" }, [icon("alert")]),
            h("h3", { text: "Prévia indisponível" }),
            h("p", { text: error.message }),
            button("Abrir arquivo original", "btn btn-secondary", openOriginal, "eye"),
          ]),
        ]));
      }
    }


    async function openViewer({ snippet = "" } = {}) {
      let page = review.page;
      let zoom = 100;
      const stageHost = h("div", { class: "doc-viewer-stage" });
      const pageLabel = h("strong", { text: `Página ${page} de ${review.pageCount}` });
      const zoomLabel2 = h("span", { class: "doc-viewer-zoom", text: "100%" });
      async function renderPage() {
        pageLabel.textContent = `Página ${page} de ${review.pageCount}`;
        zoomLabel2.textContent = `${zoom}%`;
        stageHost.replaceChildren(loadingState(`Carregando página ${page}…`));
        try {
          const { blob } = await api.pageImageBlob(id, page, 200);
          const url = URL.createObjectURL(blob);
          state.objectUrls.add(url);
          const stage = h("div", { class: "preview-stage", style: `width:${zoom}%` }, [
            h("img", { class: "preview-image", src: url, alt: `Página ${page} de ${review.doc.filename || "documento"}` }),
          ]);
          if (review.highlightPage === page) {
            review.highlights.forEach((rect) => {
              stage.appendChild(h("span", {
                class: "highlight-box",
                style: `left:${rect.x * 100}%;top:${rect.y * 100}%;width:${rect.w * 100}%;height:${rect.h * 100}%`,
                "aria-hidden": "true",
              }));
            });
          }
          stageHost.replaceChildren(stage);
          const box = stageHost.querySelector(".highlight-box");
          if (box) box.scrollIntoView({ block: "center" });
        } catch (error) {
          stageHost.replaceChildren(alertBox(error.message, "danger"));
        }
      }
      const body = h("div", { class: "doc-viewer" }, [
        snippet ? h("div", { class: "source-snippet" }, [h("strong", { text: "Trecho de origem" }), snippet]) : null,
        h("div", { class: "doc-viewer-toolbar" }, [
          button("Anterior", "btn btn-secondary btn-sm", () => { if (page > 1) { page -= 1; renderPage(); } }),
          pageLabel,
          button("Próxima", "btn btn-secondary btn-sm", () => { if (page < review.pageCount) { page += 1; renderPage(); } }),
          h("span", { class: "spacer" }),
          button("−", "btn btn-secondary btn-sm", () => { zoom = Math.max(50, zoom - 25); renderPage(); }),
          zoomLabel2,
          button("+", "btn btn-secondary btn-sm", () => { zoom = Math.min(300, zoom + 25); renderPage(); }),
        ]),
        stageHost,
      ]);
      openModal({
        title: review.doc.filename || "Documento original",
        description: snippet ? "Trecho destacado no documento." : "Visualização ampliada dentro do sistema.",
        body,
        wide: true,
      });
      renderPage();
    }

    async function openOriginal() {
      try {
        const { blob } = await api.fileBlob(id);
        const url = URL.createObjectURL(blob);
        state.objectUrls.add(url);
        window.open(url, "_blank", "noopener");
      } catch (error) { toast(error.message, "error"); }
    }

    async function locateText(text) {
      const query = String(text || "").trim();
      if (!query) { toast("Não há texto para localizar neste campo.", "warning"); return; }
      try {
        const result = await api.locate(id, query.slice(0, 300));
        if (!result?.found || !Array.isArray(result.rects) || !result.rects.length) {
          toast("Não encontrei esse trecho no original. Confira manualmente.", "warning");
          return;
        }
        if (result.page_count) {
          review.pageCount = Math.max(1, Number(result.page_count));
          pageTotal.textContent = `de ${review.pageCount}`;
        }
        review.highlights = result.rects;
        review.highlightPage = Number(result.page) || 1;
        review.page = review.highlightPage;
        pageInput.value = String(review.page);
        await loadPreview();
        openViewer({ snippet: query });
        toast(`Trecho localizado na página ${review.page}.`, "success");
      } catch (error) { toast(error.message, "error"); }
    }

    function tableColumns(fieldData) {
      if (!fieldData || !Array.isArray(fieldData.value)) return [];
      const columns = [];
      fieldData.value.forEach((row) => Object.keys(row || {}).forEach((column) => {
        if (!columns.includes(column)) columns.push(column);
      }));
      return columns;
    }

    function confidenceBadge(fieldData) {
      if (typeof fieldData.confidence !== "number") return h("span", { class: "confidence none", text: "Sem confiança" });
      const percent = Math.round(fieldData.confidence * 100);
      return h("span", { class: `confidence${fieldData.confidence < 0.8 ? " low" : ""}`, text: `${percent}% de certeza estimada` });
    }

    function rowMeta(fieldData, rowIndex) {
      if (!Array.isArray(fieldData.row_meta)) return null;
      if (!fieldData.row_meta[rowIndex]) {
        fieldData.row_meta[rowIndex] = { confidence: null, source_snippet: "", manual: true, reviewed: true };
      }
      return fieldData.row_meta[rowIndex];
    }

    function markRowManual(fieldData, rowIndex) {
      const meta = rowMeta(fieldData, rowIndex);
      if (meta) {
        meta.manual = true;
        meta.reviewed = true;
        meta.confidence = null;
        meta.source_snippet = "";
      } else {
        fieldData.manual = true;
        fieldData.reviewed = true;
      }
    }

    function markAllRowsManual(fieldData) {
      if (Array.isArray(fieldData.row_meta)) {
        fieldData.value.forEach((_, index) => markRowManual(fieldData, index));
      }
      fieldData.manual = true;
      fieldData.reviewed = true;
    }

    function confirmControl(fieldData, card) {
      if (Array.isArray(fieldData.row_meta) && fieldData.row_meta.length) {
        const pending = pendingLowRows(fieldData);
        if (!pending.length) return null;
        return h("div", { class: "confirm-check", role: "note" }, [
          pending.length === 1
          ? "1 linha precisa de conferência: compare com o original e marque “Conferi este item” na própria linha."
          : `${pending.length} linhas precisam de conferência: compare com o original e marque “Conferi este item” em cada uma.`,
        ]);
      }
      if (!isLowConfidence(fieldData)) return null;
      const checkbox = h("input", {
        type: "checkbox",
        checked: Boolean(fieldData.reviewed || fieldData.manual),
        disabled: Boolean(fieldData.manual),
        onchange: () => {
          fieldData.reviewed = checkbox.checked;
          card.classList.toggle("confirmed", checkbox.checked);
          markDirty();
          renderReviewSummaryOnly();
        },
      });
      return h("label", { class: "confirm-check" }, [
        checkbox,
        fieldData.manual ? "Editado manualmente — considerado conferido" : "Conferi este campo no documento original",
      ]);
    }

    function fieldHead(fieldData, card, actions) {
      const labelInput = h("input", {
        class: "field-label-input", value: fieldData.label || fieldData.key,
        "aria-label": "Nome do campo",
        onchange: () => {
          const next = labelInput.value.trim();
          if (!next) { labelInput.value = fieldData.label; toast("O nome do campo não pode ficar vazio.", "warning"); return; }
          fieldData.label = next;
          markDirty();
        },
      });
      return h("div", { class: "field-card-head" }, [
        h("div", { class: "field-title-wrap" }, [
          labelInput,
          h("div", { class: "field-meta" }, [
            confidenceBadge(fieldData),
            fieldData.manual ? badge("Manual", "badge-manual") : null,
            fieldData.reviewed && !fieldData.manual ? badge("Confirmado", "badge-approved") : null,
            needsReview(fieldData) ? badge("Precisa conferir", "badge-review") : null,
          ]),
        ]),
        h("div", { class: "row-actions" }, actions),
      ]);
    }

    function removeField(fieldData) {
      const index = review.fields.indexOf(fieldData);
      if (index < 0) return;
      review.fields.splice(index, 1);
      markDirty();
      renderData();
    }

    function scalarCard(fieldData) {
      const card = h("article", {
        class: `field-card${isLowConfidence(fieldData) ? " low-confidence" : ""}${fieldData.reviewed || fieldData.manual ? " confirmed" : ""}`,
        dataset: { fieldKey: fieldData.key },
      });
      const isLong = String(fieldData.value || "").length > 90 || String(fieldData.value || "").includes("\n");
      const control = isLong
        ? textarea({ rows: 3, value: fieldData.value ?? "", "aria-label": fieldData.label })
        : textInput({ value: fieldData.value ?? "", "aria-label": fieldData.label });
      control.addEventListener("input", () => {
        fieldData.value = control.value;
        fieldData.manual = true;
        fieldData.reviewed = true;
        card.classList.add("confirmed");
        markDirty();
        renderReviewSummaryOnly();
      });
      card.append(
        fieldHead(fieldData, card, [
          h("button", { type: "button", class: "mini-button", title: "Localizar no original", "aria-label": `Localizar ${fieldData.label} no original`, onclick: () => locateText(fieldData.source_snippet || fieldData.value) }, [icon("locate")]),
          h("button", { type: "button", class: "mini-button danger", title: "Remover campo", "aria-label": `Remover ${fieldData.label}`, onclick: async () => {
            if (String(fieldData.value || "").trim() && !await confirmModal({ title: "Remover campo?", message: `O campo “${fieldData.label}” sairá da revisão e da exportação.`, confirmLabel: "Remover", danger: true })) return;
            removeField(fieldData);
          } }, [icon("trash")]),
        ]),
        h("div", { class: "field-card-body" }, [
          control,
          fieldData.source_snippet ? h("button", { type: "button", class: "source-snippet source-snippet-button", title: "Ver no documento", onclick: () => locateText(fieldData.source_snippet) }, [h("strong", { text: "Trecho de origem · ver no documento" }), fieldData.source_snippet]) : null,
          confirmControl(fieldData, card),
        ]),
      );
      return card;
    }

    function rawTextCard(fieldData) {
      return h("details", { class: "field-card" }, [
        h("summary", { class: "field-card-head", style: "cursor:pointer;font-weight:850", text: "Texto reconhecido (consulta)" }),
        h("div", { class: "field-card-body" }, [h("div", { class: "raw-text", text: String(fieldData.value || "Nenhum texto reconhecido.") })]),
      ]);
    }

    function tableCard(fieldData) {
      const card = h("article", {
        class: `field-card${isLowConfidence(fieldData) ? " low-confidence" : ""}${fieldData.reviewed || fieldData.manual ? " confirmed" : ""}`,
        dataset: { fieldKey: fieldData.key },
      });
      if (!Array.isArray(fieldData.value)) fieldData.value = [];
      let columns = tableColumns(fieldData);
      if (!columns.length) columns = initialColumns.length ? [...initialColumns] : ["Valor"];

      const headRow = h("tr", {}, [
        ...columns.map((column) => {
          const input = h("input", {
            value: column, "aria-label": `Nome da coluna ${column}`,
            onchange: () => renameColumn(fieldData, column, input.value),
          });
          return h("th", { scope: "col" }, [
            h("div", { class: "column-head" }, [
              input,
              h("button", {
                type: "button", class: "mini-button danger", title: "Remover coluna",
                "aria-label": `Remover coluna ${column}`,
                onclick: async () => {
                  if (!await confirmModal({ title: "Remover coluna?", message: `A coluna “${column}” e seus valores serão removidos da tabela.`, confirmLabel: "Remover", danger: true })) return;
                  fieldData.value = fieldData.value.map((row) => {
                    const next = { ...row }; delete next[column]; return next;
                  });
                  markAllRowsManual(fieldData);
                  markDirty(); renderData();
                },
              }, [icon("x")]),
            ]),
          ]);
        }),
        h("th", { scope: "col", style: "text-align:right", text: "Linha" }),
      ]);

      const bodyRows = fieldData.value.map((row, rowIndex) => {
        const meta = rowMeta(fieldData, rowIndex);
        const lowRow = Boolean(meta && typeof meta.confidence === "number" && meta.confidence < 0.8);
        const rowElement = h("tr", {
          class: lowRow ? (meta.reviewed || meta.manual ? "row-confirmed" : "row-low-confidence") : "",
          dataset: { rowIndex: String(rowIndex) },
        });
        const metaHost = h("div", { class: "row-meta" });
        function renderRowMeta() {
          if (!meta) { metaHost.replaceChildren(); return; }
          const children = [];
          if (typeof meta.confidence === "number") {
            children.push(h("span", {
              class: `confidence${meta.confidence < 0.8 ? " low" : ""}`,
              text: `${Math.round(meta.confidence * 100)}%`,
              title: "Confiança estimada desta linha",
            }));
          } else if (meta.manual) {
            children.push(badge("Manual", "badge-manual"));
          }
          if (lowRow && !meta.manual) {
            const checkbox = h("input", {
              type: "checkbox",
              checked: Boolean(meta.reviewed),
              "aria-label": `Conferi a linha ${rowIndex + 1} no documento original`,
              onchange: () => {
                meta.reviewed = checkbox.checked;
                rowElement.classList.toggle("row-low-confidence", !checkbox.checked);
                rowElement.classList.toggle("row-confirmed", checkbox.checked);
                markDirty();
                renderReviewSummaryOnly();
              },
            });
            children.push(h("label", { class: "row-confirm" }, [checkbox, "Conferi este item"]));
          }
          if (meta.source_snippet) {
            children.push(h("span", { class: "row-snippet", title: meta.source_snippet, text: meta.source_snippet }));
          }
          metaHost.replaceChildren(...children);
        }
        renderRowMeta();
        const cells = columns.map((column) => {
          const cell = h("textarea", {
            class: "cell-input", rows: String(row[column] || "").length > 45 ? 2 : 1,
            value: row[column] ?? "", "aria-label": `${column}, linha ${rowIndex + 1}`,
          });
          cell.addEventListener("input", () => {
            row[column] = cell.value;
            markRowManual(fieldData, rowIndex);
            rowElement.classList.remove("row-low-confidence");
            rowElement.classList.add("row-confirmed");
            renderRowMeta();
            markDirty();
            renderReviewSummaryOnly();
          });
          return h("td", {}, [cell]);
        });
        rowElement.append(
          ...cells,
          h("td", {}, [
            metaHost,
            h("div", { class: "table-row-actions" }, [
              h("button", { type: "button", class: "mini-button", title: "Localizar linha", "aria-label": `Localizar linha ${rowIndex + 1}`, onclick: () => locateText(meta?.source_snippet || Object.values(row).find((value) => String(value).trim()) || fieldData.source_snippet) }, [icon("locate")]),
              h("button", { type: "button", class: "mini-button", title: "Duplicar linha", "aria-label": `Duplicar linha ${rowIndex + 1}`, onclick: () => {
                fieldData.value.splice(rowIndex + 1, 0, clone(row));
                if (Array.isArray(fieldData.row_meta)) {
                  fieldData.row_meta.splice(rowIndex + 1, 0, { confidence: null, source_snippet: "", manual: true, reviewed: true });
                }
                markDirty(); renderData();
              } }, [icon("copy")]),
              h("button", { type: "button", class: "mini-button danger", title: "Remover linha", "aria-label": `Remover linha ${rowIndex + 1}`, onclick: () => {
                fieldData.value.splice(rowIndex, 1);
                if (Array.isArray(fieldData.row_meta)) fieldData.row_meta.splice(rowIndex, 1);
                markDirty(); renderData();
              } }, [icon("trash")]),
            ]),
          ]),
        );
        return rowElement;
      });

      card.append(
        fieldHead(fieldData, card, [
          h("button", { type: "button", class: "mini-button", title: "Localizar no original", "aria-label": `Localizar ${fieldData.label}`, onclick: () => locateText(fieldData.source_snippet || Object.values(fieldData.value[0] || {}).find(Boolean)) }, [icon("locate")]),
          h("button", { type: "button", class: "mini-button danger", title: "Remover tabela", "aria-label": `Remover ${fieldData.label}`, onclick: async () => {
            if (!await confirmModal({ title: "Remover tabela?", message: `A tabela “${fieldData.label}” sairá da revisão e da exportação.`, confirmLabel: "Remover", danger: true })) return;
            removeField(fieldData);
          } }, [icon("trash")]),
        ]),
        h("div", { class: "field-card-body" }, [
          h("div", { class: "data-table-wrap" }, [
            h("table", { class: "data-table" }, [
              h("thead", {}, [headRow]),
              h("tbody", {}, bodyRows.length ? bodyRows : [h("tr", {}, [h("td", { colspan: String(columns.length + 1), class: "muted", text: "Nenhuma linha. Adicione uma linha para preencher manualmente." })])]),
            ]),
          ]),
          h("div", { class: "button-row" }, [
            button("Adicionar linha", "btn btn-secondary btn-sm", () => {
              fieldData.value.push(Object.fromEntries(columns.map((column) => [column, ""])));
              if (Array.isArray(fieldData.row_meta)) {
                fieldData.row_meta.push({ confidence: null, source_snippet: "", manual: true, reviewed: true });
              }
              markDirty(); renderData();
            }, "plus"),
            button("Adicionar coluna", "btn btn-ghost btn-sm", () => addColumn(fieldData, columns), "plus"),
            h("span", { class: "small muted", text: `${fieldData.value.length} linha(s) · ${columns.length} coluna(s)` }),
          ]),
          fieldData.source_snippet ? h("button", { type: "button", class: "source-snippet source-snippet-button", title: "Ver no documento", onclick: () => locateText(fieldData.source_snippet) }, [h("strong", { text: "Trecho de origem · ver no documento" }), fieldData.source_snippet]) : null,
          confirmControl(fieldData, card),
        ]),
      );
      return card;
    }

    function renameColumn(fieldData, oldName, newNameRaw) {
      const newName = String(newNameRaw || "").trim();
      const columns = tableColumns(fieldData);
      if (!newName) { toast("O nome da coluna não pode ficar vazio.", "warning"); renderData(); return; }
      if (newName !== oldName && columns.some((column) => column.toLocaleLowerCase("pt-BR") === newName.toLocaleLowerCase("pt-BR"))) {
        toast("Já existe uma coluna com esse nome.", "warning"); renderData(); return;
      }
      fieldData.value = fieldData.value.map((row) => {
        const next = Object.fromEntries(
          Object.entries(row).map(([key, value]) => [key === oldName ? newName : key, value]),
        );
        if (!Object.prototype.hasOwnProperty.call(next, newName)) next[newName] = "";
        return next;
      });
      if (!fieldData.value.length) fieldData.value = [Object.fromEntries(columns.map((column) => [column === oldName ? newName : column, ""]))];
      markAllRowsManual(fieldData);
      markDirty(); renderData();
    }

    function addColumn(fieldData, columns) {
      const nameInput = textInput({ maxlength: "120", placeholder: "Ex.: Centro de custo" });
      const close = openModal({
        title: "Adicionar coluna",
        body: field("Nome da coluna", nameInput),
        actions: [
          button("Cancelar", "btn btn-secondary", () => close()),
          button("Adicionar", "btn btn-primary", () => {
            const name = nameInput.value.trim();
            if (!name) { toast("Informe o nome da coluna.", "warning"); return; }
            if (columns.some((column) => column.toLocaleLowerCase("pt-BR") === name.toLocaleLowerCase("pt-BR"))) {
              toast("Já existe uma coluna com esse nome.", "warning"); return;
            }
            if (!fieldData.value.length) fieldData.value.push(Object.fromEntries([...columns, name].map((column) => [column, ""])));
            else fieldData.value.forEach((row) => { row[name] = ""; });
            markAllRowsManual(fieldData);
            close(); markDirty(); renderData();
          }),
        ],
      });
    }

    function addField(asTable) {
      const nameInput = textInput({ maxlength: "120", placeholder: asTable ? "Ex.: Lançamentos" : "Ex.: Centro de custo" });
      const columnsInput = textarea({ rows: 4, placeholder: "Data\nDescrição\nValor" });
      const close = openModal({
        title: asTable ? "Adicionar tabela" : "Adicionar campo",
        description: asTable ? "Crie uma tabela manual para preencher durante a revisão." : "O campo entrará na exportação deste documento.",
        body: h("div", { class: "form" }, [
          field("Nome", nameInput),
          asTable ? field("Colunas", columnsInput, "Uma por linha.") : null,
        ]),
        actions: [
          button("Cancelar", "btn btn-secondary", () => close()),
          button("Adicionar", "btn btn-primary", () => {
            const label = nameInput.value.trim();
            if (!label) { toast("Informe um nome.", "warning"); nameInput.focus(); return; }
            const columns = parseColumns(columnsInput.value);
            if (asTable && !columns.length) { toast("Informe ao menos uma coluna.", "warning"); return; }
            review.fields.push({
              key: uniqueKey(label, review.fields),
              label,
              value: asTable ? [Object.fromEntries(columns.map((column) => [column, ""]))] : "",
              confidence: null,
              source_snippet: null,
              manual: true,
              reviewed: true,
              row_meta: asTable
                ? [{ confidence: null, source_snippet: "", manual: true, reviewed: true }]
                : undefined,
            });
            close(); markDirty(); renderData();
          }),
        ],
      });
    }

    function lowItemsTotal() {
      return review.fields.reduce((total, item) => {
        if (Array.isArray(item.row_meta) && item.row_meta.length) {
          return total + item.row_meta.filter(
            (meta) => typeof meta?.confidence === "number" && meta.confidence < 0.8,
          ).length;
        }
        return total + (isLowConfidence(item) ? 1 : 0);
      }, 0);
    }

    function pendingCount() {
      return review.fields.reduce(
        (total, item) => total + (pendingLowRows(item).length || (needsReview(item) ? 1 : 0)),
        0,
      );
    }

    function goToNextPendingItem() {
      const fieldData = review.fields.find(needsReview);
      if (!fieldData) { toast("Conferência completa. Pode aprovar.", "success"); return; }
      if (review.onlyPending) { /* o cartão pendente já está visível */ }
      dataHost.querySelectorAll(".field-card.next-pending").forEach(
        (card) => card.classList.remove("next-pending"),
      );
      const card = dataHost.querySelector(`[data-field-key="${CSS.escape(fieldData.key)}"]`);
      if (!card) { review.onlyPending = false; renderData(); return; }
      card.classList.add("next-pending");
      const rows = pendingLowRows(fieldData);
      const target = rows.length
        ? card.querySelector(`[data-row-index="${rows[0]}"]`) || card
        : card;
      target.scrollIntoView({ behavior: "smooth", block: "center" });
    }

    function renderReviewSummaryOnly() {
      if (!summaryHost) return;
      const pending = pendingCount();
      const total = lowItemsTotal();
      const done = Math.max(0, total - pending);
      const percent = total ? Math.round((done / total) * 100) : 100;
      summaryHost.replaceChildren(
        h("div", { class: "review-progress" }, [
          h("div", { class: "review-progress-copy" }, [
            h("strong", {
              text: pending
                ? pending === 1
                  ? "Falta 1 item para conferir"
                  : `Faltam ${pending} itens para conferir`
                : "Conferência completa",
            }),
            h("span", { class: "muted small", text: total ? `${done} de ${total} itens duvidosos conferidos` : "Nenhum item duvidoso" }),
          ]),
          h("div", { class: "review-progress-track", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(percent), "aria-label": "Progresso da conferência" }, [
            h("div", { class: "review-progress-fill", style: `width:${percent}%` }),
          ]),
          pending
            ? h("div", {}, [button("Ir para o próximo item pendente", "btn btn-warning btn-sm", goToNextPendingItem, "eye")])
            : h("p", { class: "small muted", text: "Confira o restante com calma e aprove quando estiver correto." }),
        ]),
      );
    }

    function renderData() {
      const visibleFields = review.fields.filter((item) => !review.onlyPending || needsReview(item));
      const onlyPendingCheckbox = h("input", {
        type: "checkbox", checked: review.onlyPending,
        onchange: () => { review.onlyPending = onlyPendingCheckbox.checked; renderData(); },
      });
      summaryHost = h("div", {});
      const header = h("section", { class: "card card-pad" }, [
        h("div", { class: "review-summary" }, [
          h("div", {}, [h("h3", { text: "Confira os dados" }), h("p", { class: "muted", style: "margin:3px 0 0", text: "Compare com o original. O que estiver destacado precisa da sua confirmação." })]),
          h("span", { class: "spacer" }),
          h("label", { class: "inline-check" }, [onlyPendingCheckbox, "Mostrar só o que falta conferir"]),
        ]),
        h("div", { style: "margin-top:12px" }, [summaryHost]),
        h("details", { class: "advanced-box" }, [
          h("summary", { text: "Editar a estrutura" }),
          h("div", { class: "button-row", style: "margin-top:12px" }, [
            button("Adicionar campo", "btn btn-secondary btn-sm", () => addField(false), "plus"),
            button("Adicionar tabela", "btn btn-ghost btn-sm", () => addField(true), "plus"),
          ]),
          h("p", { class: "small muted", text: "Use só se faltar uma informação que deve ir para a planilha." }),
        ]),
      ]);
      const cards = visibleFields.map((fieldData) => {
        if (fieldData.key === "texto_bruto") return rawTextCard(fieldData);
        return Array.isArray(fieldData.value) ? tableCard(fieldData) : scalarCard(fieldData);
      });
      dataHost.replaceChildren(header, ...(cards.length ? cards : [
        h("section", { class: "card" }, [emptyState(
          review.onlyPending ? "Nenhuma pendência" : "Nenhum campo extraído",
          review.onlyPending ? "Todos os itens duvidosos já foram conferidos." : "Leia o documento novamente ou adicione os campos manualmente.",
        )]),
      ]));
      renderReviewSummaryOnly();
    }

    function validateForSave(status) {
      const labels = new Set();
      for (const fieldData of review.fields) {
        if (!String(fieldData.label || "").trim()) return "Todos os campos precisam de um nome.";
        const labelKey = String(fieldData.label).trim().toLocaleLowerCase("pt-BR");
        if (fieldData.key !== "texto_bruto" && labels.has(labelKey)) return `Há campos duplicados com o nome “${fieldData.label}”.`;
        labels.add(labelKey);
        if (Array.isArray(fieldData.value)) {
          const columns = tableColumns(fieldData);
          if (fieldData.value.length && !columns.length) return `A tabela “${fieldData.label}” não tem colunas.`;
          if (new Set(columns.map((column) => column.toLocaleLowerCase("pt-BR"))).size !== columns.length) {
            return `A tabela “${fieldData.label}” tem colunas duplicadas.`;
          }
        }
      }
      if (status === "approved") {
        const pending = review.fields.filter(needsReview);
        if (pending.length) {
          const first = dataHost.querySelector(`[data-field-key="${CSS.escape(pending[0].key)}"]`);
          first?.scrollIntoView({ behavior: "smooth", block: "center" });
          return "Ainda falta conferir item(ns) destacado(s) antes de aprovar.";
        }
      }
      if (status === "rejected" && !review.rejectionReason.trim()) {
        rejectReasonInput.focus();
        rejectReasonInput.scrollIntoView({ behavior: "smooth", block: "center" });
        return "Informe o motivo da rejeição.";
      }
      return "";
    }

    function payloadFields(status) {
      const fields = clone(review.fields).map((fieldData) => ({
        key: fieldData.key,
        label: String(fieldData.label || fieldData.key).trim(),
        value: fieldData.value ?? "",
        ...(typeof fieldData.confidence === "number" ? { confidence: fieldData.confidence } : {}),
        ...(fieldData.source_snippet ? { source_snippet: fieldData.source_snippet } : {}),
        ...(Array.isArray(fieldData.row_meta) ? { row_meta: fieldData.row_meta } : {}),
        manual: Boolean(fieldData.manual),
        reviewed: Boolean(fieldData.reviewed),
      }));
      if (status === "rejected" || (status === "review" && review.rejectionReason.trim())) {
        fields.push({
          key: "justificativa_rejeicao",
          label: "Motivo da rejeição",
          value: review.rejectionReason.trim(),
          manual: true,
          reviewed: true,
        });
      }
      return fields;
    }

    async function save(status, { next = false } = {}) {
      if (review.saving) return;
      const validation = validateForSave(status);
      if (validation) { toast(validation, "warning"); return; }
      if (status === "rejected" && session.getPreferences().confirmationBeforeReject) {
        const confirmed = await confirmModal({
          title: "Rejeitar documento?",
          message: "Ele ficará fora da exportação, mas continuará no histórico e poderá voltar para revisão.",
          confirmLabel: "Rejeitar", danger: true,
        });
        if (!confirmed) return;
      }
      review.saving = true;
      actionBar.querySelectorAll("button").forEach((item) => { item.disabled = true; });
      try {
        const result = await api.updateDocument(id, payloadFields(status), status, review.doc.version);
        review.doc = {
          ...review.doc,
          ...(result && typeof result === "object" ? result : {}),
          status,
          version: result?.version || (Number(review.doc.version) || 1) + 1,
        };
        if (status === "approved") review.rejectionReason = "";
        markClean();
        state.dashboard = null;
        refreshPendingCount();
        toast(status === "approved" ? "Documento aprovado." : status === "rejected" ? "Documento rejeitado." : "Rascunho salvo.", "success");
        if (next) await goToNextPending(true);
        else requestRender();
      } catch (error) {
        if (error.status === 409) showConflict(error.message);
        else toast(error.message, "error");
      } finally {
        review.saving = false;
        actionBar.querySelectorAll("button").forEach((item) => { item.disabled = false; });
      }
    }

    async function goToNextPending(afterApproval = false) {
      try {
        const result = await api.documents({ status: "review", limit: 100, offset: 0 });
        const pending = listFromResponse(result.data).filter((item) => String(item.id) !== String(id) && item.status === "review");
        if (pending.length) {
          navigate(`#revisar?id=${encodeURIComponent(pending[0].id)}`);
          return;
        }
        toast(afterApproval ? "Fila de revisão concluída." : "Não há outro documento pendente.", "success");
        navigate("#extracoes?status=approved");
      } catch (error) { toast(error.message, "error"); }
    }

    async function exportApproved() {
      if (review.dirty) { toast("Salve ou aprove as alterações antes de exportar.", "warning"); return; }
      try {
        await api.exportDocument(id, `${slugify(review.doc.filename, "documento")}.xlsx`);
        toast("Planilha gerada.", "success");
      } catch (error) { toast(error.message, "error"); }
    }

    async function reextract(useLocal) {
      const mode = useLocal ? "standard" : reextractMode.value;
      const columns = parseColumns(reextractColumns.value);
      if (mode === "custom" && !columns.length) {
        toast("Defina ao menos uma coluna para reextrair neste modo.", "warning");
        reextractColumns.focus();
        return;
      }
      if (!useLocal && system.privacyRequired && !reextractPrivacyCheckbox.checked) {
        toast("Confirme que o documento é sintético ou anonimizado para usar o Gemini gratuito.", "warning");
        reextractPrivacyCheckbox.focus();
        return;
      }
      const confirmed = await confirmModal({
        title: useLocal ? "Reextrair com Tesseract?" : "Reextrair com Gemini?",
        message: review.dirty
          ? "Há alterações não salvas. Correções marcadas como manuais serão preservadas se a opção estiver ativa; o restante será substituído."
          : "Os campos atuais serão substituídos pela nova extração, preservando correções manuais se a opção estiver ativa.",
        confirmLabel: "Reextrair",
      });
      if (!confirmed) return;
      try {
        toast(useLocal ? "Extraindo localmente…" : "Reextraindo com Gemini…");
        await api.reextractDocument(id, {
          document_type: reextractType.value,
          confirm_free_tier_privacy: reextractPrivacyCheckbox.checked,
          extraction_mode: mode,
          requested_columns: mode === "custom" ? columns : [],
          row_layout: mode === "standard" ? "single" : reextractLayout.value,
          use_local_fallback: useLocal,
          expected_version: review.doc.version,
          preserve_manual_corrections: preserveCheckbox.checked,
        });
        markClean();
        state.dashboard = null;
        toast("Reextração concluída. Confira os novos campos.", "success");
        requestRender();
      } catch (error) {
        if (error.status === 409) showConflict(error.message);
        else if (error.status === 428) {
          system.privacyRequired = true;
          reextractPrivacy.hidden = false;
          toast("A API exigiu a confirmação de privacidade do Gemini gratuito.", "warning");
          reextractPrivacyCheckbox.focus();
        } else toast(error.message, "error");
      }
    }
  }


  window.SedaScreens = window.SedaScreens || {};
  window.SedaScreens.renderRevisar = renderRevisar;
})();
