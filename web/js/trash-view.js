import { store } from "./store.js";
import { t } from "./i18n.js";
import { h, clear, formatShortDate } from "./util.js";
import { openPopover, confirmDialog, showToast, pushEsc, popEsc } from "./dialog.js";

export function openTrashView() {
  let closed = false;
  const closeButton = h("button", { type: "button", class: "round-button", text: "✕", "aria-label": "Close" });
  const clearButton = h("button", { type: "button", class: "trash-clear-button", text: t("Clear all") });
  const header = h("div", { class: "overlay-header" },
    clearButton, h("div", { class: "overlay-title", text: t("Trash") }), closeButton);
  const list = h("div", { class: "list trash-list" });
  const empty = h("div", { class: "empty-label", text: t("Trash is empty") });
  const body = h("div", { class: "trash-body" }, h("div", { class: "list-wrap" }, list, empty));
  const overlay = h("div", { class: "overlay-page trash-page" }, header, body);
  document.body.appendChild(overlay);

  const escHandler = () => close();
  pushEsc(escHandler);

  function close() {
    if (closed) return;
    closed = true;
    unsubscribe();
    popEsc(escHandler);
    overlay.remove();
  }

  const unsubscribe = store.subscribe(detail => {
    if (detail && (detail.kind === "refresh" || detail.kind === "bootstrap"
                   || detail.kind === "settings" || detail.kind === "todos")) render();
  });

  closeButton.addEventListener("click", close);
  clearButton.addEventListener("click", () => {
    const count = store.state.trash.length;
    if (count === 0) return;
    confirmDialog({
      title: t("Clear all"),
      message: t("Permanently delete all %1 tasks in the trash? This cannot be undone.", count),
      confirmText: t("Delete"),
      cancelText: t("Cancel"),
      danger: true,
    }).then(ok => {
      if (ok) store.emptyTrash().catch(err => showToast(err.detail || err.code));
    });
  });

  function render() {
    if (closed || !store.state) return;
    const trash = store.state.trash || [];
    clearButton.textContent = t("Clear all");
    clearButton.disabled = trash.length === 0;
    empty.textContent = t("Trash is empty");
    empty.style.display = trash.length === 0 ? "" : "none";
    const scroll = list.scrollTop;
    clear(list);
    for (const todo of trash) {
      const title = h("div", {
        class: "trash-title" + (todo.done ? " done" : ""),
        text: todo.title,
      });
      let subtitleText = todo.dueDate !== ""
        ? formatShortDate(todo.dueDate) + (todo.dueTime ? " " + todo.dueTime : "")
        : t("No date");
      if (todo.done) subtitleText += " · " + t("Completed");
      const row = h("button", { type: "button", class: "trash-row" },
        title, h("div", { class: "trash-subtitle", text: subtitleText }));
      row.addEventListener("click", () => {
        const items = [
          {
            text: todo.dueDate !== "" ? t("Restore to %1", formatShortDate(todo.dueDate)) : t("Restore"),
            onClick: () => store.restoreTodo(todo.id, false).catch(err => showToast(err.detail || err.code)),
          },
          {
            text: t("Restore to today"),
            onClick: () => store.restoreTodo(todo.id, true).catch(err => showToast(err.detail || err.code)),
          },
        ];
        openPopover(row, { align: "right", items });
      });
      list.appendChild(row);
    }
    list.scrollTop = scroll;
  }

  render();
  return { close, render, isOpen: () => !closed };
}
