/* S.E.D.A. — tela: Modelos. Registra renderModelos em window.SedaScreens. */
(() => {
  "use strict";

  const {
    api,
    view,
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
    emptyState,
    loadingState,
    pageHead,
    toast,
    confirmModal,
    isAdmin,
    parseColumns,
    setView,
    loadTemplates,
  } = window.SedaCore;

  /* ---------- Modelos ---------- */
  async function renderModelos(params, token) {
    setView("modelos", [loadingState("Carregando modelos…")]);
    let templates;
    try { templates = await loadTemplates(true); }
    catch (error) {
      if (token === state.routeToken) setView("modelos", [alertBox(error.message, "danger")]);
      return;
    }
    if (token !== state.routeToken) return;

    let editing = null;
    const searchInput = textInput({ type: "search", placeholder: "Buscar modelo ou coluna" });
    const nameInput = textInput({ maxlength: "60", placeholder: "Ex.: Nota de corretagem" });
    const columnsInput = textarea({ rows: 7, placeholder: "Operação\nMercado\nCódigo\nQuantidade\nPreço\nValor" });
    const layoutSelect = selectInput([["single", "Uma linha por arquivo"], ["multiple", "Várias linhas"]], "multiple");
    const formTitle = h("h3", { text: "Novo modelo" });
    const formHint = h("p", { class: "muted", text: "Modelos guardam colunas e formato de linhas para reutilizar na empresa." });
    const listHost = h("div", {});

    const formCard = h("section", { class: "card card-pad" }, [
      formTitle,
      formHint,
      isAdmin() ? h("div", { class: "form", style: "margin-top:16px" }, [
        field("Nome", nameInput),
        field("Colunas", columnsInput, "Uma por linha, máximo de 20."),
        field("Linhas", layoutSelect),
        h("div", { class: "button-row" }, [
          button("Salvar modelo", "btn btn-primary", saveTemplate, "check"),
          button("Cancelar edição", "btn btn-ghost", resetForm),
        ]),
      ]) : alertBox("Você pode aplicar os modelos existentes. Somente Admin e Super Admin criam ou alteram modelos.", "info"),
    ]);

    setView("modelos", [
      pageHead("Modelos", "Estruturas reutilizáveis", "Padronize as colunas dos documentos que a empresa recebe com frequência.", [
        linkButton("Nova extração", "#nova", "btn btn-primary", "plus"),
      ]),
      h("div", { class: "grid", style: "grid-template-columns:minmax(320px,.75fr) minmax(0,1.5fr);align-items:start" }, [
        formCard,
        h("div", { class: "grid" }, [
          h("section", { class: "card card-pad" }, [field("Buscar modelos", searchInput)]),
          listHost,
        ]),
      ]),
    ]);
    // Em telas menores o CSS de grid-2 não se aplica a este layout inline; ajusta pela largura.
    const layout = view.querySelector(".grid");
    const applyLayout = () => { if (layout) layout.style.gridTemplateColumns = window.innerWidth <= 1080 ? "1fr" : "minmax(320px,.75fr) minmax(0,1.5fr)"; };
    applyLayout();
    window.addEventListener("resize", applyLayout);
    state.cleanups.push(() => window.removeEventListener("resize", applyLayout));

    function resetForm() {
      editing = null;
      nameInput.value = "";
      columnsInput.value = "";
      layoutSelect.value = "multiple";
      formTitle.textContent = "Novo modelo";
      formHint.textContent = "Modelos guardam colunas e formato de linhas para reutilizar na empresa.";
    }

    async function saveTemplate() {
      const name = nameInput.value.trim();
      const columns = parseColumns(columnsInput.value);
      if (!name) { toast("Informe o nome do modelo.", "warning"); nameInput.focus(); return; }
      if (!columns.length) { toast("Informe ao menos uma coluna.", "warning"); columnsInput.focus(); return; }
      try {
        await api.saveTemplate({ name, columns, row_layout: layoutSelect.value });
        toast(editing && editing.name !== name ? "Modelo salvo com o novo nome." : "Modelo salvo.", "success");
        resetForm();
        templates = await loadTemplates(true);
        renderList();
      } catch (error) { toast(error.message, "error"); }
    }

    function renderList() {
      const term = searchInput.value.trim().toLocaleLowerCase("pt-BR");
      const visible = templates.filter((template) => !term ||
        `${template.name} ${(template.columns || []).join(" ")}`.toLocaleLowerCase("pt-BR").includes(term));
      if (!visible.length) {
        listHost.replaceChildren(h("section", { class: "card" }, [emptyState(
          templates.length ? "Nenhum modelo encontrado" : "Nenhum modelo cadastrado",
          templates.length ? "Tente outro termo de busca." : "Crie o primeiro modelo ou salve as colunas durante uma nova extração.",
        )]));
        return;
      }
      listHost.replaceChildren(h("div", { class: "template-grid" }, visible.map((template) =>
        h("article", { class: "card template-card" }, [
          h("div", {}, [
            h("h3", { text: template.name }),
            h("p", { class: "small muted", style: "margin:4px 0 0", text: `${template.row_layout === "multiple" ? "Várias linhas" : "Uma linha por arquivo"}${template.owner_name ? ` · por ${template.owner_name}` : ""}` }),
          ]),
          h("div", { class: "column-tags" }, (template.columns || []).map((column) => h("span", { class: "column-tag", text: column }))),
          h("div", { class: "button-row" }, [
            linkButton("Usar modelo", `#nova?template=${encodeURIComponent(template.id)}`, "btn btn-primary btn-sm", "spark"),
            isAdmin() ? button("Editar", "btn btn-secondary btn-sm", () => {
              editing = template;
              nameInput.value = template.name;
              columnsInput.value = (template.columns || []).join("\n");
              layoutSelect.value = template.row_layout || "single";
              formTitle.textContent = "Editar modelo";
              formHint.textContent = "Salvar com o mesmo nome atualiza o modelo. Alterar o nome cria um novo modelo.";
              nameInput.focus();
              formCard.scrollIntoView({ behavior: "smooth", block: "start" });
            }, "edit") : null,
            isAdmin() ? h("button", {
              type: "button", class: "mini-button danger", "aria-label": `Excluir modelo ${template.name}`,
              onclick: async () => {
                if (!await confirmModal({ title: "Excluir modelo?", message: `O modelo “${template.name}” será removido. Extrações já feitas não mudam.`, confirmLabel: "Excluir", danger: true })) return;
                try {
                  await api.deleteTemplate(template.id);
                  templates = await loadTemplates(true);
                  renderList();
                  toast("Modelo excluído.", "success");
                } catch (error) { toast(error.message, "error"); }
              },
            }, [icon("trash")]) : null,
          ]),
        ]))));
    }
    searchInput.addEventListener("input", renderList);
    renderList();
  }


  window.SedaScreens = window.SedaScreens || {};
  window.SedaScreens.renderModelos = renderModelos;
})();
