(() => {
  "use strict";

  const loginSection = document.getElementById("loginSection");
  const changeSection = document.getElementById("changePasswordSection");
  const loginForm = document.getElementById("loginForm");
  const changeForm = document.getElementById("changePasswordForm");
  const loginMessage = document.getElementById("loginMessage");
  const changeMessage = document.getElementById("changePasswordMessage");
  let pendingUser = null;

  function setBusy(button, busy) {
    button.disabled = busy;
    const spinner = button.querySelector(".spinner");
    if (spinner) spinner.hidden = !busy;
  }

  function showMessage(element, message) {
    element.textContent = message || "";
    element.hidden = !message;
  }

  function bindPasswordToggle(buttonId, inputId) {
    const button = document.getElementById(buttonId);
    const input = document.getElementById(inputId);
    button.addEventListener("click", () => {
      const showing = input.type === "text";
      input.type = showing ? "password" : "text";
      button.textContent = showing ? "Mostrar" : "Ocultar";
      button.setAttribute("aria-pressed", String(!showing));
      button.setAttribute("aria-label", showing ? "Mostrar senha" : "Ocultar senha");
      input.focus();
    });
  }

  function showChangePassword(user, currentPassword = "") {
    pendingUser = user;
    loginSection.hidden = true;
    changeSection.hidden = false;
    const current = document.getElementById("currentPassword");
    current.value = currentPassword;
    document.getElementById("changePasswordTitle").focus();
    if (!currentPassword) current.focus();
    else document.getElementById("newPassword").focus();
  }

  function goToApp() {
    window.location.replace("./app.html#extracoes");
  }

  async function validateExistingSession() {
    if (!window.SedaSession.getToken()) return;
    try {
      const user = await window.SedaApi.me();
      window.SedaSession.updateUser(user);
      if (user.must_change_password) showChangePassword(user);
      else goToApp();
    } catch (error) {
      if (error.status === 401) window.SedaSession.clearSession();
      // Sem conexão, mantém a tela de login utilizável para nova tentativa.
    }
  }

  loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    showMessage(loginMessage, "");
    const emailInput = document.getElementById("email");
    const passwordInput = document.getElementById("password");
    const email = emailInput.value.trim().toLowerCase();
    const password = passwordInput.value;
    emailInput.setAttribute("aria-invalid", String(!email || !emailInput.checkValidity()));
    passwordInput.setAttribute("aria-invalid", String(!password));
    if (!email || !emailInput.checkValidity()) {
      showMessage(loginMessage, "Informe um e-mail válido.");
      emailInput.focus();
      return;
    }
    if (!password) {
      showMessage(loginMessage, "Informe sua senha.");
      passwordInput.focus();
      return;
    }

    const button = document.getElementById("loginSubmit");
    setBusy(button, true);
    try {
      const result = await window.SedaApi.login(email, password);
      const user = { ...(result.user || {}), must_change_password: Boolean(result.must_change_password) };
      window.SedaSession.storeSession(result.access_token, user);
      if (user.must_change_password) showChangePassword(user, password);
      else goToApp();
    } catch (error) {
      showMessage(loginMessage, error.message || "Não foi possível entrar.");
      passwordInput.select();
    } finally {
      setBusy(button, false);
    }
  });

  changeForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    showMessage(changeMessage, "");
    const current = document.getElementById("currentPassword").value;
    const next = document.getElementById("newPassword").value;
    const confirmation = document.getElementById("confirmPassword").value;
    if (!current) {
      showMessage(changeMessage, "Informe a senha temporária atual.");
      document.getElementById("currentPassword").focus();
      return;
    }
    if (next.length < 10) {
      showMessage(changeMessage, "A nova senha precisa ter pelo menos 10 caracteres.");
      document.getElementById("newPassword").focus();
      return;
    }
    if (next !== confirmation) {
      showMessage(changeMessage, "A confirmação não confere com a nova senha.");
      document.getElementById("confirmPassword").focus();
      return;
    }

    const button = document.getElementById("changePasswordSubmit");
    setBusy(button, true);
    try {
      const result = await window.SedaApi.changePassword(current, next);
      // A troca revoga o token antigo; guarda o novo devolvido pela API.
      if (result?.access_token) window.SedaSession.updateToken(result.access_token);
      const user = { ...(pendingUser || window.SedaSession.getUser() || {}), must_change_password: false };
      window.SedaSession.updateUser(user);
      goToApp();
    } catch (error) {
      showMessage(changeMessage, error.message || "Não foi possível alterar a senha.");
    } finally {
      setBusy(button, false);
    }
  });

  document.getElementById("cancelPasswordChange").addEventListener("click", () => {
    window.SedaSession.clearSession();
    pendingUser = null;
    changeSection.hidden = true;
    loginSection.hidden = false;
    document.getElementById("loginTitle").focus();
  });

  bindPasswordToggle("togglePassword", "password");
  bindPasswordToggle("toggleNewPassword", "newPassword");
  validateExistingSession();
})();
