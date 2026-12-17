(() => {
  "use strict";

  const TOKEN_KEY = "seda_access_token";
  const USER_KEY = "seda_user";
  const PREFERENCES_KEY = "seda_user_preferences";
  const defaultPreferences = {
    notifications: true,
    processingNotifications: true,
    confirmationBeforeReject: true,
    pageSize: 20,
  };

  function getToken() {
    try { return sessionStorage.getItem(TOKEN_KEY); } catch { return null; }
  }

  function getUser() {
    try {
      const user = JSON.parse(sessionStorage.getItem(USER_KEY) || "null");
      return user && typeof user === "object" ? user : null;
    } catch {
      return null;
    }
  }

  function storeSession(token, user) {
    sessionStorage.setItem(TOKEN_KEY, token);
    sessionStorage.setItem(USER_KEY, JSON.stringify(user || {}));
  }

  function updateToken(token) {
    if (token) sessionStorage.setItem(TOKEN_KEY, token);
  }

  function updateUser(user) {
    sessionStorage.setItem(USER_KEY, JSON.stringify(user || {}));
  }

  function clearSession() {
    try {
      sessionStorage.removeItem(TOKEN_KEY);
      sessionStorage.removeItem(USER_KEY);
    } catch { /* sessão já indisponível */ }
  }

  function getPreferences() {
    try {
      const saved = JSON.parse(localStorage.getItem(PREFERENCES_KEY) || "{}");
      return {
        notifications: typeof saved.notifications === "boolean" ? saved.notifications : defaultPreferences.notifications,
        processingNotifications: typeof saved.processingNotifications === "boolean" ? saved.processingNotifications : defaultPreferences.processingNotifications,
        confirmationBeforeReject: typeof saved.confirmationBeforeReject === "boolean" ? saved.confirmationBeforeReject : defaultPreferences.confirmationBeforeReject,
        pageSize: [10, 20, 50, 100].includes(Number(saved.pageSize)) ? Number(saved.pageSize) : defaultPreferences.pageSize,
      };
    } catch {
      return { ...defaultPreferences };
    }
  }

  function savePreferences(preferences) {
    const next = { ...getPreferences(), ...preferences };
    localStorage.setItem(PREFERENCES_KEY, JSON.stringify(next));
    return next;
  }

  window.SedaSession = {
    getToken,
    getUser,
    storeSession,
    updateToken,
    updateUser,
    clearSession,
    getPreferences,
    savePreferences,
  };

  // Compatibilidade com trechos antigos ainda não migrados.
  window.sedaGetToken = getToken;
  window.sedaGetUser = getUser;
  window.sedaStoreSession = storeSession;
  window.sedaClearSession = clearSession;
})();
