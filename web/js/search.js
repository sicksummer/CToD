const OBJECT = "\uFFFC";

function plainNotes(text) {
  return String(text || "").replaceAll(OBJECT, "");
}

export function makeSnippet(text, query, context = 30) {
  const plain = plainNotes(text).replace(/\s+/g, " ").trim();
  if (!plain) return "";
  const needle = String(query || "").trim().toLowerCase();
  const index = needle ? plain.toLowerCase().indexOf(needle) : -1;
  if (index < 0) {
    return plain.length <= 80 ? plain : plain.slice(0, 80).replace(/\s+$/, "") + "…";
  }
  const start = Math.max(0, index - context);
  const end = Math.min(plain.length, index + needle.length + context);
  return (start > 0 ? "…" : "") + plain.slice(start, end) + (end < plain.length ? "…" : "");
}

// Appends text with every case-insensitive occurrence of query wrapped in <mark>.
export function appendHighlighted(parent, text, query) {
  const source = String(text || "");
  const needle = String(query || "").trim();
  if (!needle) {
    parent.appendChild(document.createTextNode(source));
    return;
  }
  const lower = source.toLowerCase();
  const target = needle.toLowerCase();
  let pos = 0;
  while (true) {
    const index = lower.indexOf(target, pos);
    if (index < 0) break;
    if (index > pos) parent.appendChild(document.createTextNode(source.slice(pos, index)));
    const mark = document.createElement("mark");
    mark.className = "search-match";
    mark.textContent = source.slice(index, index + needle.length);
    parent.appendChild(mark);
    pos = index + needle.length;
  }
  if (pos < source.length) parent.appendChild(document.createTextNode(source.slice(pos)));
}

// Wraps every case-insensitive occurrence of query in the text under root (e.g. rendered notes,
// whose links and images stay as they are) in <mark>.
export function highlightMatches(root, query) {
  const needle = String(query || "").trim();
  if (!needle) return;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walker.nextNode()) nodes.push(walker.currentNode);
  for (const node of nodes) {
    if (!node.nodeValue.toLowerCase().includes(needle.toLowerCase())) continue;
    const fragment = document.createDocumentFragment();
    appendHighlighted(fragment, node.nodeValue, needle);
    node.parentNode.replaceChild(fragment, node);
  }
}

// The search's tag filter (an event is listed when it has any of the checked tags), in the order
// the page shows them; the same list as SEARCH_TAGS in ctod/common/search.py. "inTitle" depends on
// the query (see titleMatches); the others on the todo only (see eventTags).
export const SEARCH_TAGS = ["inTitle", "achievable", "unachievable", "today", "previous", "future", "completed",
  "notCompleted", "location", "repeat", "alarm", "notes", "images"];

// Whether the query is in the title itself (the "inTitle" tag: checked alone, only title matches
// are listed).
export function titleMatches(query, title) {
  const needle = String(query || "").trim().toLowerCase();
  return Boolean(needle) && String(title || "").toLowerCase().includes(needle);
}

// The SEARCH_TAGS a todo has (see event_tags in ctod/common/search.py). today: "YYYY-MM-DD";
// lastDay: the last day it shows on (store.lastDay), so an uncompleted todo carried over to today
// is also "today".
export function eventTags(todo, today, lastDay) {
  const achievable = todo.achievable !== false;
  const due = String(todo.dueDate || "");
  const tags = [achievable ? "achievable" : "unachievable"];
  if (due && due <= today && today <= (lastDay || due)) tags.push("today");
  if (due && due < today) tags.push("previous");
  if (due > today) tags.push("future");
  tags.push(todo.done ? "completed" : "notCompleted");
  if (todo.location) tags.push("location");
  if (achievable && todo.repeat) tags.push("repeat");
  if (achievable && due && todo.dueTime) tags.push("alarm");
  if (plainNotes(todo.notes).trim()) tags.push("notes");
  if (Array.isArray(todo.images) && todo.images.length) tags.push("images");
  return tags;
}
export function searchTodos(todos, query) {
  const needle = String(query || "").trim().toLowerCase();
  if (!needle) return [];
  const results = [];
  for (const todo of todos || []) {
    const title = String(todo.title || "");
    const notes = plainNotes(todo.notes);
    if (!title.toLowerCase().includes(needle) && !notes.toLowerCase().includes(needle)) continue;
    results.push({ todo, title, notesSnippet: makeSnippet(notes, query) });
  }
  return results;
}
