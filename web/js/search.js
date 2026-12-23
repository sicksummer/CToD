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

// Where the search looks, in the order the page shows the tags (In title / In notes / In address);
// all by default. "address" is the todo's location. Same list as SEARCH_FIELDS in
// ctod/common/search.py.
export const SEARCH_FIELDS = ["title", "notes", "address"];

// The todos with the query (case-insensitive) in any of the fields (an array or a Set).
export function searchTodos(todos, query, fields = SEARCH_FIELDS) {
  const needle = String(query || "").trim().toLowerCase();
  if (!needle) return [];
  const checked = new Set(fields);
  const results = [];
  for (const todo of todos || []) {
    const title = String(todo.title || "");
    const notes = plainNotes(todo.notes);
    const texts = { title, notes, address: String(todo.location || "") };
    if (!SEARCH_FIELDS.some(field => checked.has(field) && texts[field].toLowerCase().includes(needle))) continue;
    results.push({ todo, title, notesSnippet: makeSnippet(notes, query) });
  }
  return results;
}
