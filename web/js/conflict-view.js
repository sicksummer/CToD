import { store } from "./store.js";
import { t } from "./i18n.js";
import { h } from "./util.js";
import { openDialog, showToast } from "./dialog.js";

let activeDialog = null;

function field(label, value) {
  return h("div", { class: "conflict-field" },
    h("div", { class: "conflict-field-label", text: label }),
    h("div", { class: "conflict-field-value", text: value || "—" }));
}

function todoCard(kind, label, todo, action) {
  const card = h("div", { class: "conflict-card " + kind },
    h("div", { class: "conflict-card-title", text: label }));
  if (!todo) {
    const deleted = action === "delete" ? t("Deleted locally") : t("Deleted on server");
    card.appendChild(h("div", { class: "conflict-deleted", text: deleted }));
    return card;
  }
  card.appendChild(field(t("Title"), todo.title));
  card.appendChild(field(t("Notes"), todo.notes));
  const schedule = [todo.dueDate, todo.dueTime].filter(Boolean).join(" ");
  card.appendChild(field(t("Date"), schedule));
  if (action === "done") {
    card.appendChild(field(t("Status"), todo.done ? t("Completed") : t("Not completed")));
  }
  return card;
}

function safeOpen(todoId) {
  if (activeDialog) {
    const old = activeDialog;
    activeDialog = null;
    old.close();
  }
  return openConflictDialog(todoId);
}

function openConflictDialog(todoId) {
  const conflict = store.findConflict(todoId);
  if (!conflict) return null;
  const local = conflict.local;
  const server = conflict.server;
  const action = conflict.action;
  const content = [];
  let intro = t("This event was changed on the server. Choose a version or merge them.");
  if (action === "delete") intro = t("Deleted locally, but the event was changed on the server.");
  else if (!server) intro = t("The event was deleted on the server.");
  content.push(h("div", { class: "conflict-intro", text: intro }));
  content.push(h("div", { class: "conflict-columns" },
    todoCard("local", t("Local version"), local, action),
    todoCard("server", t("Server version"), server, action)));

  let titleInput = null;
  let notesInput = null;
  let dateInput = null;
  let timeInput = null;
  if (action !== "delete") {
    titleInput = h("input", { type: "text", class: "conflict-input", value: local ? (local.title || "") : "" });
    notesInput = h("textarea", { class: "conflict-textarea", rows: 5 });
    notesInput.value = local ? (local.notes || "") : "";
    dateInput = h("input", { type: "date", class: "conflict-input", value: local ? (local.dueDate || "") : "" });
    timeInput = h("input", { type: "time", class: "conflict-input", value: local ? (local.dueTime || "") : "" });
    content.push(h("div", { class: "conflict-merge" },
      h("div", { class: "conflict-card-title", text: t("Merged version") }),
      h("label", { class: "conflict-label", text: t("Title") }), titleInput,
      h("label", { class: "conflict-label", text: t("Notes") }), notesInput,
      h("div", { class: "conflict-merge-row" },
        h("div", { class: "conflict-merge-col" },
          h("label", { class: "conflict-label", text: t("Date") }), dateInput),
        h("div", { class: "conflict-merge-col" },
          h("label", { class: "conflict-label", text: t("Time") }), timeInput))));
  }

  const run = async (resolution, dialog) => {
    try {
      const ok = await store.resolveConflict(conflict.uuid, resolution);
      if (!ok) return false;
      dialog.close();
      showToast(t("Conflict resolved"));
      return true;
    } catch (err) {
      if (err && err.status === 409) {
        safeOpen(conflict.id);
      } else {
        showToast(t("Save failed"));
      }
      return false;
    }
  };

  const buttons = [];
  if (action === "delete") {
    buttons.push({
      text: t("Use server version"), kind: "flat", keepOpen: true, name: "server",
      onClick: dialog => run({ source: "server" }, dialog),
    });
    buttons.push({
      text: t("Delete on server"), kind: "flat", danger: true, keepOpen: true, name: "delete",
      onClick: dialog => run({ delete: true }, dialog),
    });
  } else {
    buttons.push({
      text: t("Use server version"), kind: "flat", keepOpen: true, name: "server",
      onClick: dialog => run({ source: "server" }, dialog),
    });
    buttons.push({
      text: t("Use local version"), kind: "flat", keepOpen: true, name: "local",
      onClick: dialog => run({ source: "local" }, dialog),
    });
    if (action === "save") {
      buttons.push({
        text: t("Save merged"), kind: "primary", keepOpen: true, name: "merged",
        onClick: dialog => run({
          source: "merged",
          title: titleInput.value,
          notes: notesInput.value,
          dueDate: dateInput.value,
          dueTime: timeInput.value,
        }, dialog),
      });
    }
  }
  buttons.push({ text: t("Close"), kind: "flat", name: "close" });

  const dialog = openDialog({
    title: t("Sync conflict"),
    className: "conflict-dialog",
    content,
    buttons,
    onClose: () => {
      if (activeDialog === dialog) activeDialog = null;
    },
  });
  activeDialog = dialog;
  dialog.box.dataset.conflictUuid = conflict.uuid;
  return dialog;
}

export function openConflictView(todoId) {
  return safeOpen(todoId);
}
