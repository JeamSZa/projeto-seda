/* S.E.D.A. — inicialização e roteamento.
   Núcleo em core.js; telas em screen-*.js (window.SedaScreens). */
(() => {
  "use strict";

  const {
    api,
    session,
    state,
    h,
    button,
    linkButton,
    alertBox,
    pageHead,
    toast,
    loadSystemStatus,
    renderShellUser,
    parseRoute,
    cleanupView,
    setView,
    closeSidebar,
    refreshPendingCount,
    renderNotifications,
    loadNotifications,
    toggleNotifications,
    setRouteRenderer,
  } = window.SedaCore;
  const screens = window.SedaScreens;

  /* ---------- Inicialização ---------- */
  async function renderRoute() {
    const { route, params } = parseRoute();
    const token = ++state.routeToken;
    cleanupView();
    toggleNotifications(false);
    try {
      if (route === "nova") await screens.renderNova(params, token);
      else if (route === "revisar") await screens.renderRevisar(params, token);
      else if (route === "modelos") await screens.renderModelos(params, token);
      else if (route === "equipe") await screens.renderEquipe(params, token);
      else if (route === "historico") await screens.renderHistorico(params, token);
      else if (route === "configuracoes") await screens.renderConfiguracoes(params, token);
      else await screens.renderExtracoes(params, token);
    } catch (error) {
      if (token !== state.routeToken) return;
      setView(route, [
        pageHead("S.E.D.A.", "Algo não carregou", "Confira se o backend está em execução e tente novamente."),
        h("section", { class: "card card-pad" }, [
          alertBox(error.message || "Erro inesperado.", "danger"),
          h("div", { class: "button-row", style: "margin-top:16px" }, [
            button("Tentar novamente", "btn btn-primary", () => renderRoute(), "refresh"),
            linkButton("Ir para extrações", "#extracoes", "btn btn-secondary"),
          ]),
        ]),
      ]);
    }
  }

  async function init() {
    if (!session.getToken()) {
      window.location.replace("./index.html");
      return;
    }
    renderShellUser();
    document.getElementById("logoutButton").addEventListener("click", () => {
      session.clearSession();
      window.location.replace("./index.html");
    });
    const menuButton = document.getElementById("menuButton");
    menuButton.addEventListener("click", () => {
      const sidebar = document.getElementById("sidebar");
      const open = !sidebar.classList.contains("open");
      sidebar.classList.toggle("open", open);
      document.getElementById("sidebarScrim").hidden = !open;
      menuButton.setAttribute("aria-expanded", String(open));
    });
    document.getElementById("sidebarScrim").addEventListener("click", closeSidebar);
    document.getElementById("notificationButton").addEventListener("click", (event) => {
      event.stopPropagation();
      toggleNotifications();
    });
    document.getElementById("notificationPanel").addEventListener("click", (event) => event.stopPropagation());
    document.addEventListener("click", () => toggleNotifications(false));
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") { toggleNotifications(false); closeSidebar(); }
    });
    document.getElementById("markAllNotifications").addEventListener("click", async () => {
      try {
        await api.markAllNotificationsRead();
        state.notifications.forEach((item) => { item.read_at = item.read_at || new Date().toISOString(); });
        state.unreadCount = 0;
        renderNotifications();
      } catch (error) { toast(error.message, "error"); }
    });
    window.addEventListener("hashchange", renderRoute);
    window.addEventListener("beforeunload", (event) => {
      if (!state.reviewDirty) return;
      event.preventDefault();
      event.returnValue = "";
    });

    try {
      const user = await api.me();
      state.user = user;
      session.updateUser(user);
      renderShellUser();
      if (user.must_change_password) {
        window.location.replace("./index.html");
        return;
      }
    } catch (error) {
      if (error.status === 401) return;
      toast("Não foi possível confirmar a sessão com a API. Verifique o backend.", "warning");
    }

    loadSystemStatus();
    loadNotifications();
    refreshPendingCount();
    if (!window.location.hash) history.replaceState(null, "", "#extracoes");
    renderRoute();
  }

  setRouteRenderer(renderRoute);
  init();
})();
