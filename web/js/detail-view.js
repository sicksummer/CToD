import { store } from "./store.js";
import { t } from "./i18n.js";
import {
  h, clear, iconEl, formatLongDate, formatShortDate, parseClock, formatClock,
  pad2, firstDayOfWeek, deepEqual,
} from "./util.js";
import { Calendar } from "./calendar.js";
import { NotesEditor } from "./notes-editor.js";
import { renderNotes } from "./notes.js";
import { showImageViewer } from "./image-viewer.js";
import {
  openDialog, confirmDialog, openEmojiPopover, openPatternPopover, showToast, pushEsc, popEsc,
  openNoteLink, showLinkCopyDialog,
} from "./dialog.js";
import { openMapPicker } from "./map.js";

const NUMBER_EMOJIS = ["0\uFE0F\u20E3", "1\uFE0F\u20E3", "2\uFE0F\u20E3", "3\uFE0F\u20E3", "4\uFE0F\u20E3",
  "5\uFE0F\u20E3", "6\uFE0F\u20E3", "7\uFE0F\u20E3", "8\uFE0F\u20E3", "9\uFE0F\u20E3"];
const ICON_EMOJIS = ["📌", "✅", "🆚", "❌", "❗", "❓", "❎", "🔁",
  "⏸️", "⭕", "🆕", "🔴", "🟢", "🟡", "⚫", "🕐"];

function dataUrlToBlob(dataUrl) {
  const comma = dataUrl.indexOf(",");
  if (comma < 0) throw new Error("invalid data URL");
  const head = dataUrl.slice(0, comma);
  const body = dataUrl.slice(comma + 1);
  const type = (head.match(/^data:([^;,]+)/) || [])[1] || "image/png";
  if (/;base64/i.test(head)) {
    const binary = atob(body);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
    return new Blob([bytes], { type });
  }
  return new Blob([decodeURIComponent(body)], { type });
}

function repeatEveryText(unit, every) {
  if (unit === "year") return t("Every year");
  if (unit === "hour") return t("Every %1 hours", every);
  if (unit === "minute") return t("Every %1 minutes", every);
  return every === 1 ? t("Every day") : t("Every %1 days", every);
}

function serverNowAddMinutes(parts, minutes) {
  const utc = Date.UTC(parts.year, parts.month - 1, parts.day, parts.hour, parts.minute, parts.second) + minutes * 60000;
  const d = new Date(utc);
  return {
    year: d.getUTCFullYear(), month: d.getUTCMonth() + 1, day: d.getUTCDate(),
    hour: d.getUTCHours(), minute: d.getUTCMinutes(),
    date: `${d.getUTCFullYear()}-${pad2(d.getUTCMonth() + 1)}-${pad2(d.getUTCDate())}`,
    clock: `${pad2(d.getUTCHours())}:${pad2(d.getUTCMinutes())}`,
  };
}

function makeToggleRow(labelSource, onSwitch) {
  const label = h("div", { class: "toggle-label", text: t(labelSource) });
  const subtitle = h("div", { class: "toggle-subtitle" });
  const input = h("input", { type: "checkbox", class: "switch", onMousedown: e => e.stopPropagation() });
  const el = h("div", { class: "toggle-row" },
    h("div", { class: "toggle-text-col" }, label, subtitle), input);
  const row = {
    el, input, label, subtitle, on: false, disabled: false,
    set({ on, subtitle: sub = "", disabled = false }) {
      row.on = Boolean(on);
      row.disabled = Boolean(disabled);
      input.checked = row.on;
      input.disabled = row.disabled;
      el.classList.toggle("disabled", row.disabled);
      subtitle.textContent = row.on ? sub : "";
      subtitle.style.display = row.on && sub ? "" : "none";
    },
  };
  input.addEventListener("change", () => {
    if (row.disabled) {
      input.checked = row.on;
      return;
    }
    onSwitch(input.checked);
  });
  el.addEventListener("click", event => {
    if (event.target.closest(".switch")) return;
    if (row.disabled) return;
    onSwitch(!row.on);
  });
  return row;
}

function makeValueRow(labelSource, onClick) {
  const label = h("div", { class: "value-label", text: t(labelSource) });
  const value = h("div", { class: "value-text" });
  const el = h("div", { class: "value-row" }, label, value);
  el.addEventListener("click", () => { if (!row.disabled && onClick) onClick(); });
  const row = {
    el, label, value, disabled: false,
    set({ value: text = "", active = false, disabled = false }) {
      row.disabled = Boolean(disabled);
      row.value.textContent = text;
      row.value.classList.toggle("active", Boolean(active));
      row.el.classList.toggle("disabled", row.disabled);
    },
  };
  return row;
}

