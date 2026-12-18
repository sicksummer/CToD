import { h, clear, copyText } from "./util.js";
import { t } from "./i18n.js";
import { gotoUrl } from "./notes.js";

const escStack = [];

export function pushEsc(fn) {
  escStack.push(fn);
  return () => popEsc(fn);
}

export function popEsc(fn) {
  const index = escStack.lastIndexOf(fn);
  if (index >= 0) escStack.splice(index, 1);
}

export function handleEsc() {
  if (escStack.length === 0) return false;
  const fn = escStack[escStack.length - 1];
  fn();
  return true;
}

export function hasEscHandlers() {
  return escStack.length > 0;
}

export function clearEscStack() {
  escStack.length = 0;
}

function bodyRoot() {
  return document.body;
}

export function showToast(message, duration = 2600) {
  let root = document.getElementById("toast-root");
  if (!root) {
    root = h("div", { id: "toast-root" });
    bodyRoot().appendChild(root);
  }
  const toast = h("div", { class: "toast", text: message });
  root.appendChild(toast);
  requestAnimationFrame(() => toast.classList.add("show"));
  setTimeout(() => {
    toast.classList.remove("show");
    setTimeout(() => toast.remove(), 250);
  }, duration);
}

// Shows the content of a link (🔗) with Copy (and optionally Goto, which tries the content as a
// web address).
export function showLinkCopyDialog(content, options = {}) {
  const text = String(content || "");
  const showGoto = Boolean(options.showGoto);
  const buttons = [
    {
      text: t("Copy"),
      kind: "flat",
      name: "copy",
      onClick: async () => {
        const ok = await copyText(text);
        showToast(ok ? t("Copied") : t("Could not copy"));
      },
    },
  ];
  if (showGoto) {
    buttons.push({
      text: t("Goto"),
      kind: "flat",
      name: "goto",
      onClick: () => {
        const url = gotoUrl(text);
        if (url) window.open(url, "_blank", "noopener");
      },
    });
  }
  buttons.push({ text: t("Close"), kind: "flat" });
  openDialog({
    title: t("Link"),
    className: "link-copy-dialog",
    content: [h("div", { class: "link-copy-content", text })],
    buttons,
  });
}

export function openNoteLink(href, options = {}) {
  if (!href) return;
  showLinkCopyDialog(href, { showGoto: options.showGoto !== false });
}

export function openDialog({ title = "", content = null, buttons = [], className = "", onClose = null }) {
  const overlay = h("div", { class: "modal-backdrop" });
  const box = h("div", { class: "dialog " + className, role: "dialog", "aria-modal": "true" });
  const header = h("div", { class: "dialog-header" },
    title ? h("div", { class: "dialog-title", text: title }) : null);
  const body = h("div", { class: "dialog-body" });
  if (content) {
    if (Array.isArray(content)) content.forEach(c => c && body.appendChild(c));
    else if (content instanceof Node) body.appendChild(content);
    else body.textContent = String(content);
  }
  const footer = h("div", { class: "dialog-footer" });
  let closed = false;
  const escHandler = () => close();
  const close = () => {
    if (closed) return;
    closed = true;
    popEsc(escHandler);
    overlay.remove();
    if (onClose) onClose();
  };
  const dialog = { overlay, box, body, footer, close, buttonEls: {} };
  for (const button of buttons) {
    if (!button) continue;
    const btn = h("button", {
      type: "button",
      class: "dialog-button " + (button.kind || "flat") + (button.danger ? " danger" : ""),
      text: button.text,
      disabled: Boolean(button.disabled),
      onClick: () => {
        const result = button.onClick ? button.onClick(dialog) : undefined;
        if (result && typeof result.then === "function") {
          result.then(value => {
            if (value !== false && !button.keepOpen) dialog.close();
          }).catch(err => console.error(err));
        } else if (result !== false && !button.keepOpen) {
          dialog.close();
        }
      },
    });
    if (button.name) {
      btn.dataset.action = button.name;
      dialog.buttonEls[button.name] = btn;
    }
    footer.appendChild(btn);
  }
  box.appendChild(header);
  box.appendChild(body);
  if (footer.childNodes.length) box.appendChild(footer);
  overlay.appendChild(box);
  bodyRoot().appendChild(overlay);
  pushEsc(escHandler);
  return dialog;
}

