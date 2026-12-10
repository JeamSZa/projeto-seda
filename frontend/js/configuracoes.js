document.addEventListener("DOMContentLoaded", () => {
    const $ = id => document.getElementById(id);
    const PROFILE_KEY = "seda_user_profile";
    const COMPANY_KEY = "seda_company_settings";
    const PREFERENCES_KEY = "seda_user_preferences";
    const signedInUser = window.sedaGetUser?.() || {};
    const roleLabels = {
        super_admin: "Super Admin",
        admin: "Administrador",
        user: "Usuário"
    };
    const isSuperAdmin = signedInUser.role === "super_admin";
    const profileForm = $("profileForm");
    const companyForm = $("companyForm");
    const userManagementSection = $("usersSection");
    let users = [];

    function notify(message, type = "success") {
        window.sedaToast?.(message, type);
    }

    function readStorage(key, fallback) {
        try {
            const saved = localStorage.getItem(key);
            return saved ? JSON.parse(saved) : fallback;
        } catch (error) {
            console.error("Erro ao ler configurações:", error);
            return fallback;
        }
    }

    function saveStorage(key, data) {
        try {
            localStorage.setItem(key, JSON.stringify(data));
            return true;
        } catch (error) {
            console.error("Erro ao salvar configurações:", error);
            notify("Não foi possível salvar as preferências locais.", "error");
            return false;
        }
    }

    function updateProfilePreview(name) {
        const cleanName = name.trim() || signedInUser.name || "Usuário";
        const parts = cleanName.split(/\s+/);
        const initials = parts.length > 1
            ? parts[0][0] + parts[parts.length - 1][0]
            : parts[0].substring(0, 2);
        $("profilePreviewName").textContent = cleanName;
        $("profileInitials").textContent = initials.toLocaleUpperCase("pt-BR");
    }

    function loadProfile() {
        const profile = readStorage(PROFILE_KEY, {
            name: signedInUser.name || "",
            email: signedInUser.email || "",
            role: roleLabels[signedInUser.role] || "Conta",
            phone: ""
        });
        $("userName").value = profile.name || "";
        $("userEmail").value = profile.email || "";
        $("userRole").value = profile.role || "";
        $("userPhone").value = profile.phone || "";
        updateProfilePreview(profile.name || signedInUser.name || "Usuário");
    }

    profileForm.addEventListener("submit", event => {
        event.preventDefault();
        if (!profileForm.reportValidity()) return;
        const profile = {
            name: $("userName").value.trim(),
            email: $("userEmail").value.trim(),
            role: $("userRole").value.trim(),
            phone: $("userPhone").value.trim()
        };
        if (saveStorage(PROFILE_KEY, profile)) {
            updateProfilePreview(profile.name);
            notify("Preferências de exibição salvas neste navegador.");
        }
    });

    function loadCompany() {
        const company = readStorage(COMPANY_KEY, {
            name: "OTPRO CAPITAL",
            document: "",
            email: ""
        });
        $("companyName").value = company.name || "";
        $("companyDocument").value = company.document || "";
        $("companyEmail").value = company.email || "";
    }

    companyForm.addEventListener("submit", event => {
        event.preventDefault();
        const company = {
            name: $("companyName").value.trim(),
            document: $("companyDocument").value.trim(),
            email: $("companyEmail").value.trim()
        };
        if (saveStorage(COMPANY_KEY, company)) {
            notify("Informações locais da empresa salvas.");
        }
    });

    function loadPreferences() {
        const preferences = readStorage(PREFERENCES_KEY, {
            notifications: true,
            processingNotifications: true,
            confirmationBeforeReject: true
        });
        $("notificationsToggle").checked = preferences.notifications;
        $("processingToggle").checked = preferences.processingNotifications;
        $("confirmationToggle").checked = preferences.confirmationBeforeReject;
    }

    $("savePreferences").addEventListener("click", () => {
        const preferences = {
            notifications: $("notificationsToggle").checked,
            processingNotifications: $("processingToggle").checked,
            confirmationBeforeReject: $("confirmationToggle").checked
        };
        if (saveStorage(PREFERENCES_KEY, preferences)) {
            notify("Preferências salvas neste navegador.");
        }
    });

    $("changePasswordForm").addEventListener("submit", async event => {
        event.preventDefault();
        const form = event.currentTarget;
        const feedback = $("passwordFeedback");
        if (!form.reportValidity()) return;
        if ($("newPassword").value !== $("confirmNewPassword").value) {
            feedback.textContent = "A confirmação não corresponde à nova senha.";
            feedback.className = "password-feedback error";
            feedback.hidden = false;
            $("confirmNewPassword").focus();
            return;
        }
        const submit = form.querySelector('button[type="submit"]');
        submit.disabled = true;
        feedback.hidden = true;
        try {
            const result = await sedaRequest("/auth/change-password", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    current_password: $("currentPassword").value,
                    new_password: $("newPassword").value
                })
            });
            form.reset();
            feedback.textContent = result.message || "Senha alterada com sucesso.";
            feedback.className = "password-feedback success";
            feedback.hidden = false;
        } catch (error) {
            feedback.textContent = error.message;
            feedback.className = "password-feedback error";
            feedback.hidden = false;
        } finally {
            submit.disabled = false;
        }
    });

    document.querySelectorAll(".settings-link").forEach(link => {
        link.addEventListener("click", () => {
            document.querySelectorAll(".settings-link").forEach(item =>
                item.classList.toggle("active", item === link)
            );
        });
    });

    function createRoleSelect(user) {
        const select = document.createElement("select");
        select.className = "form-select form-select-sm";
        select.setAttribute("aria-label", `Perfil de ${user.name}`);
        [
            ["user", "Usuário"],
            ["admin", "Administrador"],
            ["super_admin", "Super Admin"]
        ].forEach(([value, label]) => select.add(new Option(label, value)));
        select.value = user.role;
        select.disabled = user.id === signedInUser.id;
        return select;
    }

    function renderUsers() {
        const body = $("usersTableBody");
        body.replaceChildren();
        users.forEach(user => {
            const row = document.createElement("tr");
            row.dataset.userId = String(user.id);

            const identity = document.createElement("td");
            const name = document.createElement("input");
            name.className = "form-control form-control-sm user-name-input";
            name.value = user.name;
            name.maxLength = 120;
            name.setAttribute("aria-label", `Nome de ${user.email}`);
            const email = document.createElement("input");
            email.className = "form-control form-control-sm user-email-input";
            email.type = "email";
            email.value = user.email;
            email.maxLength = 254;
            email.required = true;
            email.setAttribute("aria-label", `E-mail de acesso de ${user.name}`);
            identity.append(name, email);
            row.append(identity);

            const roleCell = document.createElement("td");
            roleCell.append(createRoleSelect(user));
            row.append(roleCell);

            const activeCell = document.createElement("td");
            const active = document.createElement("input");
            active.type = "checkbox";
            active.checked = user.is_active;
            active.disabled = user.id === signedInUser.id;
            active.setAttribute("aria-label", `Conta ativa de ${user.name}`);
            activeCell.append(active);
            if (user.must_change_password) {
                const required = document.createElement("small");
                required.className = "must-change-password";
                required.textContent = "Troca de senha pendente";
                activeCell.append(required);
            }
            row.append(activeCell);

            const lastLogin = document.createElement("td");
            lastLogin.textContent = sedaFormatDate(user.last_login_at, true);
            row.append(lastLogin);

            const actions = document.createElement("td");
            actions.className = "user-actions";
            const save = document.createElement("button");
            save.type = "button";
            save.className = "btn btn-sm btn-outline-primary";
            save.dataset.userAction = "save";
            save.textContent = "Salvar";
            save.setAttribute("aria-label", `Salvar alterações de ${user.name}`);
            const reset = document.createElement("button");
            reset.type = "button";
            reset.className = "btn btn-sm btn-outline-secondary";
            reset.dataset.userAction = "reset-password";
            reset.textContent = "Redefinir senha";
            reset.setAttribute("aria-label", `Redefinir senha de ${user.name}`);
            actions.append(save, reset);
<<<<<<< HEAD
            if (user.id !== signedInUser.id) {
                const remove = document.createElement("button");
                remove.type = "button";
                remove.className = "btn btn-sm btn-outline-danger";
                remove.dataset.userAction = "delete";
                remove.textContent = "Excluir";
                remove.setAttribute("aria-label", `Excluir usuário ${user.name}`);
                actions.append(remove);
            }
=======
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
            row.append(actions);
            body.append(row);
        });
    }

    async function loadUsers() {
        users = await sedaRequest("/users");
        renderUsers();
    }

    async function createUser(event) {
        event.preventDefault();
        const form = event.currentTarget;
        if (!form.reportValidity()) return;
        const submit = form.querySelector('button[type="submit"]');
        submit.disabled = true;
        try {
            await sedaRequest("/users", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    name: $("newUserName").value.trim(),
                    email: $("newUserEmail").value.trim(),
                    password: $("newUserPassword").value,
                    role: $("newUserRole").value
                })
            });
            form.reset();
            await loadUsers();
            notify("Usuário criado. A senha inicial deverá ser trocada no primeiro acesso.");
        } catch (error) {
            notify(error.message, "error");
        } finally {
            submit.disabled = false;
        }
    }

    async function saveUser(row) {
        const id = row.dataset.userId;
        const active = row.querySelector('input[type="checkbox"]');
        const role = row.querySelector("select");
        const name = row.querySelector(".user-name-input");
        const email = row.querySelector(".user-email-input");
        const save = row.querySelector('[data-user-action="save"]');
        if (!email.reportValidity()) return;
        const currentUser = users.find(user => String(user.id) === id);
        const updatedEmail = email.value.trim().toLowerCase();
        const emailChanged = currentUser?.id === signedInUser.id &&
            updatedEmail !== currentUser.email;
        if (emailChanged && !window.confirm(
            "Este é o e-mail usado para entrar no sistema. " +
            "Depois de salvar, use o novo e-mail nos próximos logins. Continuar?"
        )) return;
        save.disabled = true;
        try {
            const updatedUser = await sedaRequest(`/users/${encodeURIComponent(id)}`, {
                method: "PUT",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    name: name.value.trim(),
                    email: updatedEmail,
                    role: role.value,
                    is_active: active.checked
                })
            });
            if (emailChanged) {
                window.sedaStoreSession?.(
                    window.sedaGetToken?.(),
                    { ...signedInUser, email: updatedUser.email }
                );
                signedInUser.email = updatedUser.email;
            }
            await loadUsers();
            notify(emailChanged
                ? "E-mail de acesso atualizado. Use o novo endereço nos próximos logins."
                : "Usuário atualizado.");
        } catch (error) {
            notify(error.message, "error");
        } finally {
            save.disabled = false;
        }
    }

    async function resetUserPassword(row) {
        const id = row.dataset.userId;
        const name = row.querySelector(".user-name-input").value;
        if (!window.confirm(`Redefinir a senha de ${name}?`)) return;
        try {
            const result = await sedaRequest(
                `/users/${encodeURIComponent(id)}/reset-password`,
                { method: "POST" }
            );
            const message = $("temporaryPasswordMessage");
            message.textContent =
                `Senha temporária de ${name}: ${result.temporary_password}. ` +
                "Copie e entregue por um canal seguro; ela será exibida somente nesta sessão.";
            message.hidden = false;
            await loadUsers();
        } catch (error) {
            notify(error.message, "error");
        }
    }

