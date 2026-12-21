import { store } from "./store.js";
import { setUnauthorizedHandler } from "./api.js";
import { loadLanguage, t } from "./i18n.js";
import { h, clear } from "./util.js";
import { handleEsc, clearEscStack, showToast } from "./dialog.js";
import { MainView } from "./main-view.js";
import { openDetailView } from "./detail-view.js";
import { openTrashView } from "./trash-view.js";

const appRoot = document.getElementById("app");

function preventPageZoom(event) {
  event.preventDefault();
}
document.addEventListener("gesturestart", preventPageZoom, { passive: false });
document.addEventListener("gesturechange", preventPageZoom, { passive: false });

const SWIPE_BACK_EDGE_WIDTH = 72;
const SWIPE_BACK_THRESHOLD = 60;
let swipeBack = null;

function onSwipeBackStart(event) {
  if (event.touches.length !== 1) {
    swipeBack = null;
    return;
  }
  const touch = event.touches[0];
  if (touch.clientX > SWIPE_BACK_EDGE_WIDTH
      || (event.target instanceof Element && event.target.closest(".row-wrap.swipe-open"))) {
    swipeBack = null;
    return;
  }
  swipeBack = {
    id: touch.identifier, startX: touch.clientX, startY: touch.clientY,
  };
}

function onSwipeBackMove(event) {
  if (!swipeBack) return;
  if (![...event.touches].some(item => item.identifier === swipeBack.id)) swipeBack = null;
}

function onSwipeBackEnd(event) {
  if (!swipeBack) return;
  const state = swipeBack;
  swipeBack = null;
  const touch = [...event.changedTouches].find(item => item.identifier === state.id);
  if (!touch) return;
  const dx = touch.clientX - state.startX;
  const dy = touch.clientY - state.startY;
  if (dx >= SWIPE_BACK_THRESHOLD && dx >= Math.abs(dy) * 1.2) handleBack();
}

document.addEventListener("touchstart", onSwipeBackStart, { passive: true });
document.addEventListener("touchmove", onSwipeBackMove, { passive: true });
document.addEventListener("touchend", onSwipeBackEnd, { passive: true });
document.addEventListener("touchcancel", () => { swipeBack = null; }, { passive: true });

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

function trashView() {
  if (activeTrash && !activeTrash.isOpen()) activeTrash = null;
  return activeTrash;
}

function handleBack() {
  if (handleEsc()) return true;
  return Boolean(store.state && mainView && mainView.goBack());
}

document.addEventListener("keydown", event => {
  if (event.key !== "Escape") return;
  if (handleEsc()) {
    event.preventDefault();
    event.stopPropagation();
    return;
  }
  if (store.state && mainView && mainView.goBack()) {
    event.preventDefault();
  }
});

// Refresh as soon as the Web App / Safari comes back to the foreground. iOS standalone Web Apps
// do not always fire visibilitychange on resume and may suspend the polling timer, so also react
// to pageshow / focus / online and to the first touch after a pause.
function pollOnResume() {
  if (store.state) store.pollRevision();
}

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState !== "hidden") pollOnResume();
});
window.addEventListener("pageshow", pollOnResume);
window.addEventListener("focus", pollOnResume);
window.addEventListener("online", pollOnResume);
document.addEventListener("resume", pollOnResume);
document.addEventListener("pointerdown", () => {
  if (store.state) store.pollRevisionIfStale(5000);
}, true);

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
