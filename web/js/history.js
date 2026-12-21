import { t } from "./i18n.js";
import { formatStamp } from "./util.js";

// History shown under an expanded row and in search results, one attribute per line.
export function historyLines(todo) {
  const parts = [];
  if (todo.createdAt) parts.push(t("Created: %1", formatStamp(todo.createdAt)));
  if (todo.hasModified && todo.modifiedAt) parts.push(t("Modified: %1", formatStamp(todo.modifiedAt)));
  if (todo.done && todo.doneAt) parts.push(t("Completed: %1", formatStamp(todo.doneAt)));
  if (Number(todo.delayTimes || 0) > 0) parts.push(t("Delayed %1 times", Number(todo.delayTimes)));
  return parts;
}

export function historyLabel(todo) {
  return historyLines(todo).join("\n");
}