export function confirmDialog({ title, message, confirmText, cancelText, danger = true }) {
  return new Promise(resolve => {
    let answered = false;
    const finish = value => {
      if (answered) return;
      answered = true;
      resolve(value);
    };
    const dialog = openDialog({
      title,
      content: message ? h("div", { class: "dialog-message", text: message }) : null,
      buttons: [
        {
          text: cancelText || t("Cancel"),
          kind: "flat",
          onClick: () => { finish(false); dialog.close(); },
        },
        {
          text: confirmText || t("Delete"),
          kind: "flat",
          danger,
          onClick: () => { finish(true); dialog.close(); },
        },
      ],
      onClose: () => finish(false),
    });
  });
}

function positionPopover(popover, anchorRect, options) {
  const margin = 8;
  const width = popover.offsetWidth;
  const height = popover.offsetHeight;
  let left;
  let top;
  if (options.x !== undefined || options.y !== undefined) {
    left = options.x !== undefined ? options.x : margin;
    top = options.y !== undefined ? options.y : margin;
  } else {
    left = options.align === "right" ? anchorRect.right - width : anchorRect.left;
    top = anchorRect.bottom + 4;
  }
  if (left + width > window.innerWidth - margin) left = window.innerWidth - width - margin;
  if (left < margin) left = margin;
  if (top + height > window.innerHeight - margin) {
    const above = anchorRect ? anchorRect.top - height - 4 : -1;
    if (above >= margin) top = above;
    else top = Math.max(margin, window.innerHeight - height - margin);
  }
  popover.style.left = Math.round(left) + "px";
  popover.style.top = Math.round(top) + "px";
}

export function openPopover(anchor, options = {}) {
  const popover = h("div", { class: "popover " + (options.className || ""), role: "menu" });
  const anchorRect = anchor && anchor.getBoundingClientRect ? anchor.getBoundingClientRect() : null;
  let closed = false;
  const escHandler = () => close();
  const close = () => {
    if (closed) return;
    closed = true;
    popEsc(escHandler);
    popover.remove();
    document.removeEventListener("pointerdown", onDocDown, true);
    window.removeEventListener("resize", onResize);
    if (options.onClose) options.onClose();
  };
  const onDocDown = event => {
    if (!popover.contains(event.target)) close();
  };
  const onResize = () => close();
  for (const item of options.items || []) {
    if (!item) continue;
    if (item.separator) {
      popover.appendChild(h("div", { class: "popover-separator" }));
      continue;
    }
    if (item.header) {
      popover.appendChild(h("div", { class: "popover-header", text: item.header }));
      continue;
    }
    const row = h("button", {
      type: "button",
      class: "popover-item" + (item.checked ? " checked" : "") + (item.danger ? " danger" : "")
        + (item.disabled ? " disabled" : ""),
      disabled: Boolean(item.disabled),
      onMousedown: event => event.preventDefault(),
      onClick: event => {
        event.stopPropagation();
        if (item.disabled) return;
        if (!item.keepOpen) close();
        if (item.onClick) item.onClick();
      },
    });
    row.appendChild(h("span", { class: "popover-check", text: item.checked ? "✓" : "" }));
    row.appendChild(h("span", { class: "popover-label", text: item.text }));
    if (item.suffix) row.appendChild(h("span", { class: "popover-suffix", text: item.suffix }));
    popover.appendChild(row);
  }
  bodyRoot().appendChild(popover);
  positionPopover(popover, anchorRect, options);
  pushEsc(escHandler);
  setTimeout(() => {
    document.addEventListener("pointerdown", onDocDown, true);
    window.addEventListener("resize", onResize);
  }, 0);
  return { element: popover, close };
}

