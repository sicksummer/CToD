import { store } from "./store.js";
import { setUnauthorizedHandler } from "./api.js";
import { loadLanguage, t } from "./i18n.js";
import { h, clear } from "./util.js";
import { handleEsc, clearEscStack, showToast } from "./dialog.js";
import { MainView } from "./main-view.js";
import { openDetailView } from "./detail-view.js";
import { openTrashView } from "./trash-view.js";

const appRoot = document.getElementById("app");

let mainView = null;
let activeTrash = null;
let loginView = null;
let appStarted = false;

function loginErrorMessage(err) {
  if (!err) return t("Could not log in");
  if (err.code === "invalid_credentials") return t("Wrong username or password");
  if (err.code === "too_many_attempts") return t("Too many attempts; try again later");
  if (err.code === "network_error") return t("Network error; check the server connection");
  return err.detail || err.code || t("Could not log in");
}

function showLogin() {
  store.stopPolling();
  if (activeTrash) { activeTrash.close(); activeTrash = null; }
  if (mainView) { mainView.destroy(); mainView = null; }
  clearEscStack();
  document.querySelectorAll(".modal-backdrop, .overlay-page, .popover, .image-viewer, .map-picker")
    .forEach(el => el.remove());
  store.state = null;
  clear(appRoot);
  const username = h("input", {
    type: "text", class: "text-input", name: "username", autocomplete: "username",
    autocapitalize: "off", spellcheck: false, placeholder: t("Username"),
  });
  const password = h("input", {
    type: "password", class: "text-input", name: "password",
    autocomplete: "current-password", placeholder: t("Password"),
  });
  const error = h("div", { class: "login-error" });
  const button = h("button", { type: "submit", class: "primary-button", text: t("Log in") });
  const form = h("form", { class: "login-card" },
    h("div", { class: "login-title", text: "CToD" }),
    h("div", { class: "login-hint", text: t("Sign in with the account created by the administrator") }),
    username, password, error, button);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    error.textContent = "";
    if (!username.value.trim() || !password.value) {
      error.textContent = t("Enter the username and password");
      return;
    }
    button.disabled = true;
    username.disabled = true;
    password.disabled = true;
    try {
      await store.login(username.value.trim(), password.value);
      await enterApp();
    } catch (err) {
      error.textContent = loginErrorMessage(err);
      button.disabled = false;
      username.disabled = false;
      password.disabled = false;
      password.select();
    }
  });
  const view = h("div", { class: "login-view" }, form);
  appRoot.appendChild(view);
  loginView = view;
  setTimeout(() => username.focus(), 0);
}

async function enterApp() {
  if (activeTrash) { activeTrash.close(); activeTrash = null; }
  clear(appRoot);
  loginView = null;
  const root = h("div", { class: "main-root" });
  appRoot.appendChild(root);
  mainView = new MainView(root, {
    onOpenDetail: (todoId, options = {}) => {
      openDetailView({
        todoId,
        defaultDate: options.defaultDate || "",
        defaultAddress: Boolean(options.defaultAddress),
        defaultDiary: Boolean(options.defaultDiary),
      });
    },
    onOpenTrash: () => {
      if (!trashView()) activeTrash = openTrashView();
    },
    onLogout: () => doLogout(),
  });
  mainView.render();
  store.startPolling();
  if (!appStarted) {
    appStarted = true;
    store.subscribe(() => {
      if (!mainView) return;
      mainView.render();
    });
  }
}

async function doLogout() {
  if (activeTrash) { activeTrash.close(); activeTrash = null; }
  await store.logout();
  showLogin();
}

function hasBlockingOverlay() {
  return Boolean(document.querySelector(".modal-backdrop, .popover, .image-viewer, .map-picker, .detail-page"));
}

function trashView() {
  if (activeTrash && !activeTrash.isOpen()) activeTrash = null;
  return activeTrash;
}

function showView(view) {
  if (!store.state || !mainView) return;
  const trash = trashView();
  if (trash) {
    trash.close();
    activeTrash = null;
  }
  store.state.subList = view;
  store.emit({ kind: "sublist" });
}

function openTrash() {
  if (trashView()) return;
  if (!store.state) return;
  activeTrash = openTrashView();
}

document.addEventListener("keydown", event => {
  if (event.key === "Escape") {
    if (handleEsc()) {
      event.preventDefault();
      event.stopPropagation();
      return;
    }
    if (store.state && mainView && mainView.goBack()) {
      event.preventDefault();
    }
    return;
  }
  if (!store.state) return;
  const mod = event.ctrlKey || event.metaKey;
  if (!mod || event.altKey) return;
  const key = event.key.toLowerCase();
  if (!["m", "a", "d", "t", "e", "q", "w"].includes(key)) return;
  if (hasBlockingOverlay()) return;
  const target = event.target;
  if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable)) {
    return;
  }
  if (key === "m") {
    event.preventDefault();
    showView("");
  } else if (key === "a") {
    event.preventDefault();
    showView("address");
  } else if (key === "d") {
    event.preventDefault();
    showView("diary");
  } else if (key === "t") {
    event.preventDefault();
    openTrash();
  } else if (key === "e") {
    if (!trashView() && mainView && mainView.editHovered()) {
      event.preventDefault();
    }
  } else if (key === "q" || key === "w") {
    if (!trashView() && store.state.subList === "") {
      event.preventDefault();
      const setting = key === "q" ? "calendarShown" : "showCompleted";
      store.setViewSetting(setting, !store.state[setting])
        .catch(err => showToast(err.detail || err.code));
    }
  }
}, true);

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && store.state) {
    store.pollRevision().catch(() => {});
  }
});

setUnauthorizedHandler(async () => {
  if (!store.state) return;
  store.state = null;
  showLogin();
});

async function boot() {
  try {
    await loadLanguage();
  } catch (err) {
    console.warn("cannot load translations", err);
  }
  try {
    await store.loadBootstrap();
    await enterApp();
  } catch (err) {
    if (err && err.status === 401) {
      showLogin();
    } else {
      showLogin();
      if (err && err.code === "network_error") {
        showToast(t("Network error; check the server connection"));
      }
    }
  }
}

boot();
