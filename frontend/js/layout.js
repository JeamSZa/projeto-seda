(() => {
    const layoutScriptUrl = document.currentScript?.src;
    const app = document.querySelector(".app-container");
    const main = app?.querySelector("main.main-content");
    if (!app || !main) {
        throw new Error("Não foi possível inicializar o layout do S.E.D.A.");
    }

    const activePage = document.body.dataset.page ||
        window.location.pathname.split("/").pop().replace(".html", "");
    const pageNames = {
        dashboard: "Dashboard",
        documentos: "Documentos",
        conferencia: "Conferência",
        exportacao: "Exportação",
        historico: "Histórico",
        relatorios: "Relatórios",
        configuracoes: "Configurações",
        notificacoes: "Notificações"
    };
    const user = window.sedaGetUser?.() || {};
    const roleNames = {
        super_admin: "Super Admin",
        admin: "Administrador",
        user: "Usuário"
    };
    const initials = (user.name || "Usuário")
        .split(/\s+/)
        .slice(0, 2)
        .map(part => part.charAt(0))
        .join("")
        .toLocaleUpperCase("pt-BR");

    // Keep old markup inert during migration; the rendered navigation has one source.
    app.querySelectorAll(".sidebar, .topbar").forEach(element => element.remove());

    const links = [
        ["dashboard", "./dashboard.html", "bi-grid-1x2", "Dashboard"],
        ["documentos", "./documentos.html", "bi-folder2-open", "Documentos"],
        ["notificacoes", "./notificacoes.html", "bi-bell", "Notificações"],
        ["conferencia", "./conferencia.html", "bi-clipboard-check", "Conferência"],
        ["exportacao", "./exportacao.html", "bi-file-earmark-spreadsheet", "Exportação"],
        ["historico", "./historico.html", "bi-clock-history", "Histórico"],
        ["relatorios", "./relatorios.html", "bi-file-earmark-bar-graph", "Relatórios"],
        ["configuracoes", "./configuracoes.html", "bi-gear", "Configurações"]
    ];
    const visibleLinks = links.filter(([key]) => {
        if (user.role === "user") {
<<<<<<< HEAD
            return [
                "dashboard",
                "documentos",
                "notificacoes",
                "conferencia",
                "exportacao"
            ].includes(key);
=======
            return ["dashboard", "documentos", "notificacoes"].includes(key);
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
        }
        if (key === "conferencia" || key === "exportacao") {
            return activePage === key;
        }
        return true;
    });
    const userName = user.name || "Usuário";

    const sidebar = document.createElement("aside");
    sidebar.className = "sidebar";
    sidebar.id = "sidebar";
    sidebar.setAttribute("aria-label", "Navegação principal");
    const navItems = visibleLinks.map(([key, href, icon, label]) => {
        const current = key === activePage;
        const contextual = key === "conferencia";
        return `
            <a href="${href}" class="nav-item${current ? " active" : ""}"
                ${current ? 'aria-current="page"' : ""}
                ${contextual ? 'data-contextual-nav="true"' : ""}>
                <i class="bi ${icon}" aria-hidden="true"></i>
                <span>${label}</span>
                ${key === "documentos" ? '<span class="nav-number" id="menuDocumentCount" aria-label="Total de documentos">—</span>' : ""}
                ${key === "conferencia" ? '<span class="nav-number" id="sidebarPending" aria-label="Pendências">—</span>' : ""}
            </a>`;
    }).join("");
    sidebar.innerHTML = `
        <div class="sidebar-brand">
            <div class="brand-symbol" aria-hidden="true"><i class="bi bi-buildings-fill"></i></div>
            <div class="brand-info">
                <h2>S.E.D.A.</h2>
                <span>Gestão documental</span>
            </div>
        </div>
        <div class="menu-section-title">ESPAÇO DE TRABALHO</div>
        <nav class="sidebar-nav" aria-label="Menu principal">${navItems}</nav>
        ${user.role === "super_admin" ? `
            <div class="menu-section-title">ADMINISTRAÇÃO</div>
            <nav class="sidebar-nav" aria-label="Administração">
                <a class="nav-item" href="./configuracoes.html#usersSection" data-user-management>
                    <i class="bi bi-people" aria-hidden="true"></i><span>Gestão de usuários</span>
                </a>
            </nav>` : ""}
        <div class="sidebar-bottom">
            <div class="layout-user-card">
                <div class="user-avatar" aria-hidden="true"></div>
                <div class="user-information">
                    <strong id="sidebarUserName"></strong>
                    <span>${roleNames[user.role] || "Conta"}</span>
                </div>
                <button type="button" class="logout-button" id="logoutButton" aria-label="Sair da conta">
                    <i class="bi bi-box-arrow-right" aria-hidden="true"></i><span>Sair</span>
                </button>
            </div>
        </div>`;

    const overlay = document.createElement("div");
    overlay.className = "sidebar-overlay";
    overlay.id = "sidebarOverlay";
    overlay.setAttribute("aria-hidden", "true");

    const title = pageNames[activePage] || "S.E.D.A.";
    const header = document.createElement("header");
    header.className = "topbar";
    header.innerHTML = `
        <div class="topbar-left">
            <button type="button" class="menu-toggle" id="menuToggle"
                aria-label="Abrir menu" aria-controls="sidebar" aria-expanded="false">
                <i class="bi bi-list" aria-hidden="true"></i>
            </button>
            <nav class="breadcrumb" aria-label="Navegação estrutural">
                <span>Início</span><i class="bi bi-chevron-right" aria-hidden="true"></i>
                <strong>${title}</strong>
            </nav>
        </div>
        <div class="topbar-right">
            <span class="date-information" id="currentDate"></span>
            <div id="notificationSlot" aria-label="Notificações"></div>
            <div class="dropdown">
                <button type="button" class="topbar-user-button dropdown-toggle"
                    id="topbarUserMenu" data-bs-toggle="dropdown" aria-expanded="false">
                    <span class="topbar-avatar" aria-hidden="true"></span>
                    <span class="topbar-user-greeting" id="topbarGreeting"></span>
                </button>
                <ul class="dropdown-menu dropdown-menu-end" aria-labelledby="topbarUserMenu">
                    <li><span class="dropdown-item-text">${roleNames[user.role] || "Conta"}</span></li>
                    <li><hr class="dropdown-divider"></li>
                    <li><button type="button" class="dropdown-item" data-seda-logout>
                        <i class="bi bi-box-arrow-right me-2" aria-hidden="true"></i>Sair
                    </button></li>
                </ul>
            </div>
        </div>`;

    app.insertBefore(sidebar, main);
    app.insertBefore(overlay, main);
    main.insertBefore(header, main.firstChild);
    sidebar.querySelector(".user-avatar").textContent = initials;
    sidebar.querySelector("#sidebarUserName").textContent = userName;
    header.querySelector(".topbar-avatar").textContent = initials;
    header.querySelector("#topbarGreeting").textContent =
        `Olá, ${user.name || "Minha conta"}`;

    function closeSidebar() {
        sidebar.classList.remove("open");
        overlay.classList.remove("show");
        overlay.setAttribute("aria-hidden", "true");
        document.getElementById("menuToggle").setAttribute("aria-expanded", "false");
    }

    document.getElementById("menuToggle").addEventListener("click", event => {
        if (window.matchMedia("(min-width: 992px)").matches) {
            document.body.classList.toggle("sidebar-collapsed");
            return;
        }
        const open = sidebar.classList.toggle("open");
        overlay.classList.toggle("show", open);
        overlay.setAttribute("aria-hidden", String(!open));
        event.currentTarget.setAttribute("aria-expanded", String(open));
    });
    overlay.addEventListener("click", closeSidebar);
    document.querySelectorAll("[data-seda-logout]").forEach(button => {
        button.addEventListener("click", () => document.getElementById("logoutButton").click());
    });
    const date = document.getElementById("currentDate");
    date.textContent = new Intl.DateTimeFormat("pt-BR", {
        dateStyle: "long"
    }).format(new Date());

    window.sedaToast = function (message, type = "info") {
        const colors = {
            success: "text-bg-success",
            warning: "text-bg-warning",
            error: "text-bg-danger",
            danger: "text-bg-danger",
            info: "text-bg-primary"
        };
        let container = document.getElementById("sedaToastContainer");
        if (!container) {
            container = document.createElement("div");
            container.id = "sedaToastContainer";
            container.className = "toast-container position-fixed top-0 end-0 p-3";
            container.setAttribute("aria-live", "polite");
            container.setAttribute("aria-atomic", "true");
            document.body.append(container);
        }
        const toast = document.createElement("div");
        toast.className = `toast align-items-center border-0 ${colors[type] || colors.info}`;
        toast.setAttribute("role", type === "error" || type === "danger" ? "alert" : "status");
        toast.setAttribute("aria-live", type === "error" || type === "danger" ? "assertive" : "polite");
        const closeButtonClass = type === "warning" ? "" : "btn-close-white";
        toast.innerHTML = `
            <div class="d-flex">
                <div class="toast-body"></div>
                <button type="button" class="btn-close ${closeButtonClass} me-2 m-auto"
                    data-bs-dismiss="toast" aria-label="Fechar"></button>
            </div>`;
        toast.querySelector(".toast-body").textContent = String(message);
        container.append(toast);
        if (!window.bootstrap?.Toast) {
            toast.classList.add("show");
            window.setTimeout(() => toast.remove(), 5000);
            return;
        }
        const instance = new window.bootstrap.Toast(toast, { delay: 5000 });
        toast.addEventListener("hidden.bs.toast", () => toast.remove(), { once: true });
        instance.show();
    };

    const notificationsScript = document.createElement("script");
    notificationsScript.src = layoutScriptUrl
        ? new URL("notifications.js", layoutScriptUrl).href
        : "./js/notifications.js";
    document.body.append(notificationsScript);
})();
