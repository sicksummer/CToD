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
