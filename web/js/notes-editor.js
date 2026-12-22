import {
  OBJECT, parseFormat, dumpFormat, runsToJs, runsToPy, segments, alignNotes,
  setLinkRuns, formatAt, linkRangeAt, normalizeUrl, normalizeLink, linkIcon, migrateLinks,
  plainText, notesToHtml, browserLinkSpans,
} from "./notes.js";
import { NOTES_CLIPBOARD_MIME } from "./util.js";

function absoluteUrl(url) {
  try {
    return new URL(url, window.location.href).href;
  } catch {
    return url;
  }
}

// Parses HTML copied from the notes list or the editor back into notes: images pointing at this
// server's image URLs become inline image markers, links become format runs.
function parseCopiedHtml(html) {
  let doc;
  try {
    doc = new DOMParser().parseFromString(html, "text/html");
  } catch {
    return null;
  }
  if (!doc || !doc.body) return null;
  const textParts = [];
  const images = [];
  const runs = [];
  let length = 0;
  const append = value => {
    if (!value) return;
    textParts.push(value);
    length += value.length;
  };
  const imageSrc = raw => {
    if (!raw) return "";
    if (/^data:image\//i.test(raw)) return raw;
    let url;
    try {
      url = new URL(raw, window.location.href);
    } catch {
      return "";
    }
    if (url.origin !== window.location.origin) return "";
    return /^\/api\/v1\/(images|pasted)\/[^/]+$/.test(url.pathname) ? url.pathname : "";
  };
  const endsWithNewline = () => textParts.join("").endsWith("\n");
  const walk = (element, rootLevel) => {
    for (const child of [...element.childNodes]) {
      if (child.nodeType === 3) {
        append(child.data.replace(/\u00a0/g, " ").replace(/\uFFFC/g, ""));
        continue;
      }
      if (child.nodeType !== 1) continue;
      const tag = child.tagName;
      if (tag === "BR") {
        append("\n");
      } else if (tag === "IMG") {
        const src = imageSrc(child.getAttribute("src"));
        if (src) {
          images.push(src);
          append(OBJECT);
        }
      } else if (tag === "A") {
        const start = length;
        walk(child, false);
        const href = child.getAttribute("href") || "";
        if (length > start && href) runs.push({ start, end: length, href });
      } else if (tag === "DIV" || tag === "P" || tag === "LI") {
        if (length > 0 && !endsWithNewline()) append("\n");
        walk(child, false);
        if (rootLevel && length > 0 && !endsWithNewline()) append("\n");
      } else if (tag === "META" || tag === "STYLE" || tag === "SCRIPT" || tag === "TITLE") {
        // not content
      } else {
        walk(child, false);
      }
    }
  };
  walk(doc.body, true);
  const notes = textParts.join("").replace(/\n+$/, "");
  return { notes, images, runs: normalizeRuns(runs, notes.length) };
}

function nodeLength(node) {
  if (node.nodeType === 3) return node.data.length;
  if (node.nodeType === 1) {
    if (node.tagName === "IMG" || node.tagName === "BR") return 1;
    let total = 0;
    for (const child of node.childNodes) total += nodeLength(child);
    return total;
  }
  return 0;
}

function serializeDom(root) {
  const textParts = [];
  const images = [];
  const runs = [];
  let length = 0;

  function appendText(value) {
    if (!value) return;
    textParts.push(value);
    length += value.length;
  }

  function visit(element, isRoot = false) {
    const children = [...element.childNodes];
    children.forEach((child, index) => {
      if (child.nodeType === 3) {
        appendText(child.data.replace(/\u00a0/g, " "));
        return;
      }
      if (child.nodeType !== 1) return;
      const tag = child.tagName;
      if (tag === "BR") {
        // Browsers leave a trailing <br> in an empty editable; ignore that filler.
        if (isRoot && index === children.length - 1) return;
        appendText("\n");
        return;
      }
      if (tag === "IMG") {
        images.push(child.dataset.src || child.getAttribute("src") || "");
        appendText(OBJECT);
        return;
      }
      if (tag === "A") {
        const start = length;
        for (const grand of child.childNodes) {
          if (grand.nodeType === 3) {
            appendText(grand.data.replace(/\u00a0/g, " "));
          } else if (grand.nodeType === 1) {
            const grandTag = grand.tagName;
            if (grandTag === "IMG") {
              images.push(grand.dataset.src || grand.getAttribute("src") || "");
              appendText(OBJECT);
            } else if (grandTag === "BR") {
              appendText("\n");
            } else {
              visit(grand, false);
            }
          }
        }
        const end = length;
        const href = child.dataset.href || child.getAttribute("data-href") || "";
        if (end > start && href) runs.push({ start, end, href });
        return;
      }
      if (tag === "DIV" || tag === "P" || tag === "LI") {
        if (length > 0 && !textParts.join("").endsWith("\n")) appendText("\n");
        visit(child, false);
        return;
      }
      visit(child, false);
    });
  }
  visit(root, true);
  const notes = textParts.join("");
  return { notes, images, runs: normalizeRuns(runs, notes.length) };
}

function normalizeRuns(runs, textLength) {
  const clamped = runs
    .map(run => ({
      start: Math.max(0, Math.min(textLength, run.start)),
      end: Math.max(0, Math.min(textLength, run.end)),
      href: run.href,
    }))
    .filter(run => run.end > run.start && run.href);
  clamped.sort((a, b) => a.start - b.start || a.end - b.end);
  const merged = [];
  for (const run of clamped) {
    const last = merged[merged.length - 1];
    if (last && last.end === run.start && last.href === run.href) last.end = run.end;
    else merged.push({ ...run });
  }
  return merged;
}

function appendAutoLinkedText(fragment, text) {
  let pos = 0;
  for (const span of browserLinkSpans(text)) {
    if (span.start > pos) fragment.appendChild(document.createTextNode(text.slice(pos, span.start)));
    const auto = document.createElement("span");
    auto.className = "notes-auto-link";
    auto.dataset.href = span.text;
    auto.textContent = span.text;
    fragment.appendChild(auto);
    pos = span.end;
  }
  if (pos < text.length) fragment.appendChild(document.createTextNode(text.slice(pos)));
}

function buildDom(root, notes, images, runs) {
  while (root.firstChild) root.removeChild(root.firstChild);
  const fragment = document.createDocumentFragment();
  let imageIndex = 0;
  for (const seg of segments(notes, runs)) {
    const part = notes.slice(seg.start, seg.end);
    const pieces = part.split(OBJECT);
    pieces.forEach((piece, index) => {
      if (piece) {
        if (seg.href) {
          const a = document.createElement("a");
          a.className = "notes-link";
          a.dataset.href = seg.href;
          a.textContent = piece;
          fragment.appendChild(a);
        } else {
          appendAutoLinkedText(fragment, piece);
        }
      }
      if (index < pieces.length - 1) {
        const src = images[imageIndex++];
        if (src) {
          const img = document.createElement("img");
          img.className = "notes-editor-image";
          img.src = src;
          img.dataset.src = src;
          img.alt = "";
          img.draggable = false;
          img.contentEditable = "false";
          fragment.appendChild(img);
        }
      }
    });
  }
  root.appendChild(fragment);
}

function offsetOfPoint(root, node, offset) {
  if (node === root) {
    let pos = 0;
    for (let i = 0; i < offset && i < root.childNodes.length; i++) {
      pos += nodeLength(root.childNodes[i]);
    }
    return pos;
  }
  let pos = 0;
  let found = null;
  function visit(element) {
    for (const child of element.childNodes) {
      if (found !== null) return;
      if (child === node) {
        if (child.nodeType === 3) {
          found = pos + Math.min(offset, child.data.length);
        } else if (child.nodeType === 1) {
          if (child.tagName === "IMG" || child.tagName === "BR") {
            found = pos + (offset > 0 ? 1 : 0);
          } else {
            let p = pos;
            for (let i = 0; i < offset && i < child.childNodes.length; i++) {
              p += nodeLength(child.childNodes[i]);
            }
            found = p;
          }
        } else {
          found = pos;
        }
        return;
      }
      if (child.nodeType === 3) {
        pos += child.data.length;
      } else if (child.nodeType === 1) {
        if (child.tagName === "IMG" || child.tagName === "BR") {
          pos += 1;
        } else {
          visit(child);
          if (found !== null) return;
        }
      }
    }
  }
  visit(root);
  return found === null ? 0 : found;
}

function collectLeaves(root) {
  const leaves = [];
  let pos = 0;
  function walk(element) {
    for (const child of element.childNodes) {
      if (child.nodeType === 3) {
        const len = child.data.length;
        leaves.push({ type: "text", node: child, start: pos, end: pos + len });
        pos += len;
      } else if (child.nodeType === 1) {
        if (child.tagName === "IMG" || child.tagName === "BR") {
          leaves.push({ type: "atom", node: child, start: pos, end: pos + 1 });
          pos += 1;
        } else {
          walk(child);
        }
      }
    }
  }
  walk(root);
  return { leaves, total: pos };
}

function setSelectionOffsets(root, start, end) {
  const { leaves, total } = collectLeaves(root);
  const selection = window.getSelection();
  if (!selection) return;
  const boundary = (offset, preferEnd) => {
    if (leaves.length === 0) return { node: root, offset: 0 };
    if (offset <= 0) {
      const first = leaves[0];
      if (first.type === "text") return { node: first.node, offset: 0 };
      const parent = first.node.parentNode;
      return { node: parent, offset: Array.prototype.indexOf.call(parent.childNodes, first.node) };
    }
    if (offset >= total) {
      const last = leaves[leaves.length - 1];
      if (last.type === "text") return { node: last.node, offset: last.node.data.length };
      const parent = last.node.parentNode;
      return { node: parent, offset: Array.prototype.indexOf.call(parent.childNodes, last.node) + 1 };
    }
    for (const leaf of leaves) {
      if (offset < leaf.start || offset > leaf.end) continue;
      if (leaf.type === "text") {
        if (offset > leaf.start && offset < leaf.end) {
          return { node: leaf.node, offset: offset - leaf.start };
        }
        if (offset === leaf.start) return { node: leaf.node, offset: 0 };
        if (offset === leaf.end) return { node: leaf.node, offset: leaf.node.data.length };
      } else {
        const parent = leaf.node.parentNode;
        const index = Array.prototype.indexOf.call(parent.childNodes, leaf.node);
        if (offset === leaf.start) return { node: parent, offset: index };
        if (offset === leaf.end) return { node: parent, offset: index + 1 };
      }
    }
    const last = leaves[leaves.length - 1];
    if (last.type === "text") return { node: last.node, offset: last.node.data.length };
    const parent = last.node.parentNode;
    return { node: parent, offset: Array.prototype.indexOf.call(parent.childNodes, last.node) + 1 };
  };
  const a = boundary(start, false);
  const b = boundary(end, true);
  try {
    const range = document.createRange();
    range.setStart(a.node, a.offset);
    range.setEnd(b.node, b.offset);
    selection.removeAllRanges();
    selection.addRange(range);
  } catch {
    // Selection restore is best-effort.
  }
}

export class NotesEditor {
  constructor(container, options = {}) {
    this.root = container;
    this.options = options;
    this.root.classList.add("notes-editor");
    this.root.contentEditable = "true";
    this.root.spellcheck = false;
    this.root.setAttribute("role", "textbox");
    this.root.setAttribute("aria-multiline", "true");
    if (options.placeholder) this.root.dataset.placeholder = options.placeholder;
    this.notes = "";
    this.images = [];
    this.runs = [];
    this.history = [];
    this.historyIndex = -1;
    this.composing = false;
    this._attach();
  }

  _attach() {
    const root = this.root;
    root.addEventListener("input", () => {
      if (this.composing) return;
      const selection = this.selectionOffsets();
      this._syncFromDom();
      this._refreshAutoLinksDom(selection);
      this._recordHistory(true);
      this._notify();
    });
    root.addEventListener("compositionstart", () => {
      const anchor = this._linkAtCaretEnd();
      this._compositionLink = anchor ? { anchor, length: anchor.textContent.length } : null;
      this.composing = true;
    });
    root.addEventListener("compositionend", () => {
      this.composing = false;
      this._leaveCompositionLink();
      const selection = this.selectionOffsets();
      this._syncFromDom();
      this._refreshAutoLinksDom(selection);
      this._recordHistory(true);
      this._notify();
    });
    root.addEventListener("beforeinput", event => {
      if (this.composing) return;
      const type = event.inputType || "";
      if (type !== "insertText" && type !== "insertParagraph" && type !== "insertLineBreak") return;
      const text = type === "insertText" ? (event.data || "") : "\n";
      if (!text) return;
      event.preventDefault();
      this.insertText(text, true);
    });
    root.addEventListener("keydown", event => {
      if (this.composing) return;
      const mod = event.ctrlKey || event.metaKey;
      if (mod && !event.altKey && event.key.toLowerCase() === "z") {
        event.preventDefault();
        if (event.shiftKey) this.redo();
        else this.undo();
        return;
      }
      if (mod && !event.altKey && event.key.toLowerCase() === "y") {
        event.preventDefault();
        this.redo();
        return;
      }
      if (event.key === "Enter" && !mod && !event.altKey) {
        event.preventDefault();
        this.insertText("\n");
        return;
      }
      if (event.key === "Tab" && !mod && !event.altKey) {
        event.preventDefault();
        this.insertText("    ");
      }
    });
    root.addEventListener("copy", event => {
      const offsets = this.selectionOffsets();
      if (!offsets || offsets.end <= offsets.start || !event.clipboardData) return;
      const content = this.contentForOffsets(offsets.start, offsets.end);
      if (!content || (!content.notes && content.images.length === 0)) return;
      event.preventDefault();
      event.clipboardData.setData("text/plain", plainText(content.notes));
      event.clipboardData.setData("text/html", notesToHtml(content.notes, content.images, content.runs, absoluteUrl));
      event.clipboardData.setData(NOTES_CLIPBOARD_MIME, JSON.stringify(content));
    });
    root.addEventListener("paste", event => {
      const clipboard = event.clipboardData;
      if (!clipboard) return;
      const offsets = this.selectionOrEnd();
      const custom = clipboard.getData(NOTES_CLIPBOARD_MIME);
      if (custom) {
        try {
          const data = JSON.parse(custom);
          if (data && typeof data.notes === "string") {
            event.preventDefault();
            this.insertContentAt(offsets, data);
            return;
          }
        } catch {
          // fall through to HTML / plain text
        }
      }
      const html = clipboard.getData("text/html");
      if (html) {
        const parsed = parseCopiedHtml(html);
        if (parsed && (parsed.images.length > 0 || parsed.runs.length > 0)) {
          event.preventDefault();
          if (parsed.images.some(src => src.startsWith("data:")) && this.options.onPasteContent) {
            this.options.onPasteContent(parsed, offsets);
          } else {
            this.insertContentAt(offsets, parsed);
          }
          return;
        }
      }
      const imageFiles = [];
      if (clipboard.items) {
        for (const item of clipboard.items) {
          if (item.kind === "file" && item.type.startsWith("image/")) {
            const file = item.getAsFile();
            if (file) imageFiles.push(file);
          }
        }
      }
      if (imageFiles.length && this.options.onPasteImages) {
        event.preventDefault();
        this.options.onPasteImages(imageFiles, offsets);
        return;
      }
      const text = clipboard.getData("text/plain");
      if (text) {
        event.preventDefault();
        this.insertText(text);
      }
    });
    root.addEventListener("click", event => {
      const target = event.target;
      if (target && target.tagName === "IMG") {
        event.preventDefault();
        event.stopPropagation();
        if (this.options.onImageClick) this.options.onImageClick(target.dataset.src || target.src);
        return;
      }
      const linkNode = target && target.closest
        ? target.closest("a.notes-link, .notes-auto-link") : null;
      if (linkNode && (event.ctrlKey || event.metaKey)) {
        event.preventDefault();
        event.stopPropagation();
        const href = linkNode.dataset.href || linkNode.getAttribute("data-href") || "";
        if (href && this.options.onOpenLink) this.options.onOpenLink(href);
      }
    });
  }

  _refreshAutoLinksDom(selection) {
    if (browserLinkSpans(this.notes).length === 0
        && !this.root.querySelector(".notes-auto-link")) {
      return;
    }
    this._renderDom(selection);
  }

  _syncFromDom() {
    const data = serializeDom(this.root);
    this.notes = data.notes;
    this.images = data.images;
    this.runs = data.runs;
  }

  // The link element the collapsed caret is at the very end of (null when elsewhere).
  _linkAtCaretEnd() {
    const selection = window.getSelection();
    if (!selection || selection.rangeCount === 0) return null;
    const range = selection.getRangeAt(0);
    if (!range.collapsed || !this.root.contains(range.startContainer)) return null;
    let node = range.startContainer;
    if (node.nodeType === 3) {
      if (range.startOffset < node.data.length) return null;
    } else if (node.nodeType !== 1) {
      return null;
    }
    let cur = node;
    let anchor = null;
    while (cur && cur !== this.root) {
      if (cur.nodeType === 1 && cur.classList && cur.classList.contains("notes-link")) {
        anchor = cur;
        break;
      }
      cur = cur.parentNode;
    }
    if (!anchor) {
      // A caret directly between children of an element, right after a link (where the browser
      // would otherwise continue typing inside the link).
      const isLink = el => el && el.nodeType === 1 && el.classList && el.classList.contains("notes-link");
      if (node.nodeType === 1 && range.startOffset > 0) {
        const prev = node.childNodes[range.startOffset - 1];
        if (isLink(prev)) return prev;
      }
      if (node.nodeType === 3 && range.startOffset === 0) {
        let prev = node.previousSibling;
        while (prev && prev.nodeType === 3 && prev.data.length === 0) prev = prev.previousSibling;
        if (isLink(prev)) return prev;
      }
      return null;
    }
    // Nothing may follow the caret inside the link. When the caret sits directly in an element,
    // its offset must be at the end of that element's children.
    if (node.nodeType === 1) {
      if (node === anchor) {
        if (range.startOffset < node.childNodes.length) return null;
      } else if (range.startOffset < node.childNodes.length) {
        return null;
      }
    }
    let after = node;
    while (after && after !== anchor) {
      const parent = after.parentNode;
      if (!parent) return null;
      const index = Array.prototype.indexOf.call(parent.childNodes, after);
      for (let i = index + 1; i < parent.childNodes.length; i++) return null;
      after = parent;
    }
    return after === anchor ? anchor : null;
  }

  _caretAfter(node) {
    const parent = node.parentNode;
    if (!parent) return false;
    // Put the caret inside a text node after the link: a caret merely placed between the link
    // element and the next element makes the browser insert into the link again.
    let next = node.nextSibling;
    if (!next || next.nodeType !== 3) {
      next = document.createTextNode("");
      parent.insertBefore(next, node.nextSibling);
    }
    const range = document.createRange();
    range.setStart(next, 0);
    range.collapse(true);
    const selection = window.getSelection();
    if (!selection) return false;
    selection.removeAllRanges();
    selection.addRange(range);
    return true;
  }

  // Moves the caret out after the link when it is at the end of one, so that text typed next
  // stays outside the link.
  _leaveLinkAtCaret() {
    const anchor = this._linkAtCaretEnd();
    if (!anchor) return false;
    return this._caretAfter(anchor);
  }

  // Text composed by an IME at the end of a link cannot have its caret moved mid-composition;
  // move whatever was added out of the link once composition ends.
  _leaveCompositionLink() {
    const pending = this._compositionLink;
    this._compositionLink = null;
    if (!pending || !pending.anchor.isConnected) return;
    const anchor = pending.anchor;
    const full = anchor.textContent;
    if (full.length <= pending.length) return;
    if ([...anchor.childNodes].some(child => child.nodeType !== 3)) return;
    const added = full.slice(pending.length);
    anchor.textContent = full.slice(0, pending.length);
    const text = document.createTextNode(added);
    anchor.parentNode.insertBefore(text, anchor.nextSibling);
    const range = document.createRange();
    range.setStart(text, text.data.length);
    range.collapse(true);
    const selection = window.getSelection();
    if (selection) {
      selection.removeAllRanges();
      selection.addRange(range);
    }
  }

  _renderDom(selection = null) {
    buildDom(this.root, this.notes, this.images, this.runs);
    if (selection) setSelectionOffsets(this.root, selection.start, selection.end);
  }

  _notify() {
    if (this.options.onChange) this.options.onChange(this.getContent());
  }

  // The part of the notes between two offsets, with the images it contains and its links.
  contentForOffsets(start, end) {
    const notes = this.notes.slice(start, end);
    const firstImage = (this.notes.slice(0, start).match(/\uFFFC/g) || []).length;
    const count = (notes.match(/\uFFFC/g) || []).length;
    const images = this.images.slice(firstImage, firstImage + count);
    const runs = [];
    for (const run of this.runs) {
      const a = Math.max(run.start, start);
      const b = Math.min(run.end, end);
      if (b > a) runs.push({ start: a - start, end: b - start, href: run.href });
    }
    return { notes, images, runs: normalizeRuns(runs, notes.length) };
  }

  // Replaces the text between offsets with pasted notes (inline images and links included).
  insertContentAt(offsets, content) {
    this._syncFromDom();
    const start = Math.max(0, Math.min(offsets.start, this.notes.length));
    const end = Math.max(start, Math.min(offsets.end, this.notes.length));
    let images = Array.isArray(content.images) ? content.images.slice() : [];
    const notes = alignNotes(content.notes || "", images.length);
    let runs = Array.isArray(content.runs) ? content.runs : null;
    if (!runs && typeof content.format === "string") {
      runs = runsToJs(notes, parseFormat(content.format));
    }
    runs = normalizeRuns((runs || []).map(run => ({ ...run })), notes.length);
    const before = this.notes.slice(0, start);
    const after = this.notes.slice(end);
    const imageIndex = (before.match(/\uFFFC/g) || []).length;
    const removed = (this.notes.slice(start, end).match(/\uFFFC/g) || []).length;
    const nextImages = [
      ...this.images.slice(0, imageIndex),
      ...images,
      ...this.images.slice(imageIndex + removed),
    ];
    const delta = notes.length - (end - start);
    const nextRuns = [];
    for (const run of this.runs) {
      if (run.start < start) nextRuns.push({ start: run.start, end: Math.min(run.end, start), href: run.href });
      if (run.end > end) nextRuns.push({ start: Math.max(run.start, end) + delta, end: run.end + delta, href: run.href });
    }
    for (const run of runs) {
      nextRuns.push({ start: run.start + start, end: run.end + start, href: run.href });
    }
    this.notes = before + notes + after;
    this.images = nextImages;
    this.runs = normalizeRuns(nextRuns, this.notes.length);
    const caret = start + notes.length;
    this._renderDom({ start: caret, end: caret });
    this._recordHistory(false);
    this._notify();
    this.root.focus();
  }

  _snapshot(selection) {
    return {
      notes: this.notes,
      images: [...this.images],
      runs: this.runs.map(run => ({ ...run })),
      start: selection ? selection.start : null,
      end: selection ? selection.end : null,
    };
  }

  _sameState(a, b) {
    return a.notes === b.notes && JSON.stringify(a.images) === JSON.stringify(b.images)
      && JSON.stringify(a.runs) === JSON.stringify(b.runs);
  }

  _resetHistory() {
    const sel = this.selectionOffsets();
    this.history = [this._snapshot(sel)];
    this.historyIndex = 0;
    this._lastTyping = 0;
  }

  _recordHistory(typing) {
    const sel = this.selectionOffsets();
    const snapshot = this._snapshot(sel);
    const current = this.history[this.historyIndex];
    const now = Date.now();
    if (current && this._sameState(current, snapshot)) {
      current.start = snapshot.start;
      current.end = snapshot.end;
      return;
    }
    if (typing && current && this.historyIndex >= 0 && now - this._lastTyping < 700) {
      this.history[this.historyIndex] = snapshot;
      this.history.length = this.historyIndex + 1;
    } else {
      this.history = this.history.slice(0, this.historyIndex + 1);
      this.history.push(snapshot);
      if (this.history.length > 120) this.history.shift();
      this.historyIndex = this.history.length - 1;
    }
    this._lastTyping = typing ? now : 0;
  }

  _restoreSnapshot(snapshot) {
    this.notes = snapshot.notes;
    this.images = [...snapshot.images];
    this.runs = snapshot.runs.map(run => ({ ...run }));
    const sel = snapshot.start !== null && snapshot.end !== null
      ? { start: snapshot.start, end: snapshot.end } : null;
    this._renderDom(sel);
    this._notify();
  }

  load(notes, images, format) {
    const raw = notes || "";
    const migrated = migrateLinks(raw, runsToJs(raw, parseFormat(format)));
    this.notes = migrated.notes;
    this.images = [...(images || [])];
    this.runs = migrated.runs;
    this._renderDom();
    this._resetHistory();
  }

  getContent() {
    this._syncFromDom();
    return {
      notes: this.notes,
      images: [...this.images],
      format: dumpFormat(runsToPy(this.notes, this.runs)),
    };
  }

  sync() {
    return this.getContent();
  }

  focus() {
    this.root.focus();
  }

  hasFocus() {
    return document.activeElement === this.root || this.root.contains(document.activeElement);
  }

  selectionOffsets() {
    const selection = window.getSelection();
    if (!selection || selection.rangeCount === 0) return null;
    const range = selection.getRangeAt(0);
    if (!this.root.contains(range.startContainer) || !this.root.contains(range.endContainer)) {
      return null;
    }
    const start = offsetOfPoint(this.root, range.startContainer, range.startOffset);
    const end = offsetOfPoint(this.root, range.endContainer, range.endOffset);
    return { start: Math.min(start, end), end: Math.max(start, end) };
  }

  selectionOrEnd() {
    const offsets = this.selectionOffsets();
    if (offsets) return offsets;
    return { start: this.notes.length, end: this.notes.length };
  }

  _currentRange() {
    const selection = window.getSelection();
    if (selection && selection.rangeCount > 0) {
      const range = selection.getRangeAt(0);
      if (this.root.contains(range.startContainer) && this.root.contains(range.endContainer)) {
        return range;
      }
    }
    const range = document.createRange();
    range.selectNodeContents(this.root);
    range.collapse(false);
    return range;
  }

  _insertNodesAtSelection(nodes) {
    this.root.focus();
    this._leaveLinkAtCaret();
    for (const node of nodes) {
      const selection = window.getSelection();
      let range;
      if (selection && selection.rangeCount > 0) {
        const candidate = selection.getRangeAt(0);
        if (this.root.contains(candidate.startContainer) && this.root.contains(candidate.endContainer)) {
          range = candidate;
        }
      }
      if (!range) {
        range = document.createRange();
        range.selectNodeContents(this.root);
        range.collapse(false);
      }
      range.deleteContents();
      range.insertNode(node);
      const after = document.createRange();
      if (node.nodeType === 3) after.setStart(node, node.data.length);
      else after.setStartAfter(node);
      after.collapse(true);
      if (selection) {
        selection.removeAllRanges();
        selection.addRange(after);
      }
    }
  }

  insertText(text, typing = false) {
    if (!text) return;
    this.root.focus();
    this._leaveLinkAtCaret();
    const selection = window.getSelection();
    let range = null;
    if (selection && selection.rangeCount > 0) {
      const candidate = selection.getRangeAt(0);
      if (this.root.contains(candidate.startContainer) && this.root.contains(candidate.endContainer)) {
        range = candidate;
      }
    }
    if (!range) {
      range = document.createRange();
      range.selectNodeContents(this.root);
      range.collapse(false);
    }
    const placeCaret = (node, offset) => {
      if (!selection) return;
      const after = document.createRange();
      after.setStart(node, offset);
      after.collapse(true);
      selection.removeAllRanges();
      selection.addRange(after);
    };
    if (range.collapsed && range.startContainer.nodeType === 3) {
      const node = range.startContainer;
      node.insertData(range.startOffset, text);
      placeCaret(node, range.startOffset + text.length);
    } else if (range.collapsed && range.startContainer.nodeType === 1) {
      const parent = range.startContainer;
      const next = parent.childNodes[range.startOffset];
      if (next && next.nodeType === 3) {
        next.insertData(0, text);
        placeCaret(next, text.length);
      } else {
        const node = document.createTextNode(text);
        parent.insertBefore(node, next || null);
        placeCaret(node, node.data.length);
      }
    } else {
      range.deleteContents();
      const node = document.createTextNode(text);
      range.insertNode(node);
      placeCaret(node, node.data.length);
    }
    this._syncFromDom();
    this._refreshAutoLinksDom(this.selectionOffsets());
    this._recordHistory(typing);
    this._notify();
  }

  insertImagesAt(offsets, urls) {
    if (!urls || urls.length === 0) return;
    this.root.focus();
    if (offsets) setSelectionOffsets(this.root, offsets.start, offsets.end);
    const nodes = urls.map(url => {
      const img = document.createElement("img");
      img.className = "notes-editor-image";
      img.src = url;
      img.dataset.src = url;
      img.alt = "";
      img.draggable = false;
      img.contentEditable = "false";
      return img;
    });
    this._insertNodesAtSelection(nodes);
    this._syncFromDom();
    this._recordHistory(false);
    this._notify();
  }

  insertImages(urls) {
    const offsets = this.hasFocus() ? this.selectionOrEnd() : null;
    this.insertImagesAt(offsets, urls);
  }

  formatAtSelection() {
    this._syncFromDom();
    const offsets = this.selectionOrEnd();
    return { ...formatAt(this.runs, offsets.start), selectionStart: offsets.start, selectionEnd: offsets.end };
  }

  // Inserts a link icon (🔗) at the offsets (replacing the text between them); the icon carries
  // the link. Returns the icon.
  insertLinkAt(offsets, href) {
    const target = normalizeLink(href);
    if (!target) return "";
    const icon = linkIcon(target);
    this.insertContentAt(offsets || this.selectionOrEnd(), {
      notes: icon,
      images: [],
      runs: [{ start: 0, end: icon.length, href: target }],
    });
    this.root.focus();
    this._leaveLinkAtCaret();
    return icon;
  }

  insertLink(href) {
    return this.insertLinkAt(this.selectionOrEnd(), href);
  }

  linkAtOffset(pos) {
    return linkRangeAt(this.runs, pos);
  }

  setLink(start, end, href) {
    this._syncFromDom();
    if (href) {
      // Only the visible selected text is linked: surrounding spaces / line breaks are left out.
      while (start < end && /\s/.test(this.notes[start])) start += 1;
      while (end > start && /\s/.test(this.notes[end - 1])) end -= 1;
      if (end <= start) return;
    }
    const next = setLinkRuns(this.runs, start, end, href ? normalizeUrl(href) : "");
    this.runs = next;
    this._renderDom({ start: end, end });
    this._recordHistory(false);
    this._notify();
    this.root.focus();
    if (href) this._leaveLinkAtCaret();
  }

  undo() {
    if (this.historyIndex <= 0) return;
    this.historyIndex -= 1;
    this._restoreSnapshot(this.history[this.historyIndex]);
  }

  redo() {
    if (this.historyIndex >= this.history.length - 1) return;
    this.historyIndex += 1;
    this._restoreSnapshot(this.history[this.historyIndex]);
  }
}