export async function openDetailView({ todoId = -1, defaultDate = "", defaultAddress = false,
  defaultDiary = false } = {}) {
  let todo = null;
  if (todoId >= 0) {
    try {
      todo = await store.getTodo(todoId);
    } catch (err) {
      showToast(err.detail || err.code);
      return null;
    }
  }
  const state = {
    todoId,
    readOnly: false,
    titleText: "",
    notes: { notes: "", images: [], format: "" },
    hasDate: true,
    selectedDate: store.state.today,
    dateExpanded: false,
    hasSpan: false,
    startHour: 9, startMinute: 0, endHour: 10, endMinute: 0, spanEditing: "",
    hasTime: false, hour: 9, minute: 0, lastAlarm: "", timeExpanded: false,
    repeat: false, repeatUnit: "day", repeatEvery: 1,
    repeatStartDate: store.state.today, repeatStartHour: 9, repeatStartMinute: 0,
    hasLocation: false, locationText: "",
    diary: false, address: false,
    initialData: null,
  };
  let closed = false;
  let saving = false;
  let editor = null;
  let dateCalendar = null;
  let repeatMax = 365;

  if (todo) {
    state.titleText = todo.title || "";
    state.notes = {
      notes: todo.notes || "",
      images: [...(todo.images || [])],
      format: todo.notesFormat || "",
    };
    state.hasDate = todo.dueDate !== "";
    if (state.hasDate) state.selectedDate = todo.dueDate;
    state.hasTime = todo.dueTime !== "";
    if (state.hasTime) {
      const clock = parseClock(todo.dueTime);
      state.hour = clock.hour;
      state.minute = clock.minute;
    }
    state.repeat = Boolean(todo.repeat);
    state.repeatUnit = todo.repeatUnit || "day";
    state.repeatEvery = todo.repeatEvery || 1;
    setRepeatStart(todo.repeatAt || "", todo.dueDate || "");
    state.readOnly = Boolean(todo.locked);
    state.lastAlarm = todo.lastAlarm || "";
    state.locationText = todo.location || "";
    state.hasLocation = todo.location !== "";
    state.diary = Boolean(todo.diary);
    state.address = Boolean(todo.address);
    state.hasSpan = todo.startTime !== "" && !todo.diary && !todo.address;
    if (state.hasSpan) {
      const start = parseClock(todo.startTime);
      const end = parseClock(todo.endTime || todo.startTime);
      state.startHour = start.hour;
      state.startMinute = start.minute;
      state.endHour = end.hour;
      state.endMinute = end.minute;
    }
  } else {
    state.hasDate = true;
    state.selectedDate = defaultDate || store.state.today;
    setRepeatStart("", state.selectedDate);
    state.address = Boolean(defaultAddress);
    state.diary = Boolean(defaultDiary) && !state.address;
    state.hasLocation = Boolean(defaultAddress);
  }

  const plain = () => state.diary || state.address;
  const locationShown = () => state.address || state.hasLocation;
  const shortUnit = () => state.repeatUnit === "minute" || state.repeatUnit === "hour";

  function setRepeatStart(stamp, day) {
    const now = store.serverNowParts();
    if (stamp) {
      const startStamp = stamp + ":00";
      const startDate = stamp.slice(0, 10);
      const startClock = stamp.slice(11, 16);
      const future = startDate > now.date || (startDate === now.date && startClock > now.clock);
      if (future) {
        state.repeatStartDate = startDate;
        state.repeatStartHour = Number(stamp.slice(11, 13));
        state.repeatStartMinute = Number(stamp.slice(14, 16));
        return;
      }
    }
    const next = serverNowAddMinutes(now, 1);
    state.repeatStartDate = day && day > next.date ? day : next.date;
    state.repeatStartHour = next.hour;
    state.repeatStartMinute = next.minute;
  }

  function repeatStartString() {
    if (!shortUnit()) return "";
    return `${state.repeatStartDate} ${formatClock(state.repeatStartHour, state.repeatStartMinute)}`;
  }

  function currentData() {
    const isPlain = plain();
    return {
      title: state.titleText.trim(),
      notes: state.notes.notes,
      notesFormat: state.notes.format,
      dueDate: state.hasDate ? state.selectedDate : "",
      dueTime: state.hasDate && state.hasTime && !isPlain ? formatClock(state.hour, state.minute) : "",
      urgent: false,
      repeat: state.repeat && !isPlain,
      repeatUnit: state.repeatUnit,
      repeatEvery: state.repeatEvery,
      repeatStart: state.repeat && !isPlain ? repeatStartString() : "",
      location: locationShown() ? state.locationText.trim() : "",
      images: state.notes.images.slice(),
      diary: state.diary,
      address: state.address,
      startTime: state.hasDate && state.hasSpan && !isPlain
        ? formatClock(state.startHour, state.startMinute) : "",
      endTime: state.hasDate && state.hasSpan && !isPlain
        ? formatClock(state.endHour, state.endMinute) : "",
    };
  }

  function dirty() {
    return !deepEqual(currentData(), state.initialData);
  }

  function syncNotes() {
    if (editor) state.notes = editor.getContent();
  }

  function isDateTimePassed(dateIso, clock) {
    const now = store.serverNowParts();
    if (dateIso < now.date) return true;
    if (dateIso > now.date) return false;
    return clock <= now.clock;
  }

  function isDateTimeBefore(dateIso, clock) {
    const now = store.serverNowParts();
    if (dateIso < now.date) return true;
    if (dateIso > now.date) return false;
    return clock < now.clock;
  }

  function validation() {
    const data = currentData();
    const now = store.serverNowParts();
    const initial = state.initialData || data;
    const dateInvalid = !state.diary && state.hasDate
      && data.dueDate !== initial.dueDate && data.dueDate < now.date;
    const endBeforeStart = state.hasSpan
      && state.endHour * 60 + state.endMinute < state.startHour * 60 + state.startMinute;
    const spanChanged = key => data[key] !== initial[key] || data.dueDate !== initial.dueDate;
    const spanInvalid = state.hasSpan
      && ((spanChanged("startTime") && isDateTimeBefore(state.selectedDate, formatClock(state.startHour, state.startMinute)))
        || (spanChanged("endTime") && isDateTimeBefore(state.selectedDate, formatClock(state.endHour, state.endMinute))));
    const alarmPassed = state.hasTime
      && isDateTimePassed(state.selectedDate, formatClock(state.hour, state.minute));
    const alarmInvalid = alarmPassed
      && (data.dueTime !== initial.dueTime || data.dueDate !== initial.dueDate);
    const repeatStartPassed = shortUnit()
      && isDateTimePassed(state.repeatStartDate, formatClock(state.repeatStartHour, state.repeatStartMinute));
    const repeatInvalid = state.repeat && shortUnit() && repeatStartPassed;
    const canSave = state.titleText.trim().length > 0 && !alarmInvalid && !dateInvalid
      && !spanInvalid && !endBeforeStart && !repeatInvalid && !state.readOnly;
    return {
      data, dateInvalid, endBeforeStart, spanInvalid, alarmPassed, alarmInvalid,
      repeatStartPassed, repeatInvalid, canSave,
    };
  }

  // --- header and page ---

  const cancelButton = h("button", { type: "button", class: "round-button", text: "✕", "aria-label": "Cancel" });
  const saveButton = h("button", { type: "button", class: "round-button primary", text: "✓", "aria-label": "Save" });
  const header = h("div", { class: "overlay-header" },
    cancelButton, h("div", { class: "overlay-title", text: t("Details") }), saveButton);

  const titleInput = h("input", {
    type: "text", class: "title-input", placeholder: t("Title"), value: "",
    autocomplete: "off", spellcheck: false,
  });
  const titleNumbersButton = h("button", {
    type: "button", class: "notes-tool-button", title: t("Insert a number"),
    text: "1\uFE0F\u20E3",
  });
  const titleIconsButton = h("button", {
    type: "button", class: "notes-tool-button", title: t("Insert an icon"),
    text: "📌",
  });
  const titlePatternButton = h("button", {
    type: "button", class: "notes-tool-button pattern-tool-button", title: t("Patterns"),
  }, iconEl("pattern", 22, "#3C3C43"));
  const titleToolbar = h("div", { class: "notes-toolbar title-toolbar" },
    titleNumbersButton, titleIconsButton, titlePatternButton,
    h("div", { class: "toolbar-spacer" }));
  const titleSeparator = h("div", { class: "separator title-separator" });
  const titleCard = h("div", { class: "card title-card" }, titleInput, titleSeparator, titleToolbar);

  const typeDiaryRow = makeToggleRow("Diary Event Type", on => setPlain(on, "diary"));
  const typeAddressRow = makeToggleRow("Address Event Type", on => setPlain(on, "address"));
  const typeCard = h("div", { class: "card type-card" },
    typeDiaryRow.el, h("div", { class: "separator" }), typeAddressRow.el);

  const lockedHint = h("div", {
    class: "locked-hint",
    text: t("Completed on an earlier day: it can no longer be changed. Copy it to do it again."),
  });

  // Notes section
  const notesSectionHeader = h("div", { class: "section-header", text: t("Notes") });
  const notesCard = h("div", { class: "card notes-card" });
  const linkButton = h("button", {
    type: "button", class: "notes-tool-button",
    title: t("Add a link at the cursor (Ctrl+click a link to open it)"),
  }, iconEl("link", 22, "#3C3C43"));
  const numbersButton = h("button", {
    type: "button", class: "notes-tool-button", title: t("Insert a number"),
    text: "1\uFE0F\u20E3",
  });
  const iconsButton = h("button", {
    type: "button", class: "notes-tool-button", title: t("Insert an icon"),
    text: "📌",
  });
  const patternButton = h("button", {
    type: "button", class: "notes-tool-button pattern-tool-button", title: t("Patterns"),
  }, iconEl("pattern", 22, "#3C3C43"));
  const notesToolbar = h("div", { class: "notes-toolbar" },
    linkButton, numbersButton, iconsButton, patternButton,
    h("div", { class: "toolbar-spacer" }));
  const toolbarSeparator = h("div", { class: "separator notes-separator" });
  const notesAreaHost = h("div", { class: "notes-area-host" });
  const addImageButton = h("button", {
    type: "button", class: "add-image-button", title: t("Add image"),
  }, iconEl("addPhoto", 24, "#007AFF"));
  const fileInput = h("input", {
    type: "file", class: "hidden-file-input", multiple: true,
    accept: "image/png,image/jpeg,image/gif,image/bmp,image/webp",
  });
  notesCard.appendChild(notesToolbar);
  notesCard.appendChild(toolbarSeparator);
  notesCard.appendChild(notesAreaHost);
  notesCard.appendChild(addImageButton);
  notesCard.appendChild(fileInput);

  // Date & time section
  const dateSectionHeader = h("div", { class: "section-header" });
  const dateRow = makeValueRow("Date", () => {
    if (state.readOnly) return;
    state.dateExpanded = !state.dateExpanded;
    state.spanEditing = "";
    syncAll();
  });
  const dateCalendarHost = h("div", { class: "inline-calendar-host" });
  const dateSeparator = h("div", { class: "separator" });
  const timeRow = makeToggleRow("Time", on => setSpanEnabled(on));
  const startRow = makeValueRow("Starts", () => {
    if (state.readOnly) return;
    state.spanEditing = state.spanEditing === "start" ? "" : "start";
    state.dateExpanded = false;
    syncAll();
  });
  const startInput = h("input", { type: "time", class: "time-input" });
  const endRow = makeValueRow("Ends", () => {
    if (state.readOnly) return;
    state.spanEditing = state.spanEditing === "end" ? "" : "end";
    state.dateExpanded = false;
    syncAll();
  });
  const endInput = h("input", { type: "time", class: "time-input" });
  const dateTimeHint = h("div", { class: "field-hint" });
  const dateCard = h("div", { class: "card date-card" },
    dateRow.el, dateCalendarHost, dateSeparator, timeRow.el,
    startRow.el, startInput, endRow.el, endInput);
  const dateSection = h("div", { class: "section date-section" },
    dateSectionHeader, dateCard, dateTimeHint);

  // Alarm section
  const alarmHeader = h("div", { class: "section-header", text: t("Alarm") });
  const alarmRow = makeToggleRow("Alarm", on => setAlarmEnabled(on));
  const alarmInput = h("input", { type: "time", class: "time-input" });
  const alarmCard = h("div", { class: "card alarm-card" }, alarmRow.el, alarmInput);
  const alarmPassedLabel = h("div", { class: "field-error", text: t("This time has already passed") });
  const alarmSection = h("div", { class: "section alarm-section" }, alarmHeader, alarmCard, alarmPassedLabel);

  // Repeat section
  const repeatRow = makeToggleRow("Repeat", on => {
    if (state.readOnly) return;
    state.repeat = Boolean(on);
    syncAll();
  });
  const unitDefs = [
    { value: "minute", label: "Minutes", cls: "unit-minute" },
    { value: "hour", label: "Hours", cls: "unit-hour" },
    { value: "day", label: "Days", cls: "unit-day" },
    { value: "year", label: "Yearly", cls: "unit-year" },
  ];
  const unitButtons = unitDefs.map(def => {
    const btn = h("button", { type: "button", class: "unit-button " + def.cls, text: t(def.label) });
    btn.addEventListener("click", () => {
      if (state.readOnly) return;
      state.repeatUnit = def.value;
      repeatMax = def.value === "minute" ? 59 : def.value === "hour" ? 23 : def.value === "day" ? 365 : 1;
      state.repeatEvery = Math.max(1, Math.min(repeatMax, state.repeatEvery));
      syncAll();
    });
    return btn;
  });
  const unitRow = h("div", { class: "unit-row" }, unitButtons);
  const everyLabel = h("div", { class: "every-label", text: t("Every") });
  const everyInput = h("input", { type: "number", class: "number-input", min: "1", max: "365", value: "1" });
  const everyUnitLabel = h("div", { class: "every-unit" });
  const everyRow = h("div", { class: "every-row" }, everyLabel, everyInput, everyUnitLabel);
  const repeatStartLabel = h("div", { class: "repeat-start-label" });
  const repeatStartInput = h("input", { type: "time", class: "time-input" });
  const repeatStartPassed = h("div", { class: "field-error", text: t("This time has already passed") });
  const repeatEditor = h("div", { class: "repeat-editor" },
    unitRow, everyRow, repeatStartLabel, repeatStartInput, repeatStartPassed);
  const repeatCard = h("div", { class: "card repeat-card" }, repeatRow.el, repeatEditor);
  const repeatSection = h("div", { class: "section repeat-section" }, repeatCard);

  // Location section
  const locationRow = makeToggleRow("Location", on => {
    if (state.readOnly) return;
    state.hasLocation = Boolean(on);
    syncAll();
  });
  const locationInput = h("input", {
    type: "text", class: "location-input", placeholder: t("Address or place"),
    value: "", autocomplete: "off", spellcheck: false,
  });
  const mapButton = h("button", {
    type: "button", class: "map-button", title: t("Choose on map"),
  }, iconEl("map", 22, "#007AFF"));
  const locationFieldRow = h("div", { class: "location-field-row" }, locationInput, mapButton);
  const locationCard = h("div", { class: "card location-card" }, locationRow.el, locationFieldRow);
  const locationSection = h("div", { class: "section location-section" }, locationCard);

  const content = h("div", { class: "detail-content" },
    lockedHint, titleCard, typeCard, notesSectionHeader, notesCard,
    dateSection, alarmSection, repeatSection, locationSection);
  const scroll = h("div", { class: "detail-scroll" }, content);
  const overlay = h("div", { class: "overlay-page detail-page" }, header, scroll);

  // --- state helpers ---

  function setPlain(on, kind) {
    if (state.readOnly) return;
    const asDiary = kind === "diary" && on;
    const asAddress = kind === "address" && on;
    state.diary = asDiary;
    state.address = asAddress;
    if (asAddress) state.hasLocation = true;
    if (!asDiary && !asAddress) return;
    state.hasTime = false;
    state.timeExpanded = false;
    state.spanEditing = "";
    state.hasSpan = false;
    state.repeat = false;
    syncAll();
  }

  function setSpanEnabled(on) {
    if (state.readOnly) return;
    state.hasSpan = Boolean(on);
    state.spanEditing = on ? "start" : "";
    if (on) {
      const now = store.serverNowParts();
      const next = now.hour + 1;
      if (next <= 23) {
        state.startHour = next;
        state.startMinute = 0;
      } else {
        state.startHour = 23;
        state.startMinute = Math.min(59, now.minute + 1);
      }
      state.endHour = Math.min(23, state.startHour + 1);
      state.endMinute = state.startHour + 1 > 23 ? 59 : state.startMinute;
    }
    syncAll();
  }

  function setStart(hour, minute) {
    const duration = Math.max(0, state.endHour * 60 + state.endMinute
      - (state.startHour * 60 + state.startMinute));
    state.startHour = hour;
    state.startMinute = minute;
    const end = Math.min(23 * 60 + 59, hour * 60 + minute + duration);
    state.endHour = Math.floor(end / 60);
    state.endMinute = end % 60;
  }

  function setAlarmEnabled(on) {
    if (state.readOnly) return;
    if (!on) {
      state.hasTime = false;
      state.timeExpanded = false;
      syncAll();
      return;
    }
    if (!state.hasDate) {
      state.hasDate = true;
      state.selectedDate = store.state.today;
    }
    if (state.lastAlarm) {
      const clock = parseClock(state.lastAlarm);
      state.hour = clock.hour;
      state.minute = clock.minute;
    } else {
      const next = serverNowAddMinutes(store.serverNowParts(), 1);
      state.hour = next.hour;
      state.minute = next.minute;
    }
    state.hasTime = true;
    state.timeExpanded = true;
    syncAll();
  }

  function destroyDateCalendar() {
    if (dateCalendar) {
      dateCalendar.destroy();
      dateCalendar = null;
    }
    clear(dateCalendarHost);
  }

  function syncDateCalendar() {
    if (!state.dateExpanded) {
      destroyDateCalendar();
      dateCalendarHost.style.display = "none";
      return;
    }
    dateCalendarHost.style.display = "";
    const today = store.serverNowParts().date;
    const minimumDay = state.diary ? "" : today;
    if (!dateCalendar) {
      dateCalendar = new Calendar(dateCalendarHost, {
        selectedDate: state.selectedDate,
        today,
        markers: null,
        minimumDay,
        lunar: false,
        responsive: false,
        weekStart: firstDayOfWeek(),
        onPick: iso => {
          state.selectedDate = iso;
          state.hasDate = true;
          syncAll();
        },
      });
    } else {
      dateCalendar.setData({ selectedDate: state.selectedDate, today, minimumDay, weekStart: firstDayOfWeek() });
    }
  }

  function syncValidation() {
    const v = validation();
    saveButton.style.display = state.readOnly ? "none" : "";
    saveButton.disabled = !v.canSave || saving;
    if (!state.plain) {
      let hint = "";
      let error = false;
      if (v.dateInvalid) { hint = t("Choose today or a later day"); error = true; }
      else if (v.endBeforeStart) { hint = t("The end cannot be before the start"); error = true; }
      else if (v.spanInvalid) { hint = t("This time has already passed"); error = true; }
      else if (!state.hasSpan) {
        hint = t("Without a time, it starts and ends when it is created (at 09:00 on another day)");
      }
      dateTimeHint.textContent = hint;
      dateTimeHint.style.display = hint ? "" : "none";
      dateTimeHint.classList.toggle("error", error);
    } else {
      dateTimeHint.style.display = "none";
    }
    alarmPassedLabel.style.display = !plain() && v.alarmInvalid ? "" : "none";
    repeatStartPassed.style.display = state.repeat && shortUnit() && v.repeatStartPassed ? "" : "none";
  }

  function updateToolbarState() {
    for (const btn of [titleNumbersButton, titleIconsButton, titlePatternButton]) {
      btn.disabled = state.readOnly;
    }
    if (!editor) return;
    linkButton.disabled = state.readOnly;
    patternButton.disabled = state.readOnly;
  }

  function insertTitleText(text) {
    if (state.readOnly || !text) return;
    const value = String(text).replace(/\r\n|\r|\n/g, " ");
    const focused = document.activeElement === titleInput;
    const start = focused ? titleInput.selectionStart : titleInput.value.length;
    const end = focused ? titleInput.selectionEnd : titleInput.value.length;
    titleInput.setRangeText(value, start, end, "end");
    titleInput.focus();
    state.titleText = titleInput.value;
    updateSaveButton();
  }

  function syncAll() {
    titleInput.value = titleInput.value === state.titleText ? titleInput.value : state.titleText;
    titleInput.disabled = state.readOnly;
    titleToolbar.style.display = state.readOnly ? "none" : "";
    titleSeparator.style.display = state.readOnly ? "none" : "";
    lockedHint.style.display = state.readOnly ? "" : "none";

    // Type card
    const isPlain = plain();
    typeCard.style.display = isPlain ? "none" : "";
    typeDiaryRow.set({
      on: state.diary,
      subtitle: t("A diary entry cannot be completed and has no alarm or repeat"),
      disabled: state.readOnly,
    });
    typeAddressRow.set({
      on: state.address,
      subtitle: t("An address entry cannot be completed and has no alarm or repeat"),
      disabled: state.readOnly,
    });

    // Notes tools
    notesSectionHeader.style.display = "";
    notesCard.style.display = "";
    notesToolbar.style.display = editor ? "" : "none";
    toolbarSeparator.style.display = editor ? "" : "none";
    addImageButton.style.display = editor ? "" : "none";
    if (editor) updateToolbarState();

    // Date & time
    dateSectionHeader.textContent = state.diary ? t("Date") : t("Date & Time");
    dateSectionHeader.style.display = state.address ? "none" : "";
    dateSection.style.display = state.address ? "none" : "";
    dateRow.set({
      value: state.hasDate ? formatLongDate(state.selectedDate) : t("No date"),
      active: state.dateExpanded,
      disabled: state.readOnly,
    });
    syncDateCalendar();
    dateSeparator.style.display = state.diary ? "none" : "";
    timeRow.el.style.display = state.diary ? "none" : "";
    timeRow.set({
      on: state.hasSpan,
      subtitle: `${formatClock(state.startHour, state.startMinute)} – ${formatClock(state.endHour, state.endMinute)}`,
      disabled: state.readOnly,
    });
    startRow.el.style.display = state.hasSpan ? "" : "none";
    startRow.set({
      value: formatClock(state.startHour, state.startMinute),
      active: state.spanEditing === "start",
      disabled: state.readOnly,
    });
    startInput.style.display = state.hasSpan && state.spanEditing === "start" ? "" : "none";
    startInput.disabled = state.readOnly;
    setInputValue(startInput, formatClock(state.startHour, state.startMinute));
    endRow.el.style.display = state.hasSpan ? "" : "none";
    endRow.set({
      value: formatClock(state.endHour, state.endMinute),
      active: state.spanEditing === "end",
      disabled: state.readOnly,
    });
    endInput.style.display = state.hasSpan && state.spanEditing === "end" ? "" : "none";
    endInput.disabled = state.readOnly;
    setInputValue(endInput, formatClock(state.endHour, state.endMinute));

    // Alarm
    const alarmVisible = !isPlain;
    alarmSection.style.display = alarmVisible ? "" : "none";
    alarmRow.set({
      on: state.hasTime,
      subtitle: `${formatLongDate(state.selectedDate)} ${formatClock(state.hour, state.minute)}`,
      disabled: state.readOnly,
    });
    alarmInput.style.display = state.hasTime && state.timeExpanded ? "" : "none";
    alarmInput.disabled = state.readOnly;
    setInputValue(alarmInput, formatClock(state.hour, state.minute));

    // Repeat
    repeatSection.style.display = alarmVisible ? "" : "none";
    repeatRow.set({
      on: state.repeat,
      subtitle: repeatEveryText(state.repeatUnit, state.repeatEvery),
      disabled: state.readOnly,
    });
    repeatEditor.style.display = state.repeat ? "" : "none";
    repeatMax = state.repeatUnit === "minute" ? 59 : state.repeatUnit === "hour" ? 23
      : state.repeatUnit === "day" ? 365 : 1;
    unitButtons.forEach((btn, index) => {
      const chosen = unitDefs[index].value === state.repeatUnit;
      btn.classList.toggle("chosen", chosen);
      btn.disabled = state.readOnly;
    });
    everyRow.style.display = state.repeatUnit === "year" ? "none" : "";
    everyInput.max = String(repeatMax);
    everyInput.disabled = state.readOnly;
    if (document.activeElement !== everyInput) {
      setInputValue(everyInput, String(state.repeatEvery));
    }
    everyUnitLabel.textContent = state.repeatUnit === "minute" ? t("minutes")
      : state.repeatUnit === "hour" ? t("hours") : t("days");
    repeatStartLabel.style.display = shortUnit() ? "" : "none";
    repeatStartLabel.textContent = t("Start time") + (state.repeatStartDate !== store.serverNowParts().date
      ? " · " + formatShortDate(state.repeatStartDate) : "");
    repeatStartInput.style.display = shortUnit() ? "" : "none";
    repeatStartInput.disabled = state.readOnly;
    setInputValue(repeatStartInput, formatClock(state.repeatStartHour, state.repeatStartMinute));
    repeatStartPassed.style.display = state.repeat && shortUnit()
      && validation().repeatStartPassed ? "" : "none";

    // Location
    locationRow.el.style.display = state.address ? "none" : "";
    locationRow.set({ on: state.hasLocation, subtitle: "", disabled: state.readOnly });
    locationFieldRow.style.display = locationShown() ? "" : "none";
    locationInput.disabled = state.readOnly;
    if (locationInput.value !== state.locationText) locationInput.value = state.locationText;
    mapButton.disabled = state.readOnly;

    syncValidation();
  }

  function setInputValue(input, value) {
    if (input.value !== value) input.value = value;
  }

  function updateSaveButton() {
    syncValidation();
    if (editor) updateToolbarState();
  }

  // --- events ---

  titleInput.addEventListener("input", () => {
    state.titleText = titleInput.value;
    updateSaveButton();
  });
  locationInput.addEventListener("input", () => {
    state.locationText = locationInput.value;
    updateSaveButton();
  });

  startInput.addEventListener("change", () => {
    if (!startInput.value) return;
    const clock = parseClock(startInput.value);
    setStart(clock.hour, clock.minute);
    syncAll();
  });
  endInput.addEventListener("change", () => {
    if (!endInput.value) return;
    const clock = parseClock(endInput.value);
    state.endHour = clock.hour;
    state.endMinute = clock.minute;
    syncAll();
  });
  alarmInput.addEventListener("change", () => {
    if (!alarmInput.value) return;
    const clock = parseClock(alarmInput.value);
    state.hour = clock.hour;
    state.minute = clock.minute;
    syncAll();
  });
  everyInput.addEventListener("change", () => {
    let value = Math.round(Number(everyInput.value) || 1);
    value = Math.max(1, Math.min(repeatMax, value));
    state.repeatEvery = value;
    syncAll();
  });
  repeatStartInput.addEventListener("change", () => {
    if (!repeatStartInput.value) return;
    const clock = parseClock(repeatStartInput.value);
    state.repeatStartHour = clock.hour;
    state.repeatStartMinute = clock.minute;
    syncAll();
  });

  mapButton.addEventListener("click", () => {
    if (state.readOnly) return;
    openMapPicker({
      initialText: state.locationText,
      amapEnabled: store.state.amapEnabled,
      onPicked: text => {
        state.locationText = text;
        state.hasLocation = true;
        syncAll();
      },
    });
  });

  let pendingInsertPos = null;
  async function uploadFiles(files) {
    const urls = [];
    for (const file of files) {
      try {
        const result = await store.uploadImage(file);
        urls.push(result.url);
      } catch (err) {
        showToast(err.detail || err.code);
      }
    }
    return urls;
  }
  addImageButton.addEventListener("mousedown", event => event.preventDefault());
  addImageButton.addEventListener("click", () => {
    if (!editor || state.readOnly) return;
    pendingInsertPos = editor.hasFocus() ? editor.selectionOrEnd()
      : { start: editor.notes.length, end: editor.notes.length };
    addImageButton.blur();
    fileInput.click();
  });
  fileInput.addEventListener("change", async () => {
    const files = [...(fileInput.files || [])];
    fileInput.value = "";
    if (!files.length || !editor) return;
    const pos = pendingInsertPos || { start: editor.notes.length, end: editor.notes.length };
    pendingInsertPos = null;
    const urls = await uploadFiles(files);
    if (urls.length) {
      editor.insertImagesAt(pos, urls);
      updateSaveButton();
    }
  });

  if (!state.readOnly) {
    editor = new NotesEditor(h("div", { class: "notes-editor-host" }), {
      placeholder: t("Notes"),
      onChange: content => {
        state.notes = content;
        updateSaveButton();
      },
      onPasteImages: async (files, offsets) => {
        const urls = await uploadFiles(files);
        if (urls.length) {
          editor.insertImagesAt(offsets, urls);
          updateSaveButton();
        }
      },
      // HTML copied from the image viewer on plain HTTP embeds the image as a data URL: upload
      // those images first, then insert the notes with the uploaded URLs.
      onPasteContent: async (content, offsets) => {
        for (let i = content.images.length - 1; i >= 0; i--) {
          const src = content.images[i];
          if (!src.startsWith("data:")) continue;
          try {
            const blob = dataUrlToBlob(src);
            const type = blob.type || "image/png";
            const file = new File([blob], "pasted." + (type.split("/")[1] || "png"), { type });
            const result = await store.uploadImage(file);
            content.images[i] = result.url;
          } catch (err) {
            showToast(err.detail || err.code || t("Could not paste the image"));
            content.images.splice(i, 1);
            const positions = [];
            for (let p = 0; p < content.notes.length; p++) {
              if (content.notes[p] === "\uFFFC") positions.push(p);
            }
            const pos = positions[i];
            if (pos !== undefined) {
              content.notes = content.notes.slice(0, pos) + content.notes.slice(pos + 1);
              content.runs = (content.runs || []).map(run => ({
                start: run.start > pos ? run.start - 1 : run.start,
                end: run.end > pos ? run.end - 1 : run.end,
                href: run.href,
              })).filter(run => run.end > run.start);
            }
          }
        }
        editor.insertContentAt(offsets, content);
        updateSaveButton();
      },
      onImageClick: url => showImageViewer(url),
      onOpenLink: href => openNoteLink(href, { showGoto: false }),
    });
    notesAreaHost.appendChild(editor.root);
    editor.root.addEventListener("keyup", updateToolbarState);
    editor.root.addEventListener("mouseup", updateToolbarState);
    editor.root.addEventListener("input", updateToolbarState);
    editor.load(state.notes.notes, state.notes.images, state.notes.format);
  } else {
    const staticNotes = h("div", { class: "notes-static notes-view" });
    staticNotes.appendChild(renderNotes(state.notes.notes, state.notes.images, state.notes.format, {
      onImageClick: url => showImageViewer(url),
      onLinkClick: href => openNoteLink(href),
    }));
    notesAreaHost.appendChild(staticNotes);
  }

  for (const btn of [linkButton, numbersButton, iconsButton, patternButton,
    titleNumbersButton, titleIconsButton, titlePatternButton]) {
    btn.addEventListener("mousedown", event => event.preventDefault());
  }
  titleNumbersButton.addEventListener("click", () => {
    if (state.readOnly) return;
    openEmojiPopover(titleNumbersButton, NUMBER_EMOJIS, 5, text => insertTitleText(text));
  });
  titleIconsButton.addEventListener("click", () => {
    if (state.readOnly) return;
    openEmojiPopover(titleIconsButton, ICON_EMOJIS, 8, text => insertTitleText(text));
  });
  titlePatternButton.addEventListener("click", () => {
    if (state.readOnly) return;
    openPatternPopover(titlePatternButton, store.state.patterns || [], {
      onPick: text => insertTitleText(text),
      onAdd: () => openPatternDialog(),
      onEdit: (index, text) => openPatternDialog(index, text),
    });
  });
  numbersButton.addEventListener("click", () => {
    if (!editor || state.readOnly) return;
    openEmojiPopover(numbersButton, NUMBER_EMOJIS, 5, text => {
      editor.insertText(text);
      updateSaveButton();
    });
  });
  iconsButton.addEventListener("click", () => {
    if (!editor || state.readOnly) return;
    openEmojiPopover(iconsButton, ICON_EMOJIS, 8, text => {
      editor.insertText(text);
      updateSaveButton();
    });
  });
  function openPatternDialog(index = -1, text = "") {
    const input = h("textarea", {
      class: "text-input pattern-input",
      rows: "4",
      placeholder: t("Fixed text"),
    });
    input.value = text;
    const buttons = [{ text: t("Cancel"), kind: "flat" }];
    if (index >= 0) {
      buttons.push({
        text: t("Delete"), kind: "flat", danger: true, name: "delete",
        onClick: () => store.removePattern(index)
          .then(() => true)
          .catch(err => { showToast(err.detail || err.code); return false; }),
      });
    }
    buttons.push({
      text: t("OK"), kind: "flat", name: "ok",
      onClick: () => {
        const value = input.value;
        if (value.trim() === "") return false;
        const pending = index >= 0 ? store.updatePattern(index, value) : store.addPattern(value);
        return pending
          .then(() => true)
          .catch(err => { showToast(err.detail || err.code); return false; });
      },
    });
    const dialog = openDialog({
      title: index >= 0 ? t("Edit pattern") : t("Add pattern"),
      className: "form-dialog pattern-dialog",
      content: [input],
      buttons,
    });
    const okButton = dialog.buttonEls.ok;
    const syncOk = () => { okButton.disabled = input.value.trim() === ""; };
    input.addEventListener("input", syncOk);
    syncOk();
    input.addEventListener("keydown", event => {
      if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && input.value.trim() !== "") {
        event.preventDefault();
        okButton.click();
      }
    });
    setTimeout(() => input.focus(), 0);
  }

  patternButton.addEventListener("click", () => {
    if (!editor || state.readOnly) return;
    openPatternPopover(patternButton, store.state.patterns || [], {
      onPick: text => {
        editor.insertText(text);
        updateSaveButton();
      },
      onAdd: () => openPatternDialog(),
      onEdit: (index, text) => openPatternDialog(index, text),
    });
  });
  linkButton.addEventListener("click", () => {
    if (!editor || state.readOnly) return;
    const fmt = editor.formatAtSelection();
    const hasSelection = fmt.selectionEnd > fmt.selectionStart;
    const onExisting = hasSelection && Boolean(fmt.href)
      && fmt.selectionStart >= fmt.linkStart && fmt.selectionEnd <= fmt.linkEnd;
    if (onExisting) {
      showLinkCopyDialog(fmt.href, { showGoto: false });
      return;
    }
    const offsets = editor.selectionOrEnd();
    const urlInput = h("input", {
      type: "text", class: "text-input", placeholder: "https://",
      value: "",
      autocomplete: "off", spellcheck: false,
    });
    const buttons = [
      { text: t("Cancel"), kind: "flat" },
      {
        text: t("OK"), kind: "flat", name: "ok",
        onClick: () => { editor.insertLinkAt(offsets, urlInput.value); updateSaveButton(); },
      },
    ];
    const dialog = openDialog({
      title: t("Add link"),
      className: "form-dialog link-dialog",
      content: [urlInput],
      buttons,
    });
    const okButton = dialog.buttonEls.ok;
    const syncOk = () => { okButton.disabled = urlInput.value.trim() === ""; };
    urlInput.addEventListener("input", syncOk);
    syncOk();
    urlInput.addEventListener("keydown", event => {
      if (event.key === "Enter" && urlInput.value.trim() !== "") {
        event.preventDefault();
        editor.insertLinkAt(offsets, urlInput.value);
        updateSaveButton();
        dialog.close();
      }
    });
    setTimeout(() => urlInput.focus(), 0);
  });

  // --- actions ---

  async function save() {
    if (saving) return;
    syncNotes();
    const v = validation();
    if (!v.canSave) {
      syncValidation();
      return;
    }
    saving = true;
    syncValidation();
    try {
      await store.saveTodo(state.todoId, currentData());
      close();
    } catch (err) {
      saving = false;
      syncValidation();
      showToast(err.detail || err.code);
    }
  }

  function close() {
    if (closed) return;
    closed = true;
    popEsc(escHandler);
    window.removeEventListener("pagehide", onPageHide);
    if (dateCalendar) { dateCalendar.destroy(); dateCalendar = null; }
    overlay.remove();
  }

  function cancel() {
    syncNotes();
    if (dirty()) {
      confirmDialog({
        title: t("Discard changes?"),
        message: "",
        confirmText: t("Discard"),
        cancelText: t("Keep editing"),
        danger: true,
      }).then(ok => { if (ok) close(); });
    } else {
      close();
    }
  }

  const onPageHide = () => {
    if (closed || state.readOnly) return;
    syncNotes();
    const v = validation();
    if (!dirty() || !v.canSave) return;
    const url = state.todoId >= 0 ? `/api/v1/todos/${state.todoId}` : "/api/v1/todos";
    try {
      fetch(url, {
        method: state.todoId >= 0 ? "PUT" : "POST",
        headers: { "Content-Type": "application/json", "X-Requested-With": "CToD" },
        body: JSON.stringify(currentData()),
        credentials: "same-origin",
        keepalive: true,
      }).catch(() => {});
    } catch { /* ignore */ }
  };

  const escHandler = () => cancel();
  pushEsc(escHandler);
  cancelButton.addEventListener("click", cancel);
  saveButton.addEventListener("click", save);
  window.addEventListener("pagehide", onPageHide);

  // Load initial state
  if (editor) state.notes = editor.getContent();
  state.initialData = JSON.parse(JSON.stringify(currentData()));
  titleInput.value = state.titleText;
  locationInput.value = state.locationText;
  document.body.appendChild(overlay);
  syncAll();
  if (!state.readOnly && !todo) setTimeout(() => titleInput.focus(), 0);
  if (state.address && state.locationText === "") setTimeout(() => locationInput.focus(), 0);
  return { close };
}
