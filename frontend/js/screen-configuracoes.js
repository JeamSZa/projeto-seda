/* S.E.D.A. — tela: Configurações. Registra renderConfiguracoes em window.SedaScreens. */
(() => {
  "use strict";

  const {
    api,
    session,
    state,
    h,
    icon,
    button,
    field,
    textInput,
    selectInput,
    alertBox,
    loadingState,
    pageHead,
    toast,
    roleLabel,
    loadSystemStatus,
    setView,
    renderNotifications,
    requestRender,
  } = window.SedaCore;

  /* ---------- Configurações ---------- */
  async function renderConfiguracoes(params, token) {
    setView("configuracoes", [loadingState("Carregando configurações…")]);
    const system = await loadSystemStatus(true);
    if (token !== state.routeToken) return;
    const user = state.user || {};
    const preferences = session.getPreferences();

    const currentPassword = textInput({ type: "password", autocomplete: "current-password" });
    const newPassword = textInput({ type: "password", autocomplete: "new-password", minlength: "10", maxlength: "72" });
    const confirmPassword = textInput({ type: "password", autocomplete: "new-password" });
    const notificationsCheckbox = h("input", { type: "checkbox", checked: preferences.notifications });
    const processingCheckbox = h("input", { type: "checkbox", checked: preferences.processingNotifications });
    const rejectCheckbox = h("input", { type: "checkbox", checked: preferences.confirmationBeforeReject });
    const pageSizeSelect = selectInput([["10", "10 por página"], ["20", "20 por página"], ["50", "50 por página"], ["100", "100 por página"]], String(preferences.pageSize));

    function preferenceRow(checkbox, title, description) {
      return h("label", { class: "checkbox-row" }, [
        checkbox,
        h("span", {}, [h("strong", { text: title }), h("small", { text: description })]),
      ]);
    }

    setView("configuracoes", [
      pageHead("Configurações", "Conta e preferências", "Ajustes pessoais ficam neste navegador. Papéis e acessos são gerenciados pelo Super Admin."),
      h("div", { class: "settings-grid" }, [
        h("div", { class: "grid" }, [
          h("section", { class: "card card-pad" }, [
            h("h3", { text: "Minha conta" }),
            h("dl", { class: "detail-list", style: "margin-top:12px" }, [
              h("div", {}, [h("dt", { text: "Nome" }), h("dd", { text: user.name || "—" })]),
              h("div", {}, [h("dt", { text: "E-mail" }), h("dd", { text: user.email || "—" })]),
              h("div", {}, [h("dt", { text: "Papel" }), h("dd", { text: roleLabel(user.role) })]),
            ]),
          ]),
          h("section", { class: "card card-pad" }, [
            h("h3", { text: "Alterar senha" }),
            h("p", { class: "muted", text: "Use pelo menos 10 caracteres. A senha atual é exigida." }),
            h("form", {
              class: "form", style: "margin-top:16px",
              onsubmit: async (event) => {
                event.preventDefault();
                if (!currentPassword.value) { toast("Informe a senha atual.", "warning"); return; }
                if (newPassword.value.length < 10) { toast("A nova senha precisa ter pelo menos 10 caracteres.", "warning"); return; }
                if (newPassword.value !== confirmPassword.value) { toast("A confirmação não confere.", "warning"); return; }
                try {
                  const result = await api.changePassword(currentPassword.value, newPassword.value);
                  if (result?.access_token) session.updateToken(result.access_token);
                  currentPassword.value = ""; newPassword.value = ""; confirmPassword.value = "";
                  toast("Senha alterada com sucesso.", "success");
                } catch (error) { toast(error.message, "error"); }
              },
            }, [
              field("Senha atual", currentPassword),
              field("Nova senha", newPassword),
              field("Confirmar nova senha", confirmPassword),
              h("button", { type: "submit", class: "btn btn-primary" }, [icon("key"), h("span", { text: "Alterar senha" })]),
            ]),
          ]),
        ]),
        h("div", { class: "grid" }, [
          h("section", { class: "card card-pad" }, [
            h("h3", { text: "Preferências neste navegador" }),
            h("div", { class: "preference-list", style: "margin-top:16px" }, [
              preferenceRow(notificationsCheckbox, "Mostrar notificações", "Exibe o contador de avisos não lidos no sino."),
              preferenceRow(processingCheckbox, "Avisos de processamento", "Mantém alertas de extração concluída, fallback e falhas."),
              preferenceRow(rejectCheckbox, "Confirmar antes de rejeitar", "Pede uma confirmação extra ao rejeitar documentos."),
              field("Documentos por página", pageSizeSelect),
              button("Salvar preferências", "btn btn-primary", () => {
                session.savePreferences({
                  notifications: notificationsCheckbox.checked,
                  processingNotifications: processingCheckbox.checked,
                  confirmationBeforeReject: rejectCheckbox.checked,
                  pageSize: Number(pageSizeSelect.value),
                });
                renderNotifications();
                toast("Preferências salvas neste navegador.", "success");
              }, "check"),
            ]),
          ]),
          h("section", { class: "card card-pad" }, [
            h("div", { class: "section-title" }, [
              h("div", {}, [h("h3", { text: "Estado do sistema" }), h("p", { text: "Gemini principal e Tesseract como reserva." })]),
              button("Atualizar", "btn btn-ghost btn-sm", () => requestRender(), "refresh"),
            ]),
            system.available ? h("dl", { class: "detail-list" }, [
              h("div", {}, [h("dt", { text: "Gemini" }), h("dd", { text: system.geminiConfigured ? "Configurado" : "Não configurado" })]),
              h("div", {}, [h("dt", { text: "Nível" }), h("dd", { text: system.isFree ? "Gratuito" : system.tier || "Não informado" })]),
              h("div", {}, [h("dt", { text: "Modelo" }), h("dd", { text: system.model || "Não informado" })]),
              h("div", {}, [h("dt", { text: "Tesseract" }), h("dd", { text: system.tesseractAvailable === null ? "Não informado" : system.tesseractAvailable ? "Disponível" : "Indisponível" })]),
              h("div", {}, [h("dt", { text: "Banco de dados" }), h("dd", { text: typeof system.database === "string" ? system.database : "Não informado" })]),
              h("div", {}, [h("dt", { text: "API" }), h("dd", { text: api.baseUrl })]),
            ]) : alertBox("A rota de estado do sistema ainda não respondeu. O restante da interface continua disponível.", "warning"),
            system.isFree ? h("div", { style: "margin-top:14px" }, [
              alertBox("No Gemini gratuito, envie somente documentos sintéticos ou anonimizados. Para documentos reais da empresa, use o nível pago.", "warning"),
            ]) : null,
          ]),
          h("section", { class: "card card-pad" }, [
            h("h3", { text: "Sessão" }),
            h("p", { class: "muted", text: "O acesso fica somente nesta aba. Ao sair, será necessário entrar novamente." }),
            button("Sair do S.E.D.A.", "btn btn-danger-soft", () => {
              session.clearSession();
              window.location.replace("./index.html");
            }),
          ]),
        ]),
      ]),
    ]);
  }


  window.SedaScreens = window.SedaScreens || {};
  window.SedaScreens.renderConfiguracoes = renderConfiguracoes;
})();
