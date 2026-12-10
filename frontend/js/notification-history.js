document.addEventListener("DOMContentLoaded", () => {
    const list = document.getElementById("notificationHistoryList");
    const count = document.getElementById("notificationHistoryCount");
    const error = document.getElementById("notificationHistoryError");
    const pageLabel = document.getElementById("notificationPageLabel");
    const previous = document.getElementById("notificationPrevious");
    const next = document.getElementById("notificationNext");
    const pageSize = 10;
    let offset = 0;
    let unreadOnly = false;
    let total = 0;

    function updatePagination() {
        const page = Math.floor(offset / pageSize) + 1;
        pageLabel.textContent = `Página ${page}`;
        previous.disabled = offset === 0;
        next.disabled = offset + pageSize >= total;
    }

    async function markRead(notification) {
        if (!notification.read_at) {
            await sedaRequest(
                `/notifications/${encodeURIComponent(notification.id)}/read`,
                { method: "POST" }
            );
        }
        if (notification.document_id) {
            window.location.href =
                `./conferencia.html?id=${encodeURIComponent(notification.document_id)}`;
            return;
        }
        await loadNotifications();
        window.dispatchEvent(new CustomEvent("seda:notifications-updated"));
    }

    async function loadNotifications() {
        list.setAttribute("aria-busy", "true");
        error.hidden = true;
        try {
            const query = new URLSearchParams({
                unread_only: String(unreadOnly),
                limit: String(pageSize),
                offset: String(offset)
            });
            const result = await sedaRequest(`/notifications?${query}`);
            total = result.total;
            list.replaceChildren();
            if (!result.items.length) {
                const empty = document.createElement("p");
                empty.className = "notification-history-empty";
                empty.textContent = unreadOnly
                    ? "Não há notificações não lidas."
                    : "Você ainda não tem notificações.";
                list.append(empty);
            } else {
                result.items.forEach(notification => {
                    const item = document.createElement("article");
                    item.className = `notification-history-item${notification.read_at ? " is-read" : " is-unread"}`;
                    const button = document.createElement("button");
                    button.type = "button";
                    button.className = "notification-history-action";
                    button.setAttribute(
                        "aria-label",
                        `${notification.title}. ${notification.message}`
                    );
                    const title = document.createElement("strong");
                    title.textContent = notification.title;
                    const message = document.createElement("span");
                    message.textContent = notification.message;
                    const date = document.createElement("time");
                    date.dateTime = notification.created_at;
                    date.textContent = new Intl.DateTimeFormat("pt-BR", {
                        dateStyle: "medium",
                        timeStyle: "short"
                    }).format(new Date(notification.created_at));
                    button.append(title, message, date);
                    button.addEventListener("click", () => {
                        void markRead(notification).catch(requestError => {
                            error.textContent = requestError.message;
                            error.hidden = false;
                        });
                    });
                    item.append(button);
                    list.append(item);
                });
            }
            count.textContent = `${total} ${total === 1 ? "notificação" : "notificações"}`;
            updatePagination();
        } catch (requestError) {
            error.textContent = requestError.message;
            error.hidden = false;
            list.replaceChildren();
            count.textContent = "Não foi possível carregar o histórico.";
        } finally {
            list.setAttribute("aria-busy", "false");
        }
    }

    document.querySelectorAll("[data-notification-filter]").forEach(button => {
        button.addEventListener("click", () => {
            unreadOnly = button.dataset.notificationFilter === "unread";
            document.querySelectorAll("[data-notification-filter]").forEach(item => {
                const active = item === button;
                item.classList.toggle("active", active);
                item.setAttribute("aria-pressed", String(active));
            });
            offset = 0;
            void loadNotifications();
        });
    });

    previous.addEventListener("click", () => {
        offset = Math.max(0, offset - pageSize);
        void loadNotifications();
    });
    next.addEventListener("click", () => {
        if (offset + pageSize >= total) return;
        offset += pageSize;
        void loadNotifications();
    });
    document.getElementById("historyMarkAll").addEventListener("click", async event => {
        const button = event.currentTarget;
        button.disabled = true;
        try {
            await sedaRequest("/notifications/read-all", { method: "POST" });
            await loadNotifications();
            window.dispatchEvent(new CustomEvent("seda:notifications-updated"));
        } catch (requestError) {
            error.textContent = requestError.message;
            error.hidden = false;
        } finally {
            button.disabled = false;
        }
    });

    loadNotifications();
});
