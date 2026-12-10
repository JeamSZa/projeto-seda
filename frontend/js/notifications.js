(() => {
    const ICONS = {
        extraction_completed: "bi-check-circle",
        extraction_fallback: "bi-cloud-slash",
        extraction_failed: "bi-exclamation-triangle",
        document_pending_review: "bi-file-earmark-text",
        low_confidence: "bi-eye",
        document_approved: "bi-check2-circle",
        document_rejected: "bi-x-circle"
    };
    const relativeTime = new Intl.RelativeTimeFormat("pt-BR", {
        numeric: "always"
    });

    function formatRelativeTime(value) {
        const timestamp = new Date(value).getTime();
        if (Number.isNaN(timestamp)) return "";
        const elapsedMinutes = Math.floor((Date.now() - timestamp) / 60000);
        if (elapsedMinutes < 1) return "agora";
        if (elapsedMinutes < 60) return `há ${elapsedMinutes} min`;
        const elapsedHours = Math.floor(elapsedMinutes / 60);
        if (elapsedHours < 24) return `há ${elapsedHours} h`;
        const elapsedDays = Math.floor(elapsedHours / 24);
        if (elapsedDays < 7) return `há ${elapsedDays} d`;
        return relativeTime.format(-elapsedDays, "day");
    }

    function createNotificationItem(notification, onSelect) {
        const item = document.createElement("button");
        item.type = "button";
        item.className = `notification-item${notification.read_at ? " is-read" : " is-unread"}`;
        item.dataset.notificationId = String(notification.id);
        item.setAttribute(
            "aria-label",
            `${notification.title}. ${notification.message}. ${formatRelativeTime(notification.created_at)}`
        );

        const icon = document.createElement("span");
        icon.className = "notification-item-icon";
        icon.setAttribute("aria-hidden", "true");
        const iconGlyph = document.createElement("i");
        iconGlyph.className = `bi ${ICONS[notification.type] || "bi-bell"}`;
        icon.append(iconGlyph);

        const content = document.createElement("span");
        content.className = "notification-item-content";
        const title = document.createElement("strong");
        title.textContent = notification.title;
        const message = document.createElement("span");
        message.className = "notification-item-message";
        message.textContent = notification.message;
        const time = document.createElement("time");
        time.className = "notification-item-time";
        time.dateTime = notification.created_at;
        time.textContent = formatRelativeTime(notification.created_at);
        content.append(title, message, time);

        if (!notification.read_at) {
            const marker = document.createElement("span");
            marker.className = "notification-unread-marker";
            marker.setAttribute("aria-hidden", "true");
            content.append(marker);
        }
        item.append(icon, content);
        item.addEventListener("click", () => onSelect(notification));
        return item;
    }

    function initialize() {
        const slot = document.getElementById("notificationSlot");
        if (!slot) return;

        slot.innerHTML = `
            <div class="dropdown notification-dropdown">
                <button type="button" class="notification-bell dropdown-toggle"
                    id="notificationBell" data-bs-toggle="dropdown" data-bs-auto-close="outside"
                    aria-expanded="false" aria-label="Notificações">
                    <i class="bi bi-bell" aria-hidden="true"></i>
                    <span class="notification-count" id="notificationCount" aria-live="polite" hidden></span>
                </button>
                <div class="dropdown-menu dropdown-menu-end notification-menu"
                    aria-labelledby="notificationBell">
                    <div class="notification-menu-heading">
                        <strong>Notificações</strong>
                        <button type="button" class="notification-mark-all" id="notificationMarkAll">
                            Marcar todas como lidas
                        </button>
                    </div>
                    <p class="notification-poll-error" id="notificationPollError" role="status" hidden>
                        Não foi possível atualizar as notificações.
                    </p>
                    <div class="notification-dropdown-list" id="notificationDropdownList"
                        aria-live="polite" aria-busy="false"></div>
                    <div class="notification-menu-footer">
                        <a href="./notificacoes.html">Ver histórico completo</a>
                    </div>
                </div>
            </div>`;

        const bell = document.getElementById("notificationBell");
        const countBadge = document.getElementById("notificationCount");
        const list = document.getElementById("notificationDropdownList");
        const pollError = document.getElementById("notificationPollError");
        const markAllButton = document.getElementById("notificationMarkAll");
        let unreadCount = 0;
        let pollingTimer = null;
        let pollingRequest = null;

        function setPollError(isError) {
            pollError.hidden = !isError;
        }

        function updateCount(count) {
            unreadCount = count;
            countBadge.hidden = count === 0;
            countBadge.textContent = count > 9 ? "9+" : String(count);
            bell.setAttribute(
                "aria-label",
                `Notificações: ${count} não lidas`
            );
        }

        async function refreshCount() {
            if (pollingRequest) return pollingRequest;
            pollingRequest = sedaRequest("/notifications/unread-count")
                .then(result => {
                    updateCount(result.count);
                    setPollError(false);
                })
                .catch(() => {
                    setPollError(true);
                })
                .finally(() => {
                    pollingRequest = null;
                });
            return pollingRequest;
        }

        async function loadDropdown() {
            list.setAttribute("aria-busy", "true");
            list.replaceChildren();
            try {
                const result = await sedaRequest("/notifications?limit=10&offset=0");
                if (!result.items.length) {
                    const empty = document.createElement("p");
                    empty.className = "notification-empty-state";
                    empty.textContent = "Você não tem notificações.";
                    list.append(empty);
                } else {
                    result.items.forEach(notification => {
                        list.append(createNotificationItem(
                            notification,
                            async selected => {
                                try {
                                    if (!selected.read_at) {
                                        await sedaRequest(
                                            `/notifications/${encodeURIComponent(selected.id)}/read`,
                                            { method: "POST" }
                                        );
                                    }
                                    await refreshCount();
                                    if (selected.document_id) {
                                        window.location.href =
                                            `./conferencia.html?id=${encodeURIComponent(selected.document_id)}`;
                                        return;
                                    }
                                    await loadDropdown();
                                } catch (error) {
                                    setPollError(true);
                                }
                            }
                        ));
                    });
                }
                setPollError(false);
            } catch (error) {
                setPollError(true);
                const empty = document.createElement("p");
                empty.className = "notification-empty-state";
                empty.textContent = "Não foi possível carregar as notificações.";
                list.append(empty);
            } finally {
                list.setAttribute("aria-busy", "false");
            }
        }

        async function markAllRead() {
            markAllButton.disabled = true;
            try {
                await sedaRequest("/notifications/read-all", { method: "POST" });
                await Promise.all([refreshCount(), loadDropdown()]);
            } catch (error) {
                setPollError(true);
            } finally {
                markAllButton.disabled = false;
            }
        }

        function startPolling() {
            if (document.visibilityState !== "visible" || pollingTimer !== null) return;
            void refreshCount();
            pollingTimer = window.setInterval(() => {
                if (document.visibilityState === "visible") void refreshCount();
            }, 30000);
        }

        function stopPolling() {
            if (pollingTimer === null) return;
            window.clearInterval(pollingTimer);
            pollingTimer = null;
        }

        bell.addEventListener("show.bs.dropdown", loadDropdown);
        markAllButton.addEventListener("click", markAllRead);
        document.addEventListener("visibilitychange", () => {
            if (document.visibilityState === "visible") {
                startPolling();
            } else {
                stopPolling();
            }
        });
        window.addEventListener("seda:notifications-updated", () => {
            void Promise.all([refreshCount(), loadDropdown()]);
        });
        if (unreadCount === 0) updateCount(0);
        startPolling();

        window.sedaNotifications = {
            refresh: loadDropdown,
            refreshCount
        };
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", initialize, { once: true });
    } else {
        initialize();
    }
})();
