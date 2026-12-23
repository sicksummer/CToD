import { store } from "./store.js";
import { t } from "./i18n.js";
import { h, clear } from "./util.js";
import { pushEsc, popEsc } from "./dialog.js";
import { searchTodos, eventTags, titleMatches, SEARCH_TAGS } from "./search.js";

// Search titles and notes. Matches are rows like the date view's (buildRow, see
// MainView._buildRow) with the matched text highlighted: clicking a title shows or hides its
// details (all shown at first; collapsed lists the todo ids hidden when coming back from the
// details); swiping left offers Edit (not for a locked todo), Copy to, View and Delete. The tag
// chips filter the matches: one is listed when it has any of the checked tags (tags: the checked
// ones when coming back from the details, else all).
export function openSearchView({
  onOpenDetail, buildRow, initialQuery = "", collapsed = [], tags = null,
} = {}) {
  let closed = false;
  const hidden = new Set(collapsed);
  const checked = new Set(Array.isArray(tags) ? tags : SEARCH_TAGS);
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
  const tagLabels = {
    inTitle: "In title",
    achievable: "Achievable", unachievable: "Unachievable", today: "Today", previous: "Previous",
    future: "Future", completed: "Completed", notCompleted: "Not completed", location: "Location",
    repeat: "Repeat", alarm: "Alarm", notes: "Notes", images: "Images",
  };
  const tagButton = (key, label, onClick) => {
    const button = h("button", { type: "button", class: "search-tag", text: t(label), dataset: { tag: key } });
    button.addEventListener("click", onClick);
    return button;
  };
  // "All": checks every tag, or unchecks them all when they already are.
  const allButton = tagButton("all", "All", () => {
    if (checked.size === SEARCH_TAGS.length) checked.clear();
    else SEARCH_TAGS.forEach(tag => checked.add(tag));
    render();
  });
  const tagButtons = SEARCH_TAGS.map(tag => tagButton(tag, tagLabels[tag], () => {
    if (checked.has(tag)) checked.delete(tag);
    else checked.add(tag);
    render();
  }));
  const tagsRow = h("div", { class: "search-tags" }, allButton, tagButtons);
  const hint = h("div", { class: "search-hint", text: t("Type to search") });
  const empty = h("div", { class: "search-empty", text: t("No matching events") });
  // How many events match.
  const count = h("div", { class: "search-count" });
  const list = h("div", { class: "list search-list" });
  const body = h("div", { class: "search-body" },
    h("div", { class: "search-field-wrap" }, input),
    tagsRow, hint, empty, count, list);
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

  // Edit or View: the details replace the search, which comes back (same query, same hidden
  // details) when they close.
  function openDetail(todoId, viewOnly) {
    const query = input.value;
    const hiddenIds = [...hidden];
    const checkedTags = [...checked];
    close();
    if (onOpenDetail) {
      onOpenDetail(todoId, {
        returnToSearchQuery: query, returnToSearchCollapsed: hiddenIds,
        returnToSearchTags: checkedTags, viewOnly,
      });
    }
  }

  function render() {
    if (closed || !store.state) return;
    const query = input.value;
    const today = store.state.today;
    const results = searchTodos(store.state.todos || [], query).filter(result =>
      (checked.has("inTitle") && titleMatches(query, result.todo.title))
      || eventTags(result.todo, today, store.lastDay(result.todo)).some(tag => checked.has(tag)));
    allButton.classList.toggle("on", checked.size === SEARCH_TAGS.length);
    tagButtons.forEach(button => button.classList.toggle("on", checked.has(button.dataset.tag)));
    const trimmed = query.trim();
    hint.style.display = trimmed === "" ? "" : "none";
    empty.style.display = trimmed !== "" && results.length === 0 ? "" : "none";
    count.textContent = results.length === 1 ? t("1 match") : t("%1 matches", results.length);
    count.style.display = results.length > 0 ? "" : "none";
    const scrollTop = list.scrollTop;
    clear(list);
    for (const result of results) {
      const todo = result.todo;
      list.appendChild(buildRow(todo, list, {
        search: true,
        query,
        expanded: !hidden.has(todo.id),
        onToggle: expanded => {
          if (expanded) hidden.delete(todo.id);
          else hidden.add(todo.id);
          render();
        },
        onEdit: () => openDetail(todo.id, false),
        onView: () => openDetail(todo.id, true),
      }));
    }
    list.scrollTop = scrollTop;
  }

  closeButton.addEventListener("click", close);
  input.addEventListener("input", render);
  render();
  setTimeout(() => input.focus(), 0);
  return { close, render, isOpen: () => !closed };
}
