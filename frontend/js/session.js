// sessionStorage reduces persistence, but the token remains exposed to XSS.
window.sedaGetToken = function () {
    return sessionStorage.getItem("seda_access_token");
};

window.sedaGetUser = function () {
    try {
        return JSON.parse(sessionStorage.getItem("seda_user") || "null");
    } catch (error) {
        console.error("Não foi possível ler a sessão do S.E.D.A.", error);
        return null;
    }
};

window.sedaStoreSession = function (token, user) {
    sessionStorage.setItem("seda_access_token", token);
    sessionStorage.setItem("seda_user", JSON.stringify(user));
};

window.sedaClearSession = function () {
    sessionStorage.removeItem("seda_access_token");
    sessionStorage.removeItem("seda_user");
};

document.addEventListener("DOMContentLoaded", function () {
    const isLoginPage = window.location.pathname.toLowerCase().endsWith("index.html") ||
        window.location.pathname.endsWith("/");
    document.querySelectorAll("#logoutButton").forEach(button => {
        button.addEventListener("click", function () {
            window.sedaClearSession();
            window.location.href = "./index.html";
        });
    });
    if (!isLoginPage && !window.sedaGetToken()) {
        window.location.href = "./index.html";
    }
});
