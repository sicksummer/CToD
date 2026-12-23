import { store } from "./store.js";
import { t } from "./i18n.js";
import {
  h, clear, iconEl, formatStamp,
  addDaysIso, parseIsoDate, copyRich, firstDayOfWeek,
} from "./util.js";
import { Calendar } from "./calendar.js";
import { renderNotes, plainText, notesToHtml, runsToJs, parseFormat } from "./notes.js";
import { showImageViewer } from "./image-viewer.js";
import { openDialog, confirmDialog, openPopover, showToast, openNoteLink } from "./dialog.js";
import { openSearchView } from "./search-view.js";
import { appendHighlighted, highlightMatches } from "./search.js";
import { historyLabel, historyLines } from "./history.js";

function repeatEveryText(unit, every) {
  if (unit === "year") return t("Every year");
  if (unit === "hour") return t("Every %1 hours", every);
  if (unit === "minute") return t("Every %1 minutes", every);
  return every === 1 ? t("Every day") : t("Every %1 days", every);
}

function repeatText(todo) {
  return t("Repeat") + ": " + repeatEveryText(todo.repeatUnit, todo.repeatEvery);
}

function selectedDateText(iso) {
  const [year, month, day] = String(iso || "").split("-");
  if (!year || !month || !day) return "";
  return `${year}/${month.padStart(2, "0")}/${day.padStart(2, "0")}`;
}

// A search result's details: its date first, then the history, then its uuid (shown, not searched).
function searchHistoryLabel(todo) {
  const date = todo.dueDate
    ? formatStamp(todo.dueDate + (todo.dueTime ? " " + todo.dueTime : ""))
    : t("No date");
  const lines = [t("Date") + ": " + date, ...historyLines(todo)];
  if (todo.uuid) lines.push("UUID: " + todo.uuid);
  return lines.join("\n");
}

function dueLabel(todo) {
  if (!todo.dueDate) return "";
  const day = parseIsoDate(todo.dueDate);
  const today = parseIsoDate(store.state.today);
  const days = Math.round((day - today) / 86400000);
  let text;
  if (days === 0) text = t("Today");
  else if (days === 1) text = t("Tomorrow");
  else if (days === -1) text = t("Yesterday");
  else {
    const y = day.getFullYear();
    const m = day.getMonth() + 1;
    const d = day.getDate();
    text = y === today.getFullYear() ? `${m}/${d}` : `${y}/${m}/${d}`;
  }
  return todo.dueTime ? `${text} ${todo.dueTime}` : text;
}

export class MainView {
  constructor(root, callbacks = {}) {
    this.root = root;
    this.callbacks = callbacks;
    this.calendar = null;
    this._drag = null;
    this._openSwipe = null;
    this._suppressClick = false;
    this._syncResultTimer = null;
    this.root.classList.add("main-view");
    this._build();
    this._onResize = () => {
      if (this.calendar && store.state && store.state.calendarShown) {
        this.calendar.setHeightBudget(Math.round(this.root.clientHeight * 0.55));
      }
    };
    window.addEventListener("resize", this._onResize);
    document.addEventListener("click", event => {
      if (!this._suppressClick) return;
      this._suppressClick = false;
      event.preventDefault();
      event.stopPropagation();
    }, true);
    document.addEventListener("pointerdown", event => {
      if (this._openSwipe && !this._openSwipe.rowWrap.contains(event.target)) {
        this._closeSwipe();
      }
    }, true);
  }

  _build() {
    this.topbarStatus = h("button", { type: "button", class: "day-status topbar-status" },
      iconEl("sync", 14, "#007AFF"),
      h("span", { class: "day-status-text" }));
    this.topbarStatus.addEventListener("click", () => this.refreshFromServer());
    this.saveStatus = h("div", { class: "save-status", "aria-live": "polite" });
    this.saveStatus.hidden = true;
    this.syncResult = h("div", { class: "sync-result", "aria-live": "polite" });
    this.syncResult.hidden = true;
    this.backButton = h("button", { type: "button", class: "round-icon-button", text: "✕", "aria-label": "Back" });
    this.topbarTitle = h("div", { class: "topbar-title" });
    this.moreButton = h("button", { type: "button", class: "more-button", text: "•••" });
    const topbar = h("header", { class: "topbar" },
      this.topbarStatus, this.saveStatus, this.syncResult, this.backButton, this.topbarTitle, this.moreButton);
    this.backButton.addEventListener("click", () => this.goBack());
    this.moreButton.addEventListener("click", () => this.openMainMenu());

    this.calendarHost = h("div", { class: "calendar-host" });
    this.calSeparator = h("div", { class: "cal-separator" });
    this.dayHeader = h("div", { class: "day-header" });
    this.progressBox = h("div", { class: "day-progress" });
    this.dayList = h("div", { class: "list day-list" });
    this.dayEmpty = h("div", { class: "empty-label", text: t("No tasks") });
    this.dayListWrap = h("div", { class: "list-wrap" }, this.dayList, this.dayEmpty);
    this.dateView = h("div", { class: "date-view" },
      this.calendarHost, this.calSeparator, this.dayHeader, this.progressBox, this.dayListWrap);

    this.content = h("div", { class: "main-content" }, this.dateView);

    this.fab = h("button", { type: "button", class: "fab", text: "+", "aria-label": "Add" });
    this.fab.addEventListener("click", () => this._addFromCurrentView());

    this.root.appendChild(topbar);
    this.root.appendChild(this.content);
    this.root.appendChild(this.fab);
  }

