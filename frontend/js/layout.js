(() => {
    const app = document.querySelector(".app-container");
    const main = app && app.querySelector("main");
    const menuToggle = document.getElementById("menuToggle");

    if (!app || !main || !menuToggle) {
        throw new Error("Não foi possível inicializar a navegação do S.E.D.A.");
    }

    const activePage = document.body.dataset.page;
    const sidebar = document.createElement("aside");
    sidebar.className = "sidebar";
    sidebar.id = "sidebar";
    sidebar.setAttribute("aria-label", "Navegação principal");
    sidebar.innerHTML = `
        <div class="sidebar-brand">
            <div class="brand-symbol"><i class="bi bi-buildings-fill"></i></div>
            <div class="brand-info">
                <h2>S.E.D.A.</h2>
                <span>Gestão documental inteligente</span>
            </div>
        </div>
        <div class="menu-section-title">MENU PRINCIPAL</div>
        <nav class="sidebar-nav">
            <a href="./dashboard.html" class="nav-item${activePage === "dashboard" ? " active" : ""}"${activePage === "dashboard" ? ' aria-current="page"' : ""}>
                <i class="bi bi-grid-1x2-fill"></i>
                <span>Dashboard</span>
            </a>
            <a href="./documentos.html" class="nav-item${activePage === "documentos" ? " active" : ""}"${activePage === "documentos" ? ' aria-current="page"' : ""}>
                <i class="bi bi-folder2-open"></i>
                <span>Documentos</span>
                <span class="nav-number" id="menuDocumentCount">—</span>
            </a>
            <a href="./conferencia.html" class="nav-item${activePage === "conferencia" ? " active" : ""}"${activePage === "conferencia" ? ' aria-current="page"' : ""}>
                <i class="bi bi-clipboard-check"></i>
                <span>Conferência</span>
                <span class="nav-number" id="sidebarPending">—</span>
            </a>
            <a href="./historico.html" class="nav-item${activePage === "historico" ? " active" : ""}"${activePage === "historico" ? ' aria-current="page"' : ""}>
                <i class="bi bi-clock-history"></i>
                <span>Histórico</span>
            </a>
            <a href="./relatorios.html" class="nav-item${activePage === "relatorios" ? " active" : ""}"${activePage === "relatorios" ? ' aria-current="page"' : ""}>
                <i class="bi bi-file-earmark-bar-graph"></i>
                <span>Relatórios</span>
            </a>
        </nav>
        <div class="menu-section-title settings-title">CONFIGURAÇÕES</div>
        <nav class="sidebar-nav">
            <a href="./configuracoes.html" class="nav-item${activePage === "configuracoes" ? " active" : ""}"${activePage === "configuracoes" ? ' aria-current="page"' : ""}>
                <i class="bi bi-gear"></i>
                <span>Configurações</span>
            </a>
        </nav>
        <div class="sidebar-bottom">
            <div class="company-mini">
                <i class="bi bi-shield-check"></i>
                <div>
                    <strong>OTPRO CAPITAL</strong>
                    <span>SOFIPE CORRETORA</span>
                </div>
            </div>
            <div class="user-profile">
                <div class="user-avatar">JS</div>
                <div class="user-information">
                    <strong>João Silva</strong>
                    <span>Administrador</span>
                </div>
                <button type="button" class="logout-button" id="logoutButton" title="Sair do sistema">
                    Sair
                </button>
            </div>
        </div>
    `;

    const overlay = document.createElement("div");
    overlay.className = "sidebar-overlay";
    overlay.id = "sidebarOverlay";
    overlay.setAttribute("aria-hidden", "true");

    app.insertBefore(sidebar, main);
    app.insertBefore(overlay, main);

    function closeSidebar() {
        sidebar.classList.remove("open");
        overlay.classList.remove("show");
        overlay.setAttribute("aria-hidden", "true");
        menuToggle.setAttribute("aria-expanded", "false");
    }

    menuToggle.addEventListener("click", () => {
        const isOpen = sidebar.classList.toggle("open");
        overlay.classList.toggle("show", isOpen);
        overlay.setAttribute("aria-hidden", String(!isOpen));
        menuToggle.setAttribute("aria-expanded", String(isOpen));
    });

    overlay.addEventListener("click", closeSidebar);
    document.addEventListener("click", event => {
        if (
            window.innerWidth <= 900 &&
            sidebar.classList.contains("open") &&
            !sidebar.contains(event.target) &&
            !menuToggle.contains(event.target)
        ) {
            closeSidebar();
        }
    });
})();
