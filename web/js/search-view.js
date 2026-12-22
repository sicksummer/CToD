import { store } from "./store.js";
import { t } from "./i18n.js";
import { h, clear } from "./util.js";
import { pushEsc, popEsc } from "./dialog.js";
import { searchTodos } from "./search.js";
import { historyLabel } from "./history.js";

export function openSearchView({ onOpenDetail } = {}) {
  let closed = false;
  const closeButton = h("button", { type: "button", class: "round-button", text: "✕", "aria-label": "Close" });
  const header = h("div", { class: "overlay-header" },
    h("div", { class: "overlay-spacer" }),
    h("div", { class: "overlay-title", text: t("Search") }),
    closeButton);
  const input = h("input", {
    type: "search", class: "text-input search-input",
    placeholder: t("Search title and notes"),
    autocomplete: "off", spellcheck: false,
  });
  const hint = h("div", { class: "search-hint", text: t("Type to search") });
  const empty = h("div", { class: "search-empty", text: t("No matching events") });
  const list = h("div", { class: "list search-list" });
  const body = h("div", { class: "search-body" },
    h("div", { class: "search-field-wrap" }, input),
    hint, empty, list);
  const overlay = h("div", { class: "overlay-page search-page" }, header, body);
  document.body.appendChild(overlay);

  const escHandler = () => close();
  pushEsc(escHandler);
  const unsubscribe = store.subscribe(detail => {
    if (detail && (detail.kind === "refresh" || detail.kind === "bootstrap"
                   || detail.kind === "settings" || detail.kind === "todos")) {
      render();
    }
  });

  function close() {
    if (closed) return;
    closed = true;
    unsubscribe();
    popEsc(escHandler);
    overlay.remove();
  }

  function render() {
    if (closed || !store.state) return;
    const query = input.value;
    const results = searchTodos(store.state.todos || [], query);
    const trimmed = query.trim();
    hint.style.display = trimmed === "" ? "" : "none";
    empty.style.display = trimmed !== "" && results.length === 0 ? "" : "none";
    clear(list);
    for (const result of results) {
      const history = historyLabel(result.todo);
      const row = h("button", { type: "button", class: "search-result" },
        h("div", { class: "search-result-title", text: result.title }),
        result.notesSnippet
          ? h("div", { class: "search-result-snippet", text: result.notesSnippet })
          : null,
        history ? h("div", { class: "search-result-history", text: history }) : null);
      row.addEventListener("click", () => {
        close();
        if (onOpenDetail) onOpenDetail(result.todo.id);
      });
      list.appendChild(row);
    }
  }

  closeButton.addEventListener("click", close);
  input.addEventListener("input", render);
  render();
  setTimeout(() => input.focus(), 0);
  return { close, render, isOpen: () => !closed };
}