  _ensureCalendar() {
    if (this.calendar) return this.calendar;
    this.calendar = new Calendar(this.calendarHost, {
      selectedDate: store.state.selectedDate,
      today: store.state.today,
      markers: store.dueDays(),
      minimumDay: "",
      lunar: true,
      responsive: true,
      heightBudget: Math.round(this.root.clientHeight * 0.55),
      weekStart: firstDayOfWeek(),
      onPick: date => {
        if (!store.state || store.state.selectedDate === date) return;
        store.state.selectedDate = date;
        store.emit({ kind: "date" });
      },
      onHold: date => this._handleDayHold(date),
    });
    return this.calendar;
  }

  _closeSwipe() {
    if (this._openSwipe && this._openSwipe.close) {
      const close = this._openSwipe.close;
      this._openSwipe = null;
      close();
    }
  }

  _addFromCurrentView() {
    const state = store.state;
    if (!state) return;
    this.callbacks.onOpenDetail(-1, { defaultDate: state.selectedDate });
  }

  openSearch(initialQuery = "", collapsed = [], tags = null) {
    return openSearchView({
      initialQuery,
      collapsed,
      tags,
      buildRow: (todo, list, options) => this._buildRow(todo, "search", list, options),
      onOpenDetail: (todoId, options = {}) => this.callbacks.onOpenDetail(todoId, options),
    });
  }

  _handleDayHold(date) {
    store.state.selectedDate = date;
    store.emit({ kind: "date" });
    // The picked day: today's event when it is today or earlier, else on that later day.
    this.callbacks.onOpenDetail(-1, { defaultDate: date });
  }

  _shiftDay(delta) {
    const state = store.state;
    if (!state) return;
    const target = delta === 0 ? state.today : addDaysIso(state.selectedDate, delta);
    if (!target || target === state.selectedDate) return;
    state.selectedDate = target;
    store.emit({ kind: "date" });
  }

  // The main page has no sub-views to go back from (the back gesture leaves it to the browser).
  goBack() {
    return false;
  }

  openMainMenu() {
    openPopover(this.moreButton, {
      align: "right",
      items: [
        { text: t("Trash"), onClick: () => this.callbacks.onOpenTrash() },
        { text: t("AMap key…"), onClick: () => this.openAmapDialog() },
        { text: t("Search…"), onClick: () => this.openSearch() },
        { text: t("About"), onClick: () => this.openAboutDialog() },
        { separator: true },
        { text: t("Log out"), danger: true, onClick: () => this.callbacks.onLogout() },
      ],
    });
  }

  openAmapDialog() {
    const settings = store.state.settings || {};
    const keyInput = h("input", {
      type: "text", class: "text-input", placeholder: t("Web service key"),
      value: settings.amapKey || "", autocomplete: "off", spellcheck: false,
    });
    const secretInput = h("input", {
      type: "text", class: "text-input", placeholder: t("Signature secret (optional)"),
      value: settings.amapSecret || "", autocomplete: "off", spellcheck: false,
    });
    openDialog({
      title: t("AMap key"),
      className: "form-dialog",
      content: [
        h("div", {
          class: "dialog-hint",
          text: t("Web service key from the AMap console, needed for place search and address lookup. Without it the map can still be dragged and navigation opens an AMap search."),
        }),
        keyInput,
        secretInput,
      ],
      buttons: [
        { text: t("Cancel"), kind: "flat" },
        {
          text: t("Save"), kind: "flat", name: "save",
          onClick: async dialog => {
            try {
              await store.updateSettings({ amapKey: keyInput.value, amapSecret: secretInput.value });
              dialog.close();
            } catch (err) {
              showToast(err.detail || err.code);
            }
            return false;
          },
        },
      ],
    });
  }

  openAboutDialog() {
    const versionLabel = h("div", { class: "about-line", text: t("Version %1", store.state.appInfo.version || "") });
    const authorLabel = h("div", { class: "about-line", text: t("Author: %1", store.state.appInfo.author || "") });
    openDialog({
      title: "CToD",
      content: [versionLabel, authorLabel],
      buttons: [{ text: t("OK"), kind: "flat" }],
    });
  }

  openDeleteDialog(todo) {
    confirmDialog({
      title: t("Delete task?"),
      message: t("“%1” will be moved to the trash, where it can be restored.", todo.title),
      confirmText: t("Delete"),
      cancelText: t("Cancel"),
      danger: true,
    }).then(ok => {
      if (ok) store.deleteTodo(todo.id).catch(err => showToast(err.detail || err.code));
    });
  }

