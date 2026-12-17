/* S.E.D.A. — tela: Equipe. Registra renderEquipe em window.SedaScreens. */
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
    selectInput,
    badge,
    alertBox,
    emptyState,
    loadingState,
    pageHead,
    toast,
    openModal,
    confirmModal,
    formatDate,
    roleLabel,
    isSuperAdmin,
    listFromResponse,
    setView,
  } = window.SedaCore;

  /* ---------- Equipe ---------- */
  function generateTemporaryPassword() {
    const alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789!@#$%";
    const values = new Uint32Array(16);
    crypto.getRandomValues(values);
    return [...values].map((value) => alphabet[value % alphabet.length]).join("");
  }

  function showTemporaryPassword(userName, password) {
    const code = h("code", { text: password });
    const close = openModal({
      title: "Senha temporária criada",
      description: `Entregue esta senha para ${userName} por um canal seguro. Ela não será mostrada novamente e precisará ser trocada no primeiro acesso.`,
      body: h("div", { class: "grid" }, [
        h("div", { class: "secret-box" }, [
          code,
          button("Copiar", "btn btn-secondary btn-sm", async () => {
            try { await navigator.clipboard.writeText(password); toast("Senha copiada.", "success"); }
            catch { toast("Não foi possível copiar automaticamente. Selecione a senha manualmente.", "warning"); }
          }, "copy"),
        ]),
        alertBox("Não envie a senha junto com o e-mail de acesso no mesmo canal, se puder evitar.", "warning"),
      ]),
      actions: [button("Entendi", "btn btn-primary", () => close())],
    });
  }

  async function renderEquipe(params, token) {
    if (!isSuperAdmin()) {
      setView("equipe", [
        pageHead("Equipe", "Acesso restrito", "Somente o Super Admin gerencia usuários e papéis."),
        h("section", { class: "card" }, [emptyState("Sem permissão", "Seu papel atual não permite abrir esta área.", linkButton("Voltar para extrações", "#extracoes", "btn btn-primary"))]),
      ]);
      return;
    }
    setView("equipe", [loadingState("Carregando equipe…")]);
    let users;
    try { users = listFromResponse(await api.users()); }
    catch (error) {
      if (token === state.routeToken) setView("equipe", [alertBox(error.message, "danger")]);
      return;
    }
    if (token !== state.routeToken) return;

    const searchInput = textInput({ type: "search", placeholder: "Nome ou e-mail" });
    const roleSelect = selectInput([["", "Todos os papéis"], ["super_admin", "Super Admin"], ["admin", "Admin"], ["user", "Usuário"]], "");
    const tableHost = h("div", {});

    setView("equipe", [
      pageHead("Equipe", "Usuários e acessos", "Crie contas para a empresa, ajuste papéis e emita senhas temporárias.", [
        button("Novo usuário", "btn btn-primary", () => userForm(), "plus"),
      ]),
      h("section", { class: "card" }, [
        h("div", { class: "toolbar" }, [
          h("div", { class: "field search-field" }, [h("label", { for: "userSearch", text: "Buscar" }), searchInput]),
          field("Papel", roleSelect),
        ]),
        tableHost,
      ]),
    ]);
    searchInput.id = "userSearch";

    function userForm(existing = null) {
      const nameInput = textInput({ value: existing?.name || "", maxlength: "120", autocomplete: "name" });
      const emailInput = textInput({ type: "email", value: existing?.email || "", maxlength: "254", autocomplete: "email" });
      const roleInput = selectInput([["user", "Usuário"], ["admin", "Admin"], ["super_admin", "Super Admin"]], existing?.role || "user");
      const activeCheckbox = h("input", { type: "checkbox", checked: existing ? Boolean(existing.is_active) : true });
      const passwordInput = textInput({ value: existing ? "" : generateTemporaryPassword(), autocomplete: "off" });
      const close = openModal({
        title: existing ? "Editar usuário" : "Novo usuário",
        description: existing ? "Alterar papel ou desativar encerra as sessões atuais desse usuário." : "A senha temporária será mostrada uma vez após a criação.",
        wide: true,
        body: h("div", { class: "form" }, [
          h("div", { class: "form-grid" }, [
            field("Nome", nameInput),
            field("E-mail de acesso", emailInput),
            field("Papel", roleInput),
            existing ? h("label", { class: "checkbox-row" }, [
              activeCheckbox,
              h("span", {}, [h("strong", { text: "Conta ativa" }), h("small", { text: "Desative para bloquear o acesso sem excluir o histórico." })]),
            ]) : h("div", { class: "field" }, [
              h("label", { for: "temporaryPassword", text: "Senha temporária" }),
              h("div", { class: "button-row", style: "flex-wrap:nowrap" }, [
                passwordInput,
                button("Gerar", "btn btn-secondary", () => { passwordInput.value = generateTemporaryPassword(); }, "refresh"),
              ]),
              h("small", { class: "field-hint", text: "Mínimo de 10 caracteres. Será trocada no primeiro acesso." }),
            ]),
          ]),
        ]),
        actions: [
          button("Cancelar", "btn btn-secondary", () => close()),
          button(existing ? "Salvar alterações" : "Criar usuário", "btn btn-primary", async () => {
            const name = nameInput.value.trim();
            const email = emailInput.value.trim().toLowerCase();
            if (!name || !email || !emailInput.checkValidity()) { toast("Informe nome e e-mail válido.", "warning"); return; }
            if (!existing && passwordInput.value.length < 10) { toast("A senha temporária precisa ter pelo menos 10 caracteres.", "warning"); return; }
            try {
              if (existing) {
                await api.updateUser(existing.id, { name, email, role: roleInput.value, is_active: activeCheckbox.checked });
                toast("Usuário atualizado.", "success");
                close();
              } else {
                const created = await api.createUser({ name, email, password: passwordInput.value, role: roleInput.value });
                const temporaryPassword = passwordInput.value;
                close();
                showTemporaryPassword(created?.name || name, temporaryPassword);
                toast("Usuário criado.", "success");
              }
              users = listFromResponse(await api.users());
              renderTable();
            } catch (error) { toast(error.message, "error"); }
          }),
        ],
      });
      passwordInput.id = "temporaryPassword";
    }

    function renderTable() {
      const term = searchInput.value.trim().toLocaleLowerCase("pt-BR");
      const visible = users.filter((user) => {
        if (roleSelect.value && user.role !== roleSelect.value) return false;
        return !term || `${user.name} ${user.email}`.toLocaleLowerCase("pt-BR").includes(term);
      });
      if (!visible.length) {
        tableHost.replaceChildren(emptyState("Nenhum usuário encontrado", "Ajuste a busca ou crie uma nova conta."));
        return;
      }
      tableHost.replaceChildren(h("div", { class: "table-wrap" }, [
        h("table", { class: "table" }, [
          h("thead", {}, [h("tr", {}, [
            h("th", { scope: "col", text: "Usuário" }),
            h("th", { scope: "col", text: "Papel" }),
            h("th", { scope: "col", text: "Estado" }),
            h("th", { scope: "col", text: "Último acesso" }),
            h("th", { scope: "col", style: "text-align:right", text: "Ações" }),
          ])]),
          h("tbody", {}, visible.map((user) => {
            const isSelf = String(user.id) === String(state.user?.id);
            return h("tr", {}, [
              h("td", { class: "primary-cell" }, [user.name, h("span", { class: "sub-cell", text: user.email })]),
              h("td", {}, [badge(roleLabel(user.role), user.role === "super_admin" ? "badge-gemini" : "")]),
              h("td", {}, [
                badge(user.is_active ? "Ativo" : "Desativado", user.is_active ? "badge-approved" : "badge-rejected"),
                user.must_change_password ? h("span", { class: "sub-cell", text: "Senha temporária pendente" }) : null,
              ]),
              h("td", { text: user.last_login_at ? formatDate(user.last_login_at) : "Nunca acessou" }),
              h("td", {}, [h("div", { class: "row-actions" }, [
                button("Editar", "btn btn-secondary btn-sm", () => userForm(user), "edit"),
                button("Redefinir senha", "btn btn-ghost btn-sm", async () => {
                  if (!await confirmModal({
                    title: "Redefinir senha?",
                    message: `Uma nova senha temporária será criada para ${user.name} e as sessões atuais serão encerradas.`,
                    confirmLabel: "Redefinir",
                  })) return;
                  try {
                    const result = await api.resetUserPassword(user.id);
                    if (result?.temporary_password) showTemporaryPassword(user.name, result.temporary_password);
                    users = listFromResponse(await api.users());
                    renderTable();
                  } catch (error) { toast(error.message, "error"); }
                }, "key"),
                h("button", {
                  type: "button", class: "mini-button danger", disabled: isSelf,
                  title: isSelf ? "Você não pode excluir a própria conta" : "Excluir usuário",
                  "aria-label": `Excluir ${user.name}`,
                  onclick: async () => {
                    if (!await confirmModal({
                      title: "Excluir usuário?",
                      message: `${user.name} perderá o acesso. Documentos e modelos serão transferidos para você.`,
                      confirmLabel: "Excluir", danger: true,
                    })) return;
                    try {
                      await api.deleteUser(user.id);
                      users = listFromResponse(await api.users());
                      renderTable();
                      toast("Usuário excluído.", "success");
                    } catch (error) { toast(error.message, "error"); }
                  },
                }, [icon("trash")]),
              ])]),
            ]);
          })),
        ]),
      ]));
    }
    searchInput.addEventListener("input", renderTable);
    roleSelect.addEventListener("change", renderTable);
    renderTable();
  }


  window.SedaScreens = window.SedaScreens || {};
  window.SedaScreens.renderEquipe = renderEquipe;
})();