<<<<<<< HEAD
    async function deleteUser(row) {
        const id = row.dataset.userId;
        const user = users.find(item => String(item.id) === id);
        if (!user || user.id === signedInUser.id) return;
        if (!window.confirm(
            `Excluir permanentemente o usuário ${user.name} (${user.email})?\n\n` +
            "Os documentos e modelos serão transferidos para sua conta. " +
            "As notificações do usuário serão removidas."
        )) return;

        const button = row.querySelector('[data-user-action="delete"]');
        button.disabled = true;
        try {
            await sedaRequest(`/users/${encodeURIComponent(id)}`, {
                method: "DELETE"
            });
            await loadUsers();
            notify("Usuário excluído.");
        } catch (error) {
            notify(error.message, "error");
        } finally {
            button.disabled = false;
        }
    }

=======
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
    async function loadAuditLog() {
        const entries = await sedaRequest("/audit-log?limit=50&offset=0");
        const body = $("auditTableBody");
        body.replaceChildren();
        entries.forEach(entry => {
            const row = document.createElement("tr");
            [
                sedaFormatDate(entry.created_at, true),
                entry.user_id ?? "Sistema",
                entry.action,
                entry.document_id ?? "—",
                entry.ip || "—"
            ].forEach(value => {
                const cell = document.createElement("td");
                cell.textContent = String(value);
                row.append(cell);
            });
            body.append(row);
        });
    }

    $("createUserForm").addEventListener("submit", createUser);
    $("usersTableBody").addEventListener("click", event => {
        const button = event.target.closest("[data-user-action]");
        if (!button) return;
        const row = button.closest("tr");
        if (button.dataset.userAction === "save") saveUser(row);
        if (button.dataset.userAction === "reset-password") resetUserPassword(row);
<<<<<<< HEAD
        if (button.dataset.userAction === "delete") deleteUser(row);
=======
>>>>>>> 452b32f2019b98a85add80a43670766b4ba3a0d0
    });

    if (isSuperAdmin) {
        userManagementSection.hidden = false;
        $("userManagementNav").hidden = false;
        $("auditLogNav").hidden = false;
        $("auditSection").hidden = false;
        Promise.all([loadUsers(), loadAuditLog()]).catch(error => {
            sedaShowPageError(error.message);
        });
    }

    loadProfile();
    loadCompany();
    loadPreferences();
});