  // onCopied(copyId) runs after a successful copy (the details page closes then).
  openCopyDialog(todo, onCopied = null) {
    const today = store.state.today;
    let selectedDay = addDaysIso(today, 1);
    const todayRadio = h("input", { type: "radio", name: "copy-day", checked: true });
    const otherRadio = h("input", { type: "radio", name: "copy-day" });
    const calendarHost = h("div", { class: "copy-calendar" });
    const pastLabel = h("div", { class: "dialog-error", text: t("Choose today or a later day") });
    const todayRow = h("label", { class: "radio-row" }, todayRadio, h("span", { text: t("Today") }));
    const otherRow = h("label", { class: "radio-row" }, otherRadio, h("span", { text: t("Another day") }));
    let calendar = null;
    const update = () => {
      const showCalendar = otherRadio.checked;
      calendarHost.style.display = showCalendar ? "" : "none";
      const day = todayRadio.checked ? today : selectedDay;
      const valid = day >= today;
      pastLabel.style.display = valid ? "none" : "";
      if (dialog.buttonEls.copy) dialog.buttonEls.copy.disabled = !valid;
    };
    const dialog = openDialog({
      title: t("Copy to"),
      className: "copy-dialog",
      content: [todayRow, otherRow, calendarHost, pastLabel],
      buttons: [
        { text: t("Cancel"), kind: "flat" },
        {
          text: t("Copy"), kind: "flat", name: "copy",
          onClick: async d => {
            const day = todayRadio.checked ? today : selectedDay;
            if (day < today) return false;
            try {
              const copyId = await store.copyTodo(todo.id, day);
              d.close();
              if (onCopied) onCopied(copyId);
            } catch (err) {
              showToast(err.detail || err.code);
            }
            return false;
          },
        },
      ],
    });
    calendar = new Calendar(calendarHost, {
      selectedDate: selectedDay,
      today,
      markers: null,
      minimumDay: "",
      lunar: false,
      responsive: false,
      weekStart: firstDayOfWeek(),
      onPick: day => {
        selectedDay = day;
        update();
      },
    });
    calendarHost.style.display = "none";
    todayRadio.addEventListener("change", update);
    otherRadio.addEventListener("change", update);
    update();
  }

  _openNotesMenu(todo, notesEl, x, y) {
    const selection = window.getSelection();
    let selected = "";
    let range = null;
    if (selection && selection.rangeCount > 0) {
      const candidate = selection.getRangeAt(0);
      if (notesEl.contains(candidate.commonAncestorContainer)) {
        range = candidate;
        selected = selection.toString().replace(/\uFFFC/g, "");
      }
    }
    openPopover(null, {
      x, y,
      items: [
        {
          text: t("Copy"),
          disabled: !selected,
          onClick: () => {
            let html = "";
            if (range) {
              const container = document.createElement("div");
              container.appendChild(range.cloneContents());
              for (const img of container.querySelectorAll("img")) {
                const src = img.getAttribute("src") || "";
                try { img.setAttribute("src", new URL(src, window.location.href).href); } catch { /* keep */ }
              }
              for (const a of container.querySelectorAll("a")) {
                const href = a.getAttribute("href") || "";
                if (href) {
                  try { a.setAttribute("href", new URL(href, window.location.href).href); } catch { /* keep */ }
                }
              }
              html = container.innerHTML;
            }
            copyRich({ text: selected, html });
          },
        },
        {
          text: t("Copy all"),
          onClick: () => {
            const notes = todo.notes || "";
            const images = todo.images || [];
            const runs = runsToJs(notes, parseFormat(todo.notesFormat));
            const absolute = url => {
              try { return new URL(url, window.location.href).href; } catch { return url; }
            };
            copyRich({
              text: plainText(notes),
              html: notesToHtml(notes, images, runs, absolute),
              custom: { notes, images: [...images], runs },
            });
          },
        },
      ],
    });
  }

  _toggleDone(todo, button, hideWhenDone) {
    const run = done => {
      store.setDone(todo.id, done).catch(err => showToast(err.detail || err.code));
    };
    if (todo.done) {
      run(false);
      return;
    }
    if (!hideWhenDone) {
      run(true);
      return;
    }
    if (button.dataset.pending === "1") {
      button.dataset.pending = "";
      if (button._hideTimer) clearTimeout(button._hideTimer);
      button.classList.remove("pending");
      return;
    }
    button.dataset.pending = "1";
    button.classList.add("pending");
    button._hideTimer = setTimeout(() => {
      button.dataset.pending = "";
      button.classList.remove("pending");
      run(true);
    }, 700);
  }

  _buildDoneButton(todo, locked, hideWhenDone) {
    const enabled = !todo.carried && !locked && !todo.plain;
    const button = h("button", {
      type: "button",
      class: "row-done",
      "aria-label": "Complete",
      disabled: !enabled,
    });
    if (todo.carried) {
      // A carried-over record shows a gray loop icon (it is not in the trash).
      button.appendChild(iconEl("repeat", 22, "#8E8E93"));
    } else if (todo.plain) {
      // A todo that cannot be completed (a record) gets a notebook instead of the circle.
      button.appendChild(iconEl("book", 22, "#8E8E93"));
    } else {
      const circle = h("span", { class: "done-circle" });
      if (todo.done) circle.classList.add("done");
      button.appendChild(circle);
    }
    if (enabled) {
      button.addEventListener("click", event => {
        event.stopPropagation();
        this._toggleDone(todo, button, hideWhenDone);
      });
    }
    return button;
  }

