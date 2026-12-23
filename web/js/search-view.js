import { store } from "./store.js";
import { t } from "./i18n.js";
import { h, clear } from "./util.js";
import { pushEsc, popEsc } from "./dialog.js";
import { searchTodos, appendHighlighted } from "./search.js";
import { historyLines } from "./history.js";
import { plainText } from "./notes.js";

function searchDateText(todo) {
  if (!todo.dueDate) return t("No date");
  const [year, month, day] = String(todo.dueDate).split("-");
  if (!year || !month || !day) return String(todo.dueDate);
  return `${year}/${month.padStart(2, "0")}/${day.padStart(2, "0")}`;
}

function searchRepeatText(todo) {
  let every;
  if (todo.repeatUnit === "year") every = t("Every year");
  else if (todo.repeatUnit === "hour") every = t("Every %1 hours", todo.repeatEvery);
  else if (todo.repeatUnit === "minute") every = t("Every %1 minutes", todo.repeatEvery);
  else every = todo.repeatEvery === 1 ? t("Every day") : t("Every %1 days", todo.repeatEvery);
  return t("Repeat") + ": " + every;
}

export function openSearchView({ onOpenDetail, initialQuery = "" } = {}) {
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
  input.value = String(initialQuery || "");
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
    const queryText = input.value;
    for (const result of results) {
      const todo = result.todo;
      const title = h("div", { class: "search-result-title" });
      appendHighlighted(title, todo.title || "", queryText);
      const status = h("div", {
        class: "search-result-status" + (todo.done ? " done" : ""),
        text: todo.done ? t("Completed") : t("Not completed"),
      });
      const meta = h("div", { class: "search-result-meta" },
        h("div", { class: "search-result-date", text: t("Date") + ": " + searchDateText(todo) }));
      if (todo.dueTime) {
        meta.appendChild(h("div", { class: "search-result-time", text: t("Time") + ": " + todo.dueTime }));
      }
      if (todo.location) {
        const location = h("div", { class: "search-result-location" });
        location.appendChild(document.createTextNode(t("Location") + ": "));
        appendHighlighted(location, todo.location, queryText);
        meta.appendChild(location);
      }
      if (todo.repeat && !todo.plain) {
        meta.appendChild(h("div", { class: "search-result-repeat", text: searchRepeatText(todo) }));
      }
      let notes = null;
      if (todo.notes) {
        notes = h("div", { class: "search-result-snippet" });
        appendHighlighted(notes, plainText(todo.notes), queryText);
      }
      let images = null;
      if (Array.isArray(todo.images) && todo.images.length) {
        images = h("div", { class: "search-result-images" },
          todo.images.map(src => h("img", { src, alt: "" })));
      }
      const historyParts = historyLines(todo);
      if (todo.uuid) historyParts.push("UUID: " + todo.uuid);
      const history = historyParts.length
        ? h("div", { class: "search-result-history", text: historyParts.join("\n") })
        : null;
      const row = h("button", { type: "button", class: "search-result" },
        title, status, meta, notes, images, history);
      row.addEventListener("click", () => {
        const query = input.value;
        const todoId = todo.id;
        close();
        if (onOpenDetail) onOpenDetail(todoId, { returnToSearchQuery: query });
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
