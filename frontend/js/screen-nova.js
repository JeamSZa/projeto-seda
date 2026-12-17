/* S.E.D.A. — tela: Nova extração. Registra renderNova em window.SedaScreens. */
(() => {
  "use strict";

  const {
    api,
    state,
    h,
    icon,
    button,
    linkButton,
    field,
    textInput,
    textarea,
    selectInput,
    alertBox,
    loadingState,
    pageHead,
    steps,
    toast,
    openModal,
    formatBytes,
    isAdmin,
    parseColumns,
    makeUuid,
    loadSystemStatus,
    navigate,
    setView,
    refreshPendingCount,
    loadTemplates,
  } = window.SedaCore;

  /* ---------- Nova extração ---------- */
  async function renderNova(params, token) {
    setView("nova", [steps(1), loadingState("Preparando a nova extração…")]);
    const [system, templates] = await Promise.all([
      loadSystemStatus(),
      loadTemplates().catch(() => []),
    ]);
    if (token !== state.routeToken) return;

    const local = {
      mode: "auto",
      rowLayout: "multiple",
      files: [],
      batchId: null,
      processing: false,
      privacyRequired: system.privacyRequired,
      completed: false,
    };

    const templateSelect = selectInput(
      [["", "Definir colunas novas"], ...templates.map((template) => [String(template.id), template.name])],
      params.get("template") || "",
    );
    const columnsTextarea = textarea({
      rows: 7,
      placeholder: "Data\nDescrição\nValor\nSaldo",
      "aria-describedby": "columnsHint",
    });
    const columnsCount = h("small", { class: "field-hint", id: "columnsHint", text: "Uma coluna por linha. Máximo de 20." });
    const pdfPassword = textInput({ type: "password", autocomplete: "off", placeholder: "Somente se o PDF tiver senha" });
    const privacyCheckbox = h("input", { type: "checkbox" });
    const privacyBox = h("label", { class: "checkbox-row" }, [
      privacyCheckbox,
      h("span", {}, [
        h("strong", { text: "Estes documentos são de teste ou estão anonimizados" }),
        h("small", { text: "Necessário no nível gratuito. Documento real de cliente só no nível pago." }),
      ]),
    ]);
    const queueList = h("div", { class: "queue-list", "aria-live": "polite" });
    const progressWrap = h("div", { hidden: true }, [
      h("div", { class: "progress", role: "progressbar", "aria-label": "Progresso da extração", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": "0" }, [
        h("div", { class: "progress-bar" }),
      ]),
      h("p", { class: "small muted", text: "" }),
    ]);
    const completionBox = h("div", {});
    const fileInput = h("input", {
      type: "file", multiple: true, accept: ".pdf,.jpg,.jpeg,.png,.webp,application/pdf,image/jpeg,image/png,image/webp",
      class: "sr-only", "aria-label": "Selecionar documentos",
    });
    const cameraInput = h("input", {
      type: "file", accept: "image/*", capture: "environment", class: "sr-only", "aria-label": "Fotografar documento",
    });

    const modeInputs = {};
    const PRESETS = [
      ["auto", "Deixar o sistema decidir", "O sistema identifica as colunas e os lançamentos. Na dúvida, fique nesta opção.", { mode: "auto", rowLayout: "multiple", columns: [] }],
      ["extrato", "Extrato bancário", "Colunas Data, Descrição, Valor e Saldo, uma linha por lançamento.", { mode: "custom", rowLayout: "multiple", columns: ["Data", "Descrição", "Valor", "Saldo"] }],
      ["nota", "Nota / cupom", "Colunas Código, Produto, Quantidade, Preço unitário e Total, uma linha por item.", { mode: "custom", rowLayout: "multiple", columns: ["Código", "Produto", "Quantidade", "Preço unitário", "Total"] }],
      ["recibo", "Recibo", "Uma linha por documento, com cliente, valor e data. Sem tabela de itens.", { mode: "standard", rowLayout: "single", columns: [] }],
      ["fatura", "Fatura", "Colunas Data, Descrição e Valor, uma linha por compra.", { mode: "custom", rowLayout: "multiple", columns: ["Data", "Descrição", "Valor"] }],
      ["empresa", "Formato da empresa…", "Use um formato salvo pelo gerente ou defina as colunas exatamente.", { mode: "custom", rowLayout: "multiple", columns: null }],
    ];
    local.preset = "auto";
    const presetHint = h("p", { class: "preset-hint", text: PRESETS[0][2] });
    const presetChips = h("div", { class: "preset-chips", role: "radiogroup", "aria-label": "O que você está enviando" },
      PRESETS.map(([value, label, hint, config]) => {
        const input = h("input", { type: "radio", name: "preset", value, class: "sr-only" });
        input.checked = value === "auto";
        modeInputs[value] = input;
        const chip = h("label", { class: `preset-chip${input.checked ? " selected" : ""}` }, [input, label]);
        input.addEventListener("change", () => {
          local.preset = value;
          local.mode = config.mode;
          local.rowLayout = config.rowLayout;
          if (config.columns) columnsTextarea.value = config.columns.join("\n");
          presetHint.textContent = hint;
          document.querySelectorAll(".preset-chip").forEach((item) => item.classList.remove("selected"));
          chip.classList.add("selected");
          syncMode();
        });
        return chip;
      }));

    const rowInputs = {};
    const rowSegmented = h("div", { class: "segmented", role: "radiogroup", "aria-label": "Quantidade de linhas por arquivo" },
      [["multiple", "Vários lançamentos"], ["single", "Um resumo por documento"]].map(([value, label]) => {
        const input = h("input", { type: "radio", name: "row-layout", value });
        input.checked = local.rowLayout === value;
        rowInputs[value] = input;
        input.addEventListener("change", () => { local.rowLayout = value; });
        return h("label", {}, [input, h("span", { text: label })]);
      }));

    const columnsSection = h("div", { class: "section-block" }, [
      h("div", { class: "section-title" }, [
        h("div", {}, [h("h3", { text: "Suas colunas" }), h("p", { text: "Escolha um formato salvo ou escreva as colunas, uma por linha." })]),
        isAdmin() ? button("Salvar como formato", "btn btn-secondary btn-sm", saveAsTemplate, "plus") : null,
      ]),
      h("div", { class: "form-grid" }, [
        field("Formato salvo", templateSelect, templates.length ? "Formatos criados pelo gerente para os documentos mais comuns." : "Nenhum formato salvo ainda. Defina as colunas abaixo."),
        h("div", { class: "field" }, [
          h("span", { class: "field-label", text: "Cada documento gera" }),
          rowSegmented,
          h("small", { class: "field-hint", text: "Extratos e notas geram vários lançamentos. Recibos geram um resumo." }),
        ]),
      ]),
      h("div", { class: "field", style: "margin-top:16px" }, [
        h("label", { for: "columnsTextarea", text: "Colunas" }),
        columnsTextarea,
        columnsCount,
      ]),
    ]);
    columnsTextarea.id = "columnsTextarea";

    const dropzone = h("div", {
      class: "dropzone", tabindex: "0", role: "button",
      "aria-label": "Selecionar ou arrastar documentos para extração",
      onclick: (event) => { if (!event.target.closest("button")) fileInput.click(); },
      onkeydown: (event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); fileInput.click(); } },
    }, [
      h("div", { class: "dropzone-icon" }, [icon("upload")]),
      h("h3", { text: "Arraste os documentos para cá" }),
      h("p", { text: "PDF, JPG, PNG ou WebP de até 10 MB por arquivo. Você pode enviar vários de uma vez; eles serão processados um por um no mesmo lote." }),
      h("div", { class: "button-row", style: "justify-content:center" }, [
        button("Selecionar arquivos", "btn btn-navy", (event) => { event.stopPropagation(); fileInput.click(); }, "file"),
        button("Usar câmera", "btn btn-secondary", (event) => { event.stopPropagation(); cameraInput.click(); }, "camera"),
      ]),
      fileInput,
      cameraInput,
    ]);
    ["dragenter", "dragover"].forEach((eventName) => dropzone.addEventListener(eventName, (event) => {
      event.preventDefault(); dropzone.classList.add("dragging");
    }));
    ["dragleave", "drop"].forEach((eventName) => dropzone.addEventListener(eventName, (event) => {
      event.preventDefault(); dropzone.classList.remove("dragging");
    }));
    dropzone.addEventListener("drop", (event) => addFiles(event.dataTransfer.files));
    fileInput.addEventListener("change", () => { addFiles(fileInput.files); fileInput.value = ""; });
    cameraInput.addEventListener("change", () => { addFiles(cameraInput.files); cameraInput.value = ""; });

    const startButton = button("Extrair e revisar", "btn btn-primary btn-lg", () => startQueue(false), "spark");
    const passwordWrap = h("div", { hidden: true }, [
      field("Senha dos PDFs", pdfPassword, "Aplicada aos PDFs protegidos deste envio e não armazenada."),
    ]);
    const passwordToggle = button("Meu PDF tem senha", "btn btn-ghost btn-sm", () => {
      passwordWrap.hidden = !passwordWrap.hidden;
      if (!passwordWrap.hidden) pdfPassword.focus();
    });
    const formCard = h("section", { class: "card card-pad" }, [
      h("div", { class: "section-block" }, [
        h("div", { class: "section-title" }, [
          h("div", {}, [h("h3", { text: "Envie os documentos" }), h("p", { text: "Nada é enviado até você clicar em extrair." })]),
        ]),
        dropzone,
        queueList,
        h("div", { style: "margin-top:10px" }, [passwordToggle, passwordWrap]),
      ]),
      h("div", { class: "section-block" }, [
        h("div", { class: "section-title" }, [
          h("div", {}, [h("h3", { text: "O que você está enviando?" }), h("p", { text: "O formato define as colunas e as linhas. Você confere tudo antes de aprovar." })]),
        ]),
        presetChips,
        presetHint,
      ]),
      columnsSection,
      h("div", { class: "section-block" }, [
        privacyBox,
        h("small", { class: "field-hint", id: "privacyHint" }),
        h("div", { style: "margin-top:18px" }, [progressWrap]),
        h("div", { style: "margin-top:14px" }, [completionBox]),
        h("div", { class: "button-row", style: "margin-top:18px;justify-content:flex-end" }, [
          button("Limpar fila", "btn btn-ghost", clearQueue),
          startButton,
        ]),
      ]),
    ]);

    const engineCard = h("aside", { class: "card card-pad side-note" }, [
      h("p", { class: "eyebrow", text: "Como funciona" }),
      h("h3", { text: "Você confere antes de aprovar" }),
      h("p", { class: "muted", text: "Nada vai direto para a planilha. O que estiver duvidoso aparece destacado para você decidir." }),
      h("div", { class: "engine-summary" }, [
        h("div", { class: "engine-row" }, [
          h("span", { class: "engine-icon" }, [icon("spark")]),
          h("span", {}, [
            h("strong", { text: "Leitura automática" }),
            h("small", { text: system.geminiConfigured ? "Gemini lê o documento e monta a tabela" : "Gemini não confirmado neste servidor" }),
          ]),
        ]),
        h("div", { class: "engine-row" }, [
          h("span", { class: "engine-icon" }, [icon("shield")]),
          h("span", {}, [
            h("strong", { text: "Leitura de reserva" }),
            h("small", { text: system.tesseractAvailable === false ? "Não detectada neste servidor" : "Se a leitura automática falhar, o sistema tenta no próprio computador e sinaliza" }),
          ]),
        ]),
        h("div", { class: "engine-row" }, [
          h("span", { class: "engine-icon" }, [icon("eye")]),
          h("span", {}, [h("strong", { text: "Conferência humana" }), h("small", { text: "Documento original e dados lado a lado antes da planilha" })]),
        ]),
      ]),
      !system.available ? h("div", { style: "margin-top:14px" }, [
        alertBox("Não foi possível confirmar o estado da leitura automática. Se for pedida a confirmação de privacidade, ela aparece antes de continuar.", "warning"),
      ]) : null,
    ]);

    setView("nova", [
      pageHead("Nova extração", "Documento vira planilha conferida", "Envie, confira o que o sistema marcou e aprove. Só depois exporte."),
      steps(1),
      h("div", { class: "upload-layout" }, [formCard, engineCard]),
    ]);

    function syncColumnsCount() {
      const count = parseColumns(columnsTextarea.value).length;
      columnsCount.textContent = `${count} coluna(s) · uma por linha · máximo de 20.`;
    }
    columnsTextarea.addEventListener("input", syncColumnsCount);

    function syncMode() {
      columnsSection.hidden = local.preset !== "empresa";
      rowInputs.single.checked = local.rowLayout === "single";
      rowInputs.multiple.checked = local.rowLayout === "multiple";
      syncPrivacy();
      syncColumnsCount();
    }

    function syncPrivacy() {
      const hint = document.getElementById("privacyHint");
      if (!hint) return;
      if (system.available && system.geminiConfigured && !system.isFree && !local.privacyRequired) {
        privacyBox.hidden = true;
        hint.textContent = "Gemini pago detectado: confirmação adicional não é exigida.";
      } else if (local.privacyRequired) {
        privacyBox.hidden = false;
        hint.textContent = "Obrigatório neste ambiente antes do envio ao Gemini gratuito.";
      } else {
        privacyBox.hidden = false;
        hint.textContent = "Marque somente se os arquivos forem sintéticos ou anonimizados.";
      }
    }

    function applyTemplate(template) {
      if (!template) return;
      local.mode = "custom";
      local.preset = "empresa";
      Object.entries(modeInputs).forEach(([value, input]) => { input.checked = value === "empresa"; });
      document.querySelectorAll(".preset-chip").forEach((chip) => chip.classList.toggle("selected", chip.querySelector("input")?.value === "empresa"));
      presetHint.textContent = PRESETS.find(([value]) => value === "empresa")[2];
      columnsTextarea.value = (template.columns || []).join("\n");
      local.rowLayout = template.row_layout || "single";
      rowInputs.single.checked = local.rowLayout === "single";
      rowInputs.multiple.checked = local.rowLayout === "multiple";
      syncMode();
      toast(`Formato “${template.name}” aplicado.`, "success");
    }
    templateSelect.addEventListener("change", () => {
      applyTemplate(templates.find((item) => String(item.id) === templateSelect.value));
    });
    if (params.get("template")) {
      applyTemplate(templates.find((item) => String(item.id) === params.get("template")));
    }

    async function saveAsTemplate() {
      const columns = parseColumns(columnsTextarea.value);
      if (!columns.length) { toast("Informe ao menos uma coluna antes de salvar o modelo.", "warning"); columnsTextarea.focus(); return; }
      const nameInput = textInput({ maxlength: "60", placeholder: "Ex.: Extrato bancário mensal" });
      const close = openModal({
        title: "Salvar formato de colunas",
        description: "Gerentes podem reutilizar este formato nas próximas extrações da equipe.",
        body: h("div", { class: "form" }, [
          field("Nome do formato", nameInput),
          h("div", { class: "column-tags" }, columns.map((column) => h("span", { class: "column-tag", text: column }))),
        ]),
        actions: [
          button("Cancelar", "btn btn-secondary", () => close()),
          button("Salvar formato", "btn btn-primary", async () => {
            const name = nameInput.value.trim();
            if (!name) { toast("Informe um nome para o modelo.", "warning"); nameInput.focus(); return; }
            try {
              const saved = await api.saveTemplate({ name, columns, row_layout: local.rowLayout });
              state.templates = null;
              close();
              toast("Formato salvo.", "success");
              if (saved?.id) navigate(`#nova?template=${encodeURIComponent(saved.id)}`);
            } catch (error) { toast(error.message, "error"); }
          }),
        ],
      });
    }

    function addFiles(fileList) {
      const allowed = /\.(pdf|jpe?g|png|webp)$/i;
      let rejected = 0;
      [...fileList].forEach((file) => {
        const duplicate = local.files.some((item) => item.file.name === file.name && item.file.size === file.size && item.status !== "error");
        if (!allowed.test(file.name) || file.size > 10 * 1024 * 1024 || duplicate) { rejected += 1; return; }
        local.files.push({ file, status: "waiting", documentId: null, error: "" });
      });
      if (rejected) toast(`${rejected} arquivo(s) ignorado(s): formato inválido, maior que 10 MB ou duplicado.`, "warning");
      local.completed = false;
      completionBox.replaceChildren();
      renderQueue();
    }

    function clearQueue() {
      if (local.processing) return;
      local.files = [];
      local.batchId = null;
      local.completed = false;
      progressWrap.hidden = true;
      completionBox.replaceChildren();
      renderQueue();
    }

    function renderQueue() {
      if (!local.files.length) {
        queueList.replaceChildren(h("p", { class: "small muted", text: "Nenhum arquivo na fila." }));
        startButton.disabled = true;
        startButton.querySelector("span:last-child").textContent = "Extrair e revisar";
        return;
      }
      const labels = { waiting: "Aguardando", working: "Extraindo…", done: "Concluído", error: "Falhou" };
      queueList.replaceChildren(...local.files.map((item, index) => h("div", { class: "queue-item" }, [
        h("span", { class: "file-icon" }, [icon("file")]),
        h("span", { class: "queue-copy" }, [
          h("strong", { text: item.file.name }),
          h("small", { class: item.error ? "queue-error" : "", text: item.error || `${formatBytes(item.file.size)} · ${item.file.type || "arquivo"}` }),
        ]),
        h("span", { class: `queue-status ${item.status}`, text: labels[item.status] }),
        item.documentId ? linkButton("Revisar", `#revisar?id=${encodeURIComponent(item.documentId)}`, "btn btn-secondary btn-sm", "eye") : null,
        !local.processing && item.status !== "done"
          ? h("button", { type: "button", class: "mini-button danger", "aria-label": `Remover ${item.file.name}`, onclick: () => { local.files.splice(index, 1); renderQueue(); } }, [icon("x")])
          : null,
      ])));
      const pending = local.files.filter((item) => ["waiting", "error"].includes(item.status)).length;
      startButton.disabled = local.processing || pending === 0;
      startButton.querySelector("span:last-child").textContent = local.processing
        ? "Extraindo…"
        : local.files.some((item) => item.status === "error") ? "Tentar novamente" : "Extrair documentos";
    }

    async function startQueue() {
      const columns = parseColumns(columnsTextarea.value);
      if (local.mode === "custom" && !columns.length) {
        toast("Defina ao menos uma coluna ou escolha extrair automaticamente.", "warning");
        columnsTextarea.focus();
        return;
      }
      if (local.privacyRequired && !privacyCheckbox.checked) {
        toast("Confirme que os documentos são sintéticos ou anonimizados para usar o Gemini gratuito.", "warning");
        privacyCheckbox.focus();
        return;
      }
      if (!local.batchId) local.batchId = makeUuid();
      local.processing = true;
      local.completed = false;
      completionBox.replaceChildren();
      progressWrap.hidden = false;
      renderQueue();

      const progress = progressWrap.querySelector(".progress");
      const bar = progressWrap.querySelector(".progress-bar");
      const progressText = progressWrap.querySelector("p");
      const total = local.files.length;
      let stoppedForPrivacy = false;

      for (const item of local.files) {
        if (item.status === "done") continue;
        item.status = "working";
        item.error = "";
        renderQueue();
        const finishedBefore = local.files.filter((entry) => ["done", "error"].includes(entry.status)).length;
        progressText.textContent = `Extraindo ${item.file.name} (${finishedBefore + 1} de ${total})…`;
        try {
          const documentData = item.documentId
            ? await api.reextractDocument(item.documentId, {
                document_type: "generico",
                confirm_free_tier_privacy: privacyCheckbox.checked,
                extraction_mode: local.mode,
                requested_columns: local.mode === "custom" ? columns : [],
                row_layout: local.mode === "standard" ? "single" : local.rowLayout,
                use_local_fallback: false,
                preserve_manual_corrections: true,
              })
            : await api.uploadDocument(item.file, {
            confirmFreeTierPrivacy: privacyCheckbox.checked,
            extractionMode: local.mode,
            requestedColumns: local.mode === "custom" ? columns : [],
            rowLayout: local.mode === "standard" ? "single" : local.rowLayout,
            pdfPassword: pdfPassword.value || undefined,
            batchId: local.batchId,
          });
          item.status = "done";
          item.documentId = documentData.id;
          item.document = documentData;
        } catch (error) {
          item.status = "error";
          item.error = error.message;
          item.documentId = error.documentId || item.documentId;
          if (error.status === 428) {
            local.privacyRequired = true;
            syncPrivacy();
            stoppedForPrivacy = true;
          }
        }
        const finished = local.files.filter((entry) => ["done", "error"].includes(entry.status)).length;
        const percent = Math.round((finished / total) * 100);
        bar.style.width = `${percent}%`;
        progress.setAttribute("aria-valuenow", String(percent));
        renderQueue();
        if (stoppedForPrivacy) break;
      }

      local.processing = false;
      local.completed = true;
      state.dashboard = null;
      refreshPendingCount();
      const successes = local.files.filter((item) => item.status === "done" && item.documentId);
      const failures = local.files.filter((item) => item.status === "error");
      progressText.textContent = `${successes.length} concluído(s), ${failures.length} com falha, ${local.files.length - successes.length - failures.length} aguardando.`;
      renderQueue();

      if (stoppedForPrivacy) {
        completionBox.replaceChildren(alertBox("A API exigiu a confirmação de privacidade do Gemini gratuito. Marque a confirmação e tente novamente.", "warning"));
        privacyCheckbox.focus();
        return;
      }
      if (successes.length && !failures.length) {
        completionBox.replaceChildren(alertBox("Extração concluída. Abrindo o primeiro documento para revisão…", "success"));
        window.setTimeout(() => {
          if (token === state.routeToken) navigate(`#revisar?id=${encodeURIComponent(successes[0].documentId)}`);
        }, 650);
      } else if (successes.length) {
        completionBox.replaceChildren(h("div", { class: "alert alert-warning" }, [
          icon("alert"),
          h("p", { text: "Parte do lote foi extraída. Você pode revisar os concluídos ou tentar novamente os que falharam." }),
          linkButton("Revisar primeiro", `#revisar?id=${encodeURIComponent(successes[0].documentId)}`, "btn btn-primary btn-sm", "eye"),
        ]));
      } else {
        completionBox.replaceChildren(alertBox("Nenhum documento foi extraído. Confira os erros na fila e tente novamente.", "danger"));
      }
    }

    syncMode();
    renderQueue();
  }


  window.SedaScreens = window.SedaScreens || {};
  window.SedaScreens.renderNova = renderNova;
})();