  // options: a search result (see search-view.js), { search: true, query, fields, expanded,
  // onToggle(expanded), onEdit(), onView() }: the title, notes and location with the matches
  // highlighted (fields: the Set of the searched ones), the details shown or hidden by the search
  // (all shown at first), the date first and the uuid last in them, and the actions Edit (not when locked), Copy to, View and Delete.
  _buildRow(todo, viewKind, list, options = null) {
    const search = Boolean(options && options.search);
    const locked = store.locked(todo);
    const reorderable = !search;
    const hideWhenDone = search ? false : !store.state.showCompleted;
    const expanded = search ? Boolean(options.expanded) : todo.expanded;

    const rowWrap = h("div", {
      class: "row-wrap" + (expanded ? "" : " collapsed") + (search ? " search-row" : ""),
      dataset: { todoId: String(todo.id) },
    });

    const children = [];
    if (todo.conflict) {
      const conflictButton = h("button", {
        type: "button",
        class: "row-conflict",
        title: t("Resolve conflict"),
        "aria-label": t("Resolve conflict"),
      }, h("span", { class: "conflict-badge", text: "!" }));
      conflictButton.addEventListener("click", event => {
        event.stopPropagation();
        if (this.callbacks.onOpenConflict) this.callbacks.onOpenConflict(todo.id);
      });
      children.push(conflictButton);
    }
    children.push(this._buildDoneButton(todo, locked, hideWhenDone));

    const main = h("div", { class: "row-main" });
    const titleLine = h("div", { class: "row-title-line" });
    const titleEl = h("span", {
      class: "row-title" + (todo.done || todo.carried ? " muted" : "") + (search ? " wrap" : ""),
    });
    if (search) appendHighlighted(titleEl, todo.title, options.fields.has("title") ? options.query : "");
    else titleEl.textContent = todo.title;
    titleLine.appendChild(titleEl);
    // Status icons (location, repeat, alarm) on the right of the title, whether expanded or not.
    const hasAlarm = todo.dueDate !== "" && todo.dueTime !== "";
    const showLocationIcon = todo.location !== "";
    if (showLocationIcon || (!todo.plain && (todo.repeat || hasAlarm))) {
      const icons = h("div", { class: "status-icons" });
      if (showLocationIcon) {
        icons.appendChild(h("span", { class: "status-icon", title: todo.location }, iconEl("navigation", 18, "#007AFF")));
      }
      if (!todo.plain && todo.repeat) {
        icons.appendChild(h("span", { class: "status-icon repeat-indicator", title: repeatText(todo) }, iconEl("repeat", 18, "#007AFF")));
      }
      if (!todo.plain && hasAlarm) {
        icons.appendChild(h("span", { class: "status-icon", title: dueLabel(todo) }, iconEl("alarm", 18, "#007AFF")));
      }
      titleLine.appendChild(icons);
    }
    if (!expanded && todo.hasNotes) {
      titleLine.appendChild(h("span", { class: "notes-indicator" }, iconEl("notes", 18, "#8E8E93")));
    }
    let suppressTitleClick = 0;
    titleLine.addEventListener("click", event => {
      if (event.target.closest(".navigate-button")) return;
      if (Date.now() < suppressTitleClick) {
        event.preventDefault();
        event.stopPropagation();
        return;
      }
      if (this._openSwipe) {
        this._closeSwipe();
        return;
      }
      if (search) options.onToggle(!expanded);
      else store.setExpanded(todo.id, !todo.expanded);
    });
    main.appendChild(titleLine);

    if (expanded && todo.hasNotes) {
      const notesEl = h("div", { class: "notes-view" });
      notesEl.appendChild(renderNotes(todo.notes, todo.images, todo.notesFormat, {
        onImageClick: url => showImageViewer(url),
        onLinkClick: href => openNoteLink(href),
      }));
      if (search && options.fields.has("notes")) highlightMatches(notesEl, options.query);
      // Right-clicking notes shows no menu (the browser's default one included).
      notesEl.addEventListener("contextmenu", event => {
        event.preventDefault();
        event.stopPropagation();
      });
      let notePress = null;
      notesEl.addEventListener("pointerdown", event => {
        if (event.pointerType === "mouse") return;
        const x = event.clientX;
        const y = event.clientY;
        notePress = setTimeout(() => {
          notePress = null;
          this._openNotesMenu(todo, notesEl, x, y);
        }, 500);
      });
      notesEl.addEventListener("pointermove", () => {
        if (notePress) { clearTimeout(notePress); notePress = null; }
      });
      notesEl.addEventListener("pointerup", () => {
        if (notePress) { clearTimeout(notePress); notePress = null; }
      });
      notesEl.addEventListener("pointercancel", () => {
        if (notePress) { clearTimeout(notePress); notePress = null; }
      });
      main.appendChild(notesEl);
    }

    if (expanded) {
      if (search && todo.location) {
        const locationEl = h("div", { class: "search-location", text: t("Location") + ": " });
        appendHighlighted(locationEl, todo.location, options.fields.has("address") ? options.query : "");
        main.appendChild(locationEl);
      }
      const details = h("div", { class: "row-details" });
      details.appendChild(h("div", {
        class: "history-label",
        text: search ? searchHistoryLabel(todo) : historyLabel(todo),
      }));
      main.appendChild(details);
    }
    children.push(main);

    const rowCard = h("div", { class: "row-card" }, children);

    const actions = [];
    if (search) {
      if (!locked) actions.push({ label: t("Edit"), cls: "edit", onClick: () => options.onEdit() });
      actions.push({ label: t("Copy to"), cls: "copy", onClick: () => this.openCopyDialog(todo) });
      actions.push({ label: t("View"), cls: "view", onClick: () => options.onView() });
      actions.push({ label: t("Delete"), cls: "delete", onClick: () => this.openDeleteDialog(todo) });
    } else if (todo.carried) {
      actions.push({ label: t("Copy"), cls: "copy", onClick: () => this.openCopyDialog(todo) });
      actions.push({ label: t("Delete"), cls: "delete", onClick: () => this.openDeleteDialog(todo) });
    } else if (locked) {
      actions.push({ label: t("View"), cls: "view", onClick: () => this.callbacks.onOpenDetail(todo.id, {}) });
      actions.push({ label: t("Copy"), cls: "copy", onClick: () => this.openCopyDialog(todo) });
      actions.push({ label: t("Delete"), cls: "delete", onClick: () => this.openDeleteDialog(todo) });
    } else {
      actions.push({ label: t("Edit"), cls: "edit", onClick: () => this.callbacks.onOpenDetail(todo.id, {}) });
      actions.push({ label: t("Delete"), cls: "delete", onClick: () => this.openDeleteDialog(todo) });
    }
    const actionWidth = search ? 64 : 72;
    const actionsWidth = actions.length * actionWidth + (actions.length - 1) * 6 + 8;
    const actionsEl = h("div", { class: "row-actions" });
    actions.forEach(action => {
      const button = h("button", {
        type: "button", class: "swipe-action " + action.cls, text: action.label,
      });
      button.addEventListener("click", event => {
        event.stopPropagation();
        setSwipe(false);
        action.onClick();
      });
      actionsEl.appendChild(button);
    });

    let swipeOpen = false;
    const setSwipe = (open, animate = true) => {
      if (open && this._openSwipe && this._openSwipe.rowWrap !== rowWrap) {
        this._closeSwipe();
      }
      swipeOpen = open;
      rowWrap.classList.toggle("swipe-open", open);
      rowCard.style.transition = animate ? "" : "none";
      rowCard.style.transform = open ? `translateX(-${actionsWidth}px)` : "translateX(0)";
      if (open) {
        this._openSwipe = { rowWrap, close: () => setSwipe(false) };
      } else if (this._openSwipe && this._openSwipe.rowWrap === rowWrap) {
        this._openSwipe = null;
      }
    };

    rowCard.addEventListener("wheel", event => {
      if (Math.abs(event.deltaX) <= Math.abs(event.deltaY)) return;
      if (event.deltaX < -4) {
        event.preventDefault();
        setSwipe(true);
      } else if (event.deltaX > 4) {
        event.preventDefault();
        setSwipe(false);
      }
    }, { passive: false });

    let press = null;
    const onPointerMove = event => {
      if (!press || event.pointerId !== press.id || press.dragging) return;
      const dx = event.clientX - press.x;
      const dy = event.clientY - press.y;
      if (!press.moved && Math.hypot(dx, dy) > 8) {
        press.moved = true;
        if (press.dragTimer) { clearTimeout(press.dragTimer); press.dragTimer = null; }
      }
      if (!press.moved) return;
      if (!press.swiping && Math.abs(dx) > Math.abs(dy) * 1.2 && Math.abs(dx) > 6) {
        press.swiping = true;
        rowCard.style.transition = "none";
      }
      if (press.swiping) {
        const offset = Math.max(0, Math.min(actionsWidth, press.startOffset - dx));
        press.offset = offset;
        rowCard.style.transform = `translateX(-${offset}px)`;
        if (event.cancelable) event.preventDefault();
      }
    };
    const onPointerUp = event => {
      if (!press || event.pointerId !== press.id) return;
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerup", onPointerUp);
      window.removeEventListener("pointercancel", onPointerUp);
      const state = press;
      press = null;
      if (state.dragTimer) clearTimeout(state.dragTimer);
      if (state.dragging) return;
      if (state.moved || state.swiping) suppressTitleClick = Date.now() + 350;
      if (state.swiping) {
        const offset = state.offset !== undefined ? state.offset : state.startOffset;
        setSwipe(offset > 40, true);
      }
    };
    rowCard.addEventListener("pointerdown", event => {
      if (event.pointerType === "mouse" && event.button !== 0) return;
      if (event.target.closest("button, .notes-view, a, img")) return;
      press = {
        id: event.pointerId, x: event.clientX, y: event.clientY, moved: false,
        swiping: false, dragging: false, startOffset: swipeOpen ? actionsWidth : 0,
        dragTimer: null,
      };
      if (reorderable) {
        const startX = event.clientX;
        const startY = event.clientY;
        press.dragTimer = setTimeout(() => {
          if (!press || press.moved || press.swiping) return;
          press.dragging = true;
          this._startDrag(todo, rowWrap, list, startX, startY, press.id);
        }, 500);
      }
      window.addEventListener("pointermove", onPointerMove, { passive: false });
      window.addEventListener("pointerup", onPointerUp);
      window.addEventListener("pointercancel", onPointerUp);
    });

    rowWrap.appendChild(actionsEl);
    rowWrap.appendChild(rowCard);
    return rowWrap;
  }