export function openPatternPopover(anchor, patterns, handlers = {}) {
  const popover = h("div", { class: "popover pattern-popover", role: "menu" });
  let closed = false;
  const escHandler = () => close();
  const close = () => {
    if (closed) return;
    closed = true;
    popEsc(escHandler);
    popover.remove();
    document.removeEventListener("pointerdown", onDocDown, true);
  };
  const onDocDown = event => {
    if (!popover.contains(event.target)) close();
  };
  const list = Array.isArray(patterns) ? patterns : [];
  if (list.length === 0) {
    popover.appendChild(h("div", { class: "popover-header", text: t("No patterns") }));
  }
  list.forEach((text, index) => {
    const row = h("button", {
      type: "button",
      class: "popover-item pattern-item",
      dataset: { patternIndex: String(index) },
    }, h("span", { class: "pattern-text", text }));
    let press = null;
    let held = false;
    const clear = () => {
      if (press) {
        clearTimeout(press.timer);
        press = null;
      }
    };
    row.addEventListener("mousedown", event => event.preventDefault());
    row.addEventListener("pointerdown", event => {
      if (event.pointerType === "mouse" && event.button !== 0) return;
      held = false;
      press = { x: event.clientX, y: event.clientY, timer: 0 };
      press.timer = setTimeout(() => {
        press = null;
        held = true;
        close();
        if (handlers.onEdit) handlers.onEdit(index, text);
      }, 500);
    });
    row.addEventListener("pointermove", event => {
      if (press && Math.hypot(event.clientX - press.x, event.clientY - press.y) > 10) clear();
    });
    row.addEventListener("pointerup", clear);
    row.addEventListener("pointercancel", clear);
    row.addEventListener("pointerleave", clear);
    row.addEventListener("click", event => {
      if (held) {
        held = false;
        event.preventDefault();
        event.stopPropagation();
        return;
      }
      close();
      if (handlers.onPick) handlers.onPick(text);
    });
    popover.appendChild(row);
  });
  popover.appendChild(h("div", { class: "popover-separator" }));
  const add = h("button", {
    type: "button", class: "popover-item pattern-add", text: t("Add"),
  });
  add.addEventListener("mousedown", event => event.preventDefault());
  add.addEventListener("click", event => {
    event.stopPropagation();
    close();
    if (handlers.onAdd) handlers.onAdd();
  });
  popover.appendChild(add);
  bodyRoot().appendChild(popover);
  const rect = anchor.getBoundingClientRect();
  positionPopover(popover, rect, { x: rect.left, y: rect.bottom + 4 });
  pushEsc(escHandler);
  setTimeout(() => document.addEventListener("pointerdown", onDocDown, true), 0);
  return { element: popover, close };
}

export function openEmojiPopover(anchor, items, columns, onPick) {
  const popover = h("div", { class: "popover emoji-popover" });
  popover.style.setProperty("--emoji-columns", String(columns || 5));
  const grid = h("div", { class: "emoji-grid" });
  let closed = false;
  const escHandler = () => close();
  const close = () => {
    if (closed) return;
    closed = true;
    popEsc(escHandler);
    popover.remove();
    document.removeEventListener("pointerdown", onDocDown, true);
  };
  const onDocDown = event => {
    if (!popover.contains(event.target)) close();
  };
  for (const emoji of items) {
    grid.appendChild(h("button", {
      type: "button",
      class: "emoji-button",
      text: emoji,
      onMousedown: event => event.preventDefault(),
      onClick: () => {
        close();
        onPick(emoji);
      },
    }));
  }
  popover.appendChild(grid);
  bodyRoot().appendChild(popover);
  const rect = anchor.getBoundingClientRect();
  positionPopover(popover, rect, { x: rect.left, y: rect.bottom + 4 });
  pushEsc(escHandler);
  setTimeout(() => document.addEventListener("pointerdown", onDocDown, true), 0);
  return { element: popover, close };
}
