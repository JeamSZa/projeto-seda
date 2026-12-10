document.addEventListener("DOMContentLoaded", () => {
    const loginForm = document.getElementById("loginForm");
    const email = document.getElementById("email");
    const password = document.getElementById("password");
    const message = document.getElementById("loginMessage");
    const submitButton = document.getElementById("loginSubmit");
    const changePasswordForm = document.getElementById("changePasswordForm");
    const newPassword = document.getElementById("newPassword");
    const changePasswordMessage = document.getElementById("changePasswordMessage");
    let activePassword = "";

    if (window.sedaGetToken()) {
        window.location.href = "./documentos.html";
        return;
    }

    function setMessage(element, text, type = "danger") {
        element.textContent = text;
        element.className = `login-message alert alert-${type} mt-3`;
        element.hidden = false;
    }

    function togglePasswordVisibility(input, button) {
        const revealing = input.type === "password";
        input.type = revealing ? "text" : "password";
        button.setAttribute("aria-pressed", String(revealing));
        button.setAttribute("aria-label", revealing ? "Ocultar senha" : "Mostrar senha");
        button.innerHTML = `<i class="bi ${revealing ? "bi-eye-slash" : "bi-eye"}" aria-hidden="true"></i>`;
    }

    function bindPasswordToggle(inputId, buttonId) {
        const input = document.getElementById(inputId);
        const button = document.getElementById(buttonId);
        button.addEventListener("click", () => togglePasswordVisibility(input, button));
    }

    function setLoginBusy(isBusy) {
        submitButton.disabled = isBusy;
        submitButton.setAttribute("aria-busy", String(isBusy));
        submitButton.querySelector(".spinner-border").hidden = !isBusy;
        submitButton.querySelector(".login-submit-label").textContent =
            isBusy ? "Entrando..." : "Entrar";
        submitButton.querySelector(".bi-arrow-right").hidden = isBusy;
    }

    bindPasswordToggle("password", "togglePassword");
    bindPasswordToggle("newPassword", "toggleNewPassword");

    loginForm.addEventListener("submit", async event => {
        event.preventDefault();
        loginForm.classList.add("was-validated");
        message.hidden = true;

        if (!loginForm.checkValidity()) {
            loginForm.querySelector(":invalid")?.focus();
            return;
        }

        const emailValue = email.value.trim();
        activePassword = password.value;
        setLoginBusy(true);
        try {
            const result = await sedaRequest("/auth/login", {
                method: "POST",
                skipAuth: true,
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ email: emailValue, password: activePassword })
            });
            window.sedaStoreSession(result.access_token, result.user);
            if (result.must_change_password) {
                const modalElement = document.getElementById("changePasswordModal");
                const modal = window.bootstrap.Modal.getOrCreateInstance(modalElement, {
                    backdrop: "static",
                    keyboard: false
                });
                modal.show();
                newPassword.focus();
                return;
            }
            setMessage(message, "Acesso confirmado. Abrindo seu espaço de trabalho.", "success");
            window.setTimeout(() => {
                window.location.href = "./dashboard.html";
            }, 350);
        } catch (error) {
            setMessage(message, error.message || "Não foi possível realizar o login.");
        } finally {
            setLoginBusy(false);
        }
    });

    changePasswordForm.addEventListener("submit", async event => {
        event.preventDefault();
        changePasswordForm.classList.add("was-validated");
        changePasswordMessage.hidden = true;
        if (!changePasswordForm.checkValidity()) {
            newPassword.focus();
            return;
        }
        const button = document.getElementById("changePasswordSubmit");
        button.disabled = true;
        try {
            await sedaRequest("/auth/change-password", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    current_password: activePassword,
                    new_password: newPassword.value
                })
            });
            setMessage(changePasswordMessage, "Senha atualizada. Abrindo seu espaço de trabalho.", "success");
            window.setTimeout(() => {
                window.location.href = "./dashboard.html";
            }, 450);
        } catch (error) {
            setMessage(
                changePasswordMessage,
                error.message || "Não foi possível alterar a senha."
            );
            newPassword.focus();
        } finally {
            button.disabled = false;
        }
    });

    document.getElementById("cancelPasswordChange").addEventListener("click", () => {
        window.sedaClearSession();
        window.location.reload();
    });

    email.focus();
});