  _startDrag(todo, rowWrap, list, startX, startY, pointerId) {
    if (this._drag) return;
    this._closeSwipe();
    this._suppressClick = true;
    const rect = rowWrap.getBoundingClientRect();
    const rows = [...list.children].filter(el => el.classList.contains("row-wrap"));
    const visibleIds = rows.map(r => Number(r.dataset.todoId));
    const originalIndex = visibleIds.indexOf(todo.id);
    const offsetY = startY - rect.top;
    const placeholder = h("div", { class: "row-placeholder", style: `height:${rect.height}px` });
    list.insertBefore(placeholder, rowWrap);
    rowWrap.classList.add("dragging-row");
    Object.assign(rowWrap.style, {
      position: "fixed", left: rect.left + "px", top: rect.top + "px",
      width: rect.width + "px", zIndex: "60", pointerEvents: "none",
    });
    document.body.appendChild(rowWrap);
    const drag = {
      todo, rowWrap, list, placeholder, offsetY, pointerId, pointerY: startY,
      visibleIds, originalIndex, insertion: originalIndex, others: [], raf: 0,
    };
    this._drag = drag;

    const update = () => {
      if (this._drag !== drag) return;
      rowWrap.style.top = (drag.pointerY - drag.offsetY) + "px";
      const others = [...list.children].filter(el =>
        el.classList.contains("row-wrap") && el !== rowWrap);
      drag.others = others;
      let index = others.length;
      for (let i = 0; i < others.length; i++) {
        const r = others[i].getBoundingClientRect();
        if (drag.pointerY < r.top + r.height / 2) {
          index = i;
          break;
        }
      }
      drag.insertion = index;
      if (index < others.length) {
        if (placeholder.nextSibling !== others[index]) list.insertBefore(placeholder, others[index]);
      } else if (list.lastChild !== placeholder) {
        list.appendChild(placeholder);
      }
    };
    const tick = () => {
      if (this._drag !== drag) return;
      const listRect = list.getBoundingClientRect();
      const zone = 56;
      let step = 0;
      if (drag.pointerY < listRect.top + zone) {
        step = -Math.min(1, (listRect.top + zone - drag.pointerY) / zone) * 14;
      } else if (drag.pointerY > listRect.bottom - zone) {
        step = Math.min(1, (drag.pointerY - listRect.bottom + zone) / zone) * 14;
      }
      if (step !== 0) {
        const max = Math.max(0, list.scrollHeight - list.clientHeight);
        const before = list.scrollTop;
        list.scrollTop = Math.max(0, Math.min(max, before + step));
        if (list.scrollTop !== before) update();
      }
      drag.raf = requestAnimationFrame(tick);
    };

    const onMove = event => {
      if (event.pointerId !== drag.pointerId) return;
      if (event.cancelable) event.preventDefault();
      drag.pointerY = event.clientY;
      update();
    };
    const onTouchMove = event => {
      if (event.cancelable) event.preventDefault();
    };
    const cleanup = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onUp);
      document.removeEventListener("touchmove", onTouchMove, { capture: true });
      cancelAnimationFrame(drag.raf);
    };
    const finish = () => {
      if (this._drag !== drag) return;
      cleanup();
      this._drag = null;
      rowWrap.remove();
      placeholder.remove();
      const othersIds = drag.visibleIds.filter(id => id !== todo.id);
      let targetId = null;
      if (drag.insertion > drag.originalIndex) targetId = othersIds[drag.insertion - 1];
      else if (drag.insertion < drag.originalIndex) targetId = othersIds[drag.insertion];
      this.render();
      if (targetId !== null && targetId !== undefined) {
        store.moveTodo(todo.id, targetId).catch(err => showToast(err.detail || err.code));
      }
      setTimeout(() => { this._suppressClick = false; }, 0);
    };
    const onUp = event => {
      if (event.pointerId !== drag.pointerId) return;
      finish();
    };
    window.addEventListener("pointermove", onMove, { passive: false });
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);
    document.addEventListener("touchmove", onTouchMove, { capture: true, passive: false });
    update();
    drag.raf = requestAnimationFrame(tick);
  }

  renderDateView() {
    const state = store.state;
    {
      this.calendarHost.style.display = state.calendarShown ? "" : "none";
      this.calSeparator.style.display = state.calendarShown ? "" : "none";
      if (state.calendarShown) {
        const calendar = this._ensureCalendar();
        calendar.setData({
          selectedDate: state.selectedDate,
          today: state.today,
          markers: store.dueDays(),
          minimumDay: "",
          weekStart: firstDayOfWeek(),
          responsive: true,
          lunar: true,
          heightBudget: () => Math.round(this.root.clientHeight * 0.55),
        });
      }
      this._renderDayHeader();
      this._renderProgress();
      this._renderList(this.dayList, this.dayEmpty, store.dayTodos().map(todo => this._buildRow(todo, "day", this.dayList)));
    }
    // Also for a past selected day: a new event is then created for today (see detail-view.js).
    this.fab.style.display = "";
  }

  _renderList(list, emptyEl, rows) {
    const scroll = list.scrollTop;
    clear(list);
    rows.forEach(row => list.appendChild(row));
    emptyEl.style.display = rows.length === 0 ? "" : "none";
    list.scrollTop = scroll;
  }

  _renderDayHeader() {
    const state = store.state;

    const hiding = !state.showCompleted;
    const completedToggle = h("button", {
      type: "button", class: "icon-button completed-toggle" + (hiding ? " active" : ""),
      title: hiding ? t("Show completed") : t("Hide completed"),
      "aria-label": hiding ? t("Show completed") : t("Hide completed"),
    });
    if (hiding) completedToggle.appendChild(h("span", { class: "icon-active-bg" }));
    completedToggle.appendChild(iconEl("doneAll", 20, hiding ? "#FFFFFF" : "#007AFF"));
    completedToggle.addEventListener("click", () => {
      store.setViewSetting("showCompleted", !store.state.showCompleted)
        .catch(err => showToast(err.detail || err.code));
    });

    const calendarToggle = h("button", {
      type: "button", class: "icon-button calendar-toggle",
      title: state.calendarShown ? t("Hide calendar") : t("Show calendar"),
      "aria-label": state.calendarShown ? t("Hide calendar") : t("Show calendar"),
    });
    calendarToggle.appendChild(state.calendarShown
      ? iconEl("expandLess", 24, "#007AFF")
      : iconEl("calendar", 20, "#007AFF"));
    calendarToggle.addEventListener("click", () => {
      store.setViewSetting("calendarShown", !store.state.calendarShown)
        .catch(err => showToast(err.detail || err.code));
    });

    const dayButton = (className, icon, label, delta, disabled = false) => {
      const button = h("button", {
        type: "button",
        class: "icon-button day-nav " + className,
        title: label, "aria-label": label, disabled,
      }, iconEl(icon, icon === "today" ? 20 : 24, "#007AFF"));
      button.addEventListener("click", () => this._shiftDay(delta));
      return button;
    };
    const isToday = state.selectedDate === state.today;

    clear(this.dayHeader);
    this.dayHeader.appendChild(h("div", { class: "day-title-wrap" }));
    this.dayHeader.appendChild(h("div", {
      class: "selected-date", text: selectedDateText(state.selectedDate),
    }));
    this.dayHeader.appendChild(dayButton("previous-day", "chevronLeft", t("Previous day"), -1));
    this.dayHeader.appendChild(dayButton("today-day", "today", t("Today"), 0, isToday));
    this.dayHeader.appendChild(dayButton("next-day", "chevronRight", t("Next day"), 1));
    this.dayHeader.appendChild(completedToggle);
    this.dayHeader.appendChild(calendarToggle);
  }

  _renderProgress() {
    const counts = store.dayCounts(store.state.selectedDate);
    clear(this.progressBox);
    if (counts.total <= 0) {
      this.progressBox.style.display = "none";
      return;
    }
    this.progressBox.style.display = "";
    const percent = Math.round(100 * counts.done / counts.total);
    const labelRow = h("div", { class: "progress-row" },
      h("div", { class: "progress-label", text: t("Completed %1 / %2", counts.done, counts.total) }),
      h("div", {
        class: "progress-percent" + (counts.done > 0 && counts.done === counts.total ? " full" : ""),
        text: percent + "%",
      }));
    const bar = h("div", { class: "progress-bar" },
      h("div", { class: "progress-fill", style: `width:${percent}%;` }));
    this.progressBox.appendChild(labelRow);
    this.progressBox.appendChild(bar);
  }

  _hideSyncResult() {
    if (this._syncResultTimer) {
      clearTimeout(this._syncResultTimer);
      this._syncResultTimer = null;
    }
    if (this.syncResult) {
      this.syncResult.hidden = true;
      clear(this.syncResult);
    }
  }

  _syncResultTokens(summary) {
    if (!summary) return [];
    const tokens = [];
    const add = (key, count, icon, arrow, color, label) => {
      if (count > 0) tokens.push({ key, count, icon, arrow, color, label });
    };
    add("newFromServer", summary.newFromServer, "add", "arrowDown", "#248A3D", t("%1 new from server", summary.newFromServer));
    add("newToServer", summary.newToServer, "add", "arrowUp", "#007AFF", t("%1 new to server", summary.newToServer));
    add("updatedFromServer", summary.updatedFromServer, "edit", "arrowDown", "#248A3D", t("%1 updated from server", summary.updatedFromServer));
    add("updatedToServer", summary.updatedToServer, "edit", "arrowUp", "#007AFF", t("%1 updated to server", summary.updatedToServer));
    add("deletedLocalToServer", summary.deletedLocalToServer, "delete", "arrowUp", "#FF9500",
      t("%1 deleted locally and synced to server", summary.deletedLocalToServer));
    add("deletedServerToLocal", summary.deletedServerToLocal, "delete", "arrowDown", "#FF9500",
      t("%1 deleted on server and synced to local", summary.deletedServerToLocal));
    add("trashToServer", summary.trashToServer, "delete", "arrowUp", "#FF9500",
      t("%1 trash change synced to server", summary.trashToServer));
    add("trashFromServer", summary.trashFromServer, "delete", "arrowDown", "#FF9500",
      t("%1 trash change synced from server", summary.trashFromServer));
    add("patternsToServer", summary.patternsToServer, "pattern", "arrowUp", "#5856D6",
      t("%1 title pattern change synced to server", summary.patternsToServer));
    add("patternsFromServer", summary.patternsFromServer, "pattern", "arrowDown", "#5856D6",
      t("%1 title pattern change synced from server", summary.patternsFromServer));
    add("amapToServer", summary.amapToServer, "map", "arrowUp", "#32ADE6",
      t("%1 AMap key change synced to server", summary.amapToServer));
    add("amapFromServer", summary.amapFromServer, "map", "arrowDown", "#32ADE6",
      t("%1 AMap key change synced from server", summary.amapFromServer));
    if (summary.orderChanged === true) {
      tokens.push({ key: "orderChanged", text: t("Order changed"), icon: "swapVert", arrow: "", color: "#5856D6", label: t("Order changed") });
    }
    add("conflicts", summary.conflicts, "warning", "", "#FF3B30", t("%1 conflict(s)", summary.conflicts));
    if (tokens.length === 0) {
      tokens.push({ key: "upToDate", text: t("Up to date"), icon: "check", arrow: "", color: "#248A3D", label: t("Up to date") });
    }
    return tokens;
  }

  _showSyncResult(summary) {
    this._hideSyncResult();
    if (!this.syncResult) return;
    for (const token of this._syncResultTokens(summary)) {
      const label = token.text !== undefined
        ? h("span", { class: "sync-result-text", text: token.text })
        : h("span", { class: "sync-result-count", text: String(token.count) });
      const item = h("span", {
        class: "sync-result-item", title: token.label, "aria-label": token.label,
        dataset: { key: token.key },
      }, iconEl(token.icon, 12, token.color), token.arrow ? iconEl(token.arrow, 8, token.color) : null, label);
      this.syncResult.appendChild(item);
    }
    this.syncResult.hidden = false;
    this._syncResultTimer = setTimeout(() => { this._hideSyncResult(); }, 5000);
  }

  renderSaveStatus() {
    if (!this.saveStatus) return;
    clear(this.saveStatus);
    const status = store.saveStatus || "idle";
    if (status === "idle") {
      this.saveStatus.hidden = true;
      return;
    }
    const info = {
      saving: { key: "saving", icon: "sync", color: "#007AFF", text: t("Saving…") },
      saved: { key: "saved", icon: "check", color: "#248A3D", text: t("Saved") },
      error: { key: "saveError", icon: "warning", color: "#FF3B30", text: t("Save failed") },
    }[status];
    if (!info) {
      this.saveStatus.hidden = true;
      return;
    }
    const icon = iconEl(info.icon, 12, info.color);
    if (status === "saving") icon.classList.add("save-spin");
    this.saveStatus.appendChild(h("span", {
      class: "save-status-item " + status, title: info.text, "aria-label": info.text,
      dataset: { key: info.key },
    }, icon, h("span", { class: "save-status-text", text: info.text })));
    this.saveStatus.hidden = false;
  }

  async refreshFromServer() {
    if (!store.state || this._refreshingFromServer) return;
    this._refreshingFromServer = true;
    this._hideSyncResult();
    try {
      await store.refreshNow();
      this._showSyncResult(store.lastSyncResult);
    } catch (err) {
      if (!err || err.status !== 401) {
        showToast(err && err.code === "network_error"
          ? t("Network error; check the server connection")
          : (err && (err.detail || err.code)) || t("Network error; check the server connection"));
      }
    } finally {
      this._refreshingFromServer = false;
    }
  }

  render() {
    if (!store.state) return;
    this.renderSaveStatus();
    if (this._drag) return;
    const state = store.state;
    this.backButton.style.display = "none";
    this.topbarTitle.style.display = "none";
    const connection = state.connection;
    const ready = connection === "connected";
    const syncing = connection === "syncing";
    const disconnected = connection === "disconnected";
    const dirty = store.hasLocalChanges === true;
    const statusText = syncing ? t("Syncing…") : t("Sync");
    this.topbarStatus.classList.toggle("connected", ready && !dirty);
    this.topbarStatus.classList.toggle("disconnected", disconnected);
    this.topbarStatus.classList.toggle("dirty", dirty && !syncing);
    this.topbarStatus.classList.toggle("syncing", syncing);
    this.topbarStatus.querySelector(".day-status-text").textContent = statusText;
    this.topbarStatus.setAttribute("aria-label", statusText);
    this.topbarStatus.setAttribute("aria-busy", syncing ? "true" : "false");
    this.dayEmpty.textContent = t("No tasks");
    this._closeSwipe();
    this.renderDateView();
  }

  destroy() {
    this._hideSyncResult();
    window.removeEventListener("resize", this._onResize);
    if (this.calendar) this.calendar.destroy();
    this.root.remove();
  }
}
