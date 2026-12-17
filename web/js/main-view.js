import { store } from "./store.js";
import { t } from "./i18n.js";
import {
  h, clear, iconEl, formatLongDate, formatYMD, formatStamp,
  addDaysIso, parseIsoDate, copyRich, firstDayOfWeek,
} from "./util.js";
import { Calendar } from "./calendar.js";
import { lunarService } from "./lunar.js";
import { renderNotes, plainText, notesToHtml, runsToJs, parseFormat } from "./notes.js";
import { showImageViewer } from "./image-viewer.js";
import { openDialog, confirmDialog, openPopover, showToast, openNoteLink } from "./dialog.js";
import { openAmapUrl } from "./maplink.js";

function diaryTime(todo) {
  const created = todo.createdAt || "";
  const day = todo.dueDate || created.slice(0, 10);
  return created.slice(0, 10) === day ? created.slice(11, 16) : "00:00";
}

function repeatEveryText(unit, every) {
  if (unit === "year") return t("Every year");
  if (unit === "hour") return t("Every %1 hours", every);
  if (unit === "minute") return t("Every %1 minutes", every);
  return every === 1 ? t("Every day") : t("Every %1 days", every);
}

function repeatText(todo) {
  return t("Repeat") + ": " + repeatEveryText(todo.repeatUnit, todo.repeatEvery);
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

function historyLabel(todo) {
  const parts = [];
  if (todo.createdAt) parts.push(t("Created: %1", formatStamp(todo.createdAt)));
  if (todo.done && todo.doneAt) parts.push(t("Completed: %1", formatStamp(todo.doneAt)));
  else if (!todo.done && todo.reopenedAt) parts.push(t("Reopened: %1", formatStamp(todo.reopenedAt)));
  if (todo.modifiedAt) parts.push(t("Modified: %1", formatStamp(todo.modifiedAt)));
  return parts.join("  ");
}

export class MainView {
  constructor(root, callbacks = {}) {
    this.root = root;
    this.callbacks = callbacks;
    this.calendar = null;
    this.hoveredTodoId = null;
    this._drag = null;
    this._openSwipe = null;
    this._suppressClick = false;
    this.root.classList.add("main-view");
    this._build();
    this._onResize = () => {
      if (this.calendar && store.state && store.state.calendarShown && store.state.subList === "") {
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
    this.testTag = h("div", { class: "test-mode-tag", text: t("Test mode") });
    this.backButton = h("button", { type: "button", class: "round-icon-button", text: "✕", "aria-label": "Back" });
    this.topbarTitle = h("div", { class: "topbar-title" });
    this.moreButton = h("button", { type: "button", class: "more-button", text: "•••" });
    const topbar = h("header", { class: "topbar" },
      this.testTag, this.backButton, this.topbarTitle, this.moreButton);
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

    this.addressList = h("div", { class: "list address-list" });
    this.addressEmpty = h("div", { class: "empty-label", text: t("No addresses") });
    this.addressView = h("div", { class: "sublist-view address-view" },
      h("div", { class: "list-wrap" }, this.addressList, this.addressEmpty));

    this.diaryList = h("div", { class: "list diary-list" });
    this.diaryEmpty = h("div", { class: "empty-label", text: t("No diary entries") });
    this.diaryView = h("div", { class: "sublist-view diary-view" },
      h("div", { class: "list-wrap" }, this.diaryList, this.diaryEmpty));

    this.content = h("div", { class: "main-content" },
      this.dateView, this.addressView, this.diaryView);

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
    if (state.subList === "address") {
      this.callbacks.onOpenDetail(-1, { defaultDate: "", defaultAddress: true, defaultDiary: false });
    } else if (state.subList === "diary") {
      this.callbacks.onOpenDetail(-1, { defaultDate: "", defaultAddress: false, defaultDiary: true });
    } else {
      this.callbacks.onOpenDetail(-1, { defaultDate: state.selectedDate, defaultAddress: false, defaultDiary: false });
    }
  }

  _handleDayHold(date) {
    store.state.selectedDate = date;
    store.emit({ kind: "date" });
    if (date >= store.state.today || store.state.testMode) {
      this.callbacks.onOpenDetail(-1, { defaultDate: date, defaultAddress: false, defaultDiary: false });
    }
  }

  goBack() {
    if (!store.state || store.state.subList === "") return false;
    store.state.subList = "";
    store.emit({ kind: "sublist" });
    return true;
  }

  editHovered() {
    if (this.hoveredTodoId === null || !store.state) return false;
    const todo = store.findTodo(this.hoveredTodoId);
    if (!todo || todo.carried) return false;
    this.callbacks.onOpenDetail(todo.id, {});
    return true;
  }

  openMainMenu() {
    const state = store.state;
    const setLanguage = code => {
      store.updateSettings({ language: code }).catch(err => showToast(err.detail || err.code));
    };
    openPopover(this.moreButton, {
      align: "right",
      items: [
        { text: t("Address list"), onClick: () => { store.state.subList = "address"; store.emit({ kind: "sublist" }); } },
        { text: t("Diary list"), onClick: () => { store.state.subList = "diary"; store.emit({ kind: "sublist" }); } },
        { text: t("Trash"), onClick: () => this.callbacks.onOpenTrash() },
        { text: t("AMap key…"), onClick: () => this.openAmapDialog() },
        { header: t("Language") },
        { text: t("Follow system"), checked: state.languageSetting === "auto", onClick: () => setLanguage("auto") },
        { text: "简体中文", checked: state.languageSetting === "zh_CN", onClick: () => setLanguage("zh_CN") },
        { text: "English", checked: state.languageSetting === "en", onClick: () => setLanguage("en") },
        { text: t("About"), onClick: () => this.openAboutDialog() },
        { separator: true },
        { text: t("Import desktop data"), onClick: () => this.openImportDialog() },
        { text: t("Change password"), onClick: () => this.openPasswordDialog() },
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
    let taps = 0;
    let resetTimer = null;
    const versionLabel = h("div", { class: "about-line clickable", text: t("Version %1", store.state.appInfo.version || "") });
    const authorLabel = h("div", { class: "about-line", text: t("Author: %1", store.state.appInfo.author || "") });
    const testLabel = h("div", {
      class: "about-test-mode",
      text: t("Test mode is on until the app restarts: tasks can be added on earlier days, and completed tasks there can be edited or reopened."),
    });
    testLabel.style.display = store.state.testMode ? "" : "none";
    versionLabel.addEventListener("click", async () => {
      if (resetTimer) clearTimeout(resetTimer);
      resetTimer = setTimeout(() => { taps = 0; }, 1500);
      if (store.state.testMode) return;
      taps += 1;
      if (taps < 5) return;
      taps = 0;
      try {
        await store.setTestMode(true);
        testLabel.style.display = "";
      } catch (err) {
        showToast(err.detail || err.code);
      }
    });
    openDialog({
      title: "CToD",
      content: [versionLabel, authorLabel, testLabel],
      buttons: [{ text: t("OK"), kind: "flat" }],
    });
  }

  openImportDialog() {
    const fileInput = h("input", { type: "file", accept: ".zip,application/zip", class: "file-input" });
    const hint = h("div", {
      class: "dialog-hint",
      text: t("Zip todos.db and the images folder from the CToD data directory (on Windows: %APPDATA%\\CToD\\CToD) and choose the zip file here. Importing replaces all data of the current account."),
    });
    openDialog({
      title: t("Import desktop data"),
      className: "form-dialog",
      content: [hint, fileInput],
      buttons: [
        { text: t("Cancel"), kind: "flat" },
        {
          text: t("Import and replace"), kind: "flat", danger: true, name: "import", keepOpen: true,
          onClick: async dialog => {
            if (!fileInput.files || fileInput.files.length === 0) {
              showToast(t("Choose a zip file first"));
              return false;
            }
            const ok = await confirmDialog({
              title: t("Import desktop data"),
              message: t("Replace all data of the current account with the uploaded archive? This cannot be undone."),
              confirmText: t("Import and replace"),
              cancelText: t("Cancel"),
              danger: true,
            });
            if (!ok) return false;
            const button = dialog.buttonEls.import;
            button.disabled = true;
            try {
              await store.importDesktop(fileInput.files[0]);
              dialog.close();
              showToast(t("Import complete"));
            } catch (err) {
              button.disabled = false;
              const sources = {
                invalid_zip: "Not a valid zip file",
                no_database: "The archive contains no todos.db",
                invalid_database: "The database in the archive is invalid",
                too_large: "The archive is too large",
                unsafe_path: "The archive contains unsafe paths",
                import_failed: "Import failed",
              };
              const reason = sources[err.code] ? t(sources[err.code]) : (err.detail || err.code || "");
              showToast(t("Import failed: %1", reason));
            }
            return false;
          },
        },
      ],
    });
  }

  openPasswordDialog() {
    const currentInput = h("input", { type: "password", class: "text-input", placeholder: t("Current password"), autocomplete: "current-password" });
    const newInput = h("input", { type: "password", class: "text-input", placeholder: t("New password"), autocomplete: "new-password" });
    const repeatInput = h("input", { type: "password", class: "text-input", placeholder: t("Repeat new password"), autocomplete: "new-password" });
    openDialog({
      title: t("Change password"),
      className: "form-dialog",
      content: [currentInput, newInput, repeatInput],
      buttons: [
        { text: t("Cancel"), kind: "flat" },
        {
          text: t("Save"), kind: "flat", name: "save",
          onClick: async dialog => {
            if (newInput.value !== repeatInput.value) {
              showToast(t("The new passwords do not match"));
              return false;
            }
            try {
              await store.changePassword(currentInput.value, newInput.value);
              dialog.close();
              showToast(t("Password changed"));
            } catch (err) {
              if (err.code === "invalid_credentials") showToast(t("Current password is wrong"));
              else if (err.code === "invalid_password") showToast(t("Password must not be empty"));
              else showToast(err.detail || err.code);
            }
            return false;
          },
        },
      ],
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

  openCopyDialog(todo) {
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
              await store.copyTodo(todo.id, day);
              d.close();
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
      button.appendChild(iconEl("delete", 22, "#8E8E93"));
    } else if (todo.diary) {
      button.appendChild(iconEl("book", 22, "#8E8E93"));
    } else if (todo.address) {
      button.appendChild(iconEl("place", 22, "#8E8E93"));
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

  _buildRow(todo, viewKind, list) {
    const locked = store.locked(todo);
    const showTime = viewKind === "day";
    const showDay = viewKind === "diary";
    const reorderable = viewKind !== "diary";
    const navigable = viewKind === "address";
    const hideWhenDone = viewKind === "day" && !store.state.showCompleted;

    const rowWrap = h("div", { class: "row-wrap", dataset: { todoId: String(todo.id) } });
    rowWrap.addEventListener("pointerenter", () => { this.hoveredTodoId = todo.id; });
    rowWrap.addEventListener("pointerleave", () => {
      if (this.hoveredTodoId === todo.id) this.hoveredTodoId = null;
    });

    const children = [];
    if (showTime || showDay) {
      const timeCol = h("div", { class: "row-time-col" + (showDay ? " diary-col" : "") });
      if (showDay) {
        timeCol.appendChild(h("div", {
          class: "time-main" + (todo.done || todo.carried ? " muted" : ""),
          text: formatYMD(todo.dueDate || todo.createdAt),
        }));
        timeCol.appendChild(h("div", { class: "time-end", text: diaryTime(todo) }));
      } else {
        timeCol.appendChild(h("div", {
          class: "time-main" + (todo.done || todo.carried ? " muted" : ""),
          text: todo.startTime,
        }));
        if (todo.endTime !== todo.startTime) {
          timeCol.appendChild(h("div", { class: "time-end", text: todo.endTime }));
        }
      }
      children.push(timeCol);
    }
    children.push(this._buildDoneButton(todo, locked, hideWhenDone));

    const main = h("div", { class: "row-main" });
    const titleLine = h("div", { class: "row-title-line" });
    titleLine.appendChild(h("span", {
      class: "row-title" + (todo.done || todo.carried ? " muted" : ""),
      text: todo.title,
    }));
    if (todo.carried) {
      titleLine.appendChild(h("span", { class: "tag", text: t("Carried over") }));
    }
    if (!todo.expanded && todo.hasNotes) {
      titleLine.appendChild(h("span", { class: "notes-indicator" }, iconEl("notes", 18, "#8E8E93")));
    }
    if (navigable && todo.location) {
      const nav = h("button", {
        type: "button", class: "navigate-button", title: todo.location,
        "aria-label": t("Navigate"),
      }, iconEl("navigation", 20, "#007AFF"));
      nav.addEventListener("click", event => {
        event.stopPropagation();
        openAmapUrl("navigate", todo.location);
      });
      titleLine.appendChild(nav);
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
      store.setExpanded(todo.id, !todo.expanded).catch(err => showToast(err.detail || err.code));
    });
    main.appendChild(titleLine);

    if (todo.expanded && todo.hasNotes) {
      const notesEl = h("div", { class: "notes-view" });
      notesEl.appendChild(renderNotes(todo.notes, todo.images, todo.notesFormat, {
        onImageClick: url => showImageViewer(url),
        onLinkClick: href => openNoteLink(href),
      }));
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

    if (todo.expanded) {
      const details = h("div", { class: "row-details" });
      const hasAlarm = todo.dueDate !== "" && todo.dueTime !== "";
      const showLocationIcon = todo.location !== "" && !navigable;
      const showStatusIcons = showLocationIcon || (!todo.plain && (todo.repeat || hasAlarm));
      if (showStatusIcons) {
        const icons = h("div", { class: "status-icons" });
        if (showLocationIcon) {
          icons.appendChild(h("span", { class: "status-icon", title: todo.location }, iconEl("navigation", 18, "#007AFF")));
        }
        if (!todo.plain && todo.repeat) {
          icons.appendChild(h("span", { class: "status-icon", title: repeatText(todo) }, iconEl("repeat", 18, "#007AFF")));
        }
        if (!todo.plain && hasAlarm) {
          icons.appendChild(h("span", { class: "status-icon", title: dueLabel(todo) }, iconEl("alarm", 18, "#007AFF")));
        }
        details.appendChild(icons);
      }
      details.appendChild(h("div", { class: "history-label", text: historyLabel(todo) }));
      main.appendChild(details);
    }
    children.push(main);

    const rowCard = h("div", { class: "row-card" }, children);

    const actions = [];
    if (todo.carried) {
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
    const actionsWidth = actions.length * 72 + (actions.length - 1) * 6 + 8;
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
    const isDate = state.subList === "";
    this.dateView.style.display = isDate ? "" : "none";
    this.addressView.style.display = state.subList === "address" ? "" : "none";
    this.diaryView.style.display = state.subList === "diary" ? "" : "none";

    if (isDate) {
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
    } else if (state.subList === "address") {
      this._renderList(this.addressList, this.addressEmpty,
        store.addressTodos().map(todo => this._buildRow(todo, "address", this.addressList)));
    } else if (state.subList === "diary") {
      this._renderList(this.diaryList, this.diaryEmpty,
        store.diaryTodos().map(todo => this._buildRow(todo, "diary", this.diaryList)));
    }
    const showFab = state.subList !== ""
      || state.selectedDate >= state.today || state.testMode;
    this.fab.style.display = showFab ? "" : "none";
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
    const selected = state.selectedDate;
    const lunar = lunarService.get(selected);
    this.dayLunarEl = h("div", { class: "day-lunar", text: lunar.full || "" });
    if (!lunar.full) {
      lunarService.ensureDay(selected).then(entry => {
        if (!store.state || store.state.selectedDate !== selected || !this.dayLunarEl) return;
        this.dayLunarEl.textContent = entry.full || "";
      });
    }
    const titleRow = h("div", { class: "day-title-row" },
      h("div", { class: "day-title", text: formatLongDate(selected) }),
      this.dayLunarEl);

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

    clear(this.dayHeader);
    this.dayHeader.appendChild(h("div", { class: "day-title-wrap" }, titleRow));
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

  render() {
    if (!store.state) return;
    if (this._drag) return;
    const state = store.state;
    const sub = state.subList;
    this.testTag.style.display = state.testMode && sub === "" ? "" : "none";
    this.testTag.textContent = t("Test mode");
    this.backButton.style.display = sub ? "" : "none";
    this.topbarTitle.style.display = sub ? "" : "none";
    this.topbarTitle.textContent = sub === "diary" ? t("Diary list") : t("Address list");
    this.moreButton.style.display = sub ? "none" : "";
    this.dayEmpty.textContent = t("No tasks");
    this.addressEmpty.textContent = t("No addresses");
    this.diaryEmpty.textContent = t("No diary entries");
    this._closeSwipe();
    this.renderDateView();
  }

  destroy() {
    window.removeEventListener("resize", this._onResize);
    if (this.calendar) this.calendar.destroy();
    this.root.remove();
  }
}
