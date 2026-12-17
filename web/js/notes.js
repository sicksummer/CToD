export const OBJECT = "\ufffc";

const URL_RE = /(?:https?:\/\/|www\.)[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+/gi;
const TRAILING = /[.,;:!?)']+$/;

export function pyToJsIndex(text, pyIndex) {
  if (pyIndex <= 0) return 0;
  let js = 0;
  let cp = 0;
  for (const ch of text) {
    if (cp >= pyIndex) break;
    js += ch.length;
    cp += 1;
  }
  return js;
}

export function jsToPyIndex(text, jsIndex) {
  let cp = 0;
  let i = 0;
  const limit = Math.min(jsIndex, text.length);
  while (i < limit) {
    const code = text.charCodeAt(i);
    if (code >= 0xd800 && code <= 0xdbff && i + 1 < text.length) i += 2;
    else i += 1;
    cp += 1;
  }
  return cp;
}

export function parseFormat(fmt) {
  let data = fmt;
  if (typeof fmt === "string") {
    if (!fmt) return [];
    try {
      data = JSON.parse(fmt);
    } catch {
      return [];
    }
  }
  if (!Array.isArray(data)) return [];
  const runs = [];
  for (const item of data) {
    if (!Array.isArray(item)) continue;
    let start;
    let end;
    let href;
    if (item.length === 3 || item.length === 4) {
      start = item[0];
      end = item[1];
      href = item[item.length - 1];
    } else {
      continue;
    }
    start = Number(start);
    end = Number(end);
    if (!Number.isFinite(start) || !Number.isFinite(end)) continue;
    if (end > start && typeof href === "string" && href) {
      runs.push({ start, end, href });
    }
  }
  return runs;
}

export function dumpFormat(runs) {
  const sorted = (runs || [])
    .filter(run => run && run.end > run.start && run.href)
    .map(run => ({ start: Math.max(0, Math.trunc(run.start)), end: Math.max(0, Math.trunc(run.end)), href: run.href }));
  sorted.sort((a, b) => a.start - b.start || a.end - b.end);
  const merged = [];
  for (const run of sorted) {
    if (run.end <= run.start) continue;
    const last = merged[merged.length - 1];
    if (last && last.end === run.start && last.href === run.href) {
      last.end = run.end;
    } else {
      merged.push({ ...run });
    }
  }
  if (merged.length === 0) return "";
  return JSON.stringify(merged.map(run => [run.start, run.end, run.href]));
}

export function runsToJs(text, runs) {
  return runs.map(run => ({
    start: pyToJsIndex(text, run.start),
    end: pyToJsIndex(text, run.end),
    href: run.href,
  })).filter(run => run.end > run.start);
}

export function runsToPy(text, runs) {
  return runs.map(run => ({
    start: jsToPyIndex(text, run.start),
    end: jsToPyIndex(text, run.end),
    href: run.href,
  })).filter(run => run.end > run.start);
}

export function segments(text, runs) {
  const n = text.length;
  const cuts = new Set([0, n]);
  for (const run of runs || []) {
    cuts.add(Math.min(Math.max(run.start, 0), n));
    cuts.add(Math.min(Math.max(run.end, 0), n));
  }
  const points = [...cuts].sort((a, b) => a - b);
  const out = [];
  for (let i = 0; i + 1 < points.length; i++) {
    const a = points[i];
    const b = points[i + 1];
    if (b <= a) continue;
    let href = "";
    for (const run of runs || []) {
      if (run.start <= a && b <= run.end) href = run.href;
    }
    out.push({ start: a, end: b, href });
  }
  return out;
}

export function normalizeUrl(text) {
  text = (text || "").trim();
  if (!text) return "";
  if (text.includes("://") || /^(mailto:|tel:)/i.test(text)) return text;
  return "https://" + text;
}

const NETWORK_PREFIX_RE = /^(?:https?:\/\/|www\.)/i;
const DOMAIN_RE = /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+(?::\d{1,5})?(?:[/?#]\S*)?$/;

// A network address is http://, https:// or www. followed by something, or a domain such as
// example.com / example.com/path. Anything else is content to show and copy.
export function isNetworkAddress(text) {
  text = (text || "").trim();
  if (!text || /\s/.test(text)) return false;
  if (NETWORK_PREFIX_RE.test(text)) return true;
  return DOMAIN_RE.test(text);
}

export function normalizeLink(text) {
  text = (text || "").trim();
  if (!text) return "";
  if (isNetworkAddress(text)) return /^https?:\/\//i.test(text) ? text : "https://" + text;
  return text;
}

export function linkIcon(text) {
  return isNetworkAddress(text) ? "🛜" : "🔗";
}

// Older links were put on the selected text itself. Convert them to the text followed by a link
// icon (🛜 network address, 🔗 other content); runs that already are an icon stay as they are.
// notes and runs use JS UTF-16 offsets (runs from runsToJs).
export function migrateLinks(notes, runs) {
  notes = notes || "";
  runs = runs || [];
  if (!notes || runs.length === 0) return { notes, runs };
  let changed = false;
  const out = [];
  const nextRuns = [];
  let pos = 0;
  for (const seg of segments(notes, runs)) {
    const piece = notes.slice(seg.start, seg.end);
    if (!seg.href) {
      out.push(piece);
      pos += piece.length;
      continue;
    }
    const target = normalizeLink(seg.href);
    const icon = linkIcon(target);
    if (piece === icon) {
      out.push(piece);
      nextRuns.push({ start: pos, end: pos + icon.length, href: seg.href });
      pos += icon.length;
      continue;
    }
    out.push(piece);
    out.push(icon);
    const start = pos + piece.length;
    nextRuns.push({ start, end: start + icon.length, href: target });
    pos = start + icon.length;
    changed = true;
  }
  if (!changed) return { notes, runs };
  return { notes: out.join(""), runs: nextRuns };
}

export function linkRangeAt(runs, pos) {
  const sorted = [...(runs || [])].sort((a, b) => a.start - b.start || a.end - b.end);
  for (let i = 0; i < sorted.length; i++) {
    const run = sorted[i];
    if (run.href && (run.start <= pos && pos < run.end || run.end === pos)) {
      let first = i;
      let last = i;
      while (first > 0 && sorted[first - 1].href === run.href && sorted[first - 1].end === sorted[first].start) first--;
      while (last + 1 < sorted.length && sorted[last + 1].href === run.href
        && sorted[last + 1].start === sorted[last].end) last++;
      return { start: sorted[first].start, end: sorted[last].end, href: run.href };
    }
  }
  return { start: pos, end: pos, href: "" };
}

export function formatAt(runs, start) {
  const range = linkRangeAt(runs, start);
  return { href: range.href, linkStart: range.start, linkEnd: range.end };
}

export function setLinkRuns(runs, start, end, href) {
  if (end <= start) {
    const range = linkRangeAt(runs, start);
    if (!range.href) return [...(runs || [])];
    start = range.start;
    end = range.end;
  }
  href = href ? normalizeUrl(href) : "";
  const result = [];
  for (const run of runs || []) {
    if (run.end <= start || run.start >= end) {
      result.push({ ...run });
      continue;
    }
    if (run.start < start) result.push({ start: run.start, end: start, href: run.href });
    if (run.end > end) result.push({ start: end, end: run.end, href: run.href });
  }
  if (href) result.push({ start, end, href });
  // Normalize through dump/parse to merge adjacent runs and keep order.
  return parseFormat(dumpFormat(result));
}

export function alignNotes(notes, count) {
  notes = notes || "";
  const have = (notes.match(/\ufffc/g) || []).length;
  if (have > count) {
    const parts = notes.split(OBJECT);
    return parts.slice(0, count + 1).join(OBJECT) + parts.slice(count + 1).join("");
  }
  if (have < count) {
    const separator = notes && !notes.endsWith("\n") ? "\n" : "";
    return notes + separator + OBJECT.repeat(count - have);
  }
  return notes;
}

export function dropMarkers(notes, indices) {
  const drop = new Set(indices || []);
  if (drop.size === 0) return notes || "";
  const parts = (notes || "").split(OBJECT);
  let out = parts[0];
  for (let i = 0; i < parts.length - 1; i++) {
    if (!drop.has(i)) out += OBJECT;
    out += parts[i + 1];
  }
  return out;
}

export function plainText(notes) {
  return (notes || "").replace(/\uFFFC/g, "");
}

function escapeHtml(text) {
  return String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function escapeAttr(text) {
  return escapeHtml(text).replace(/"/g, "&quot;");
}

// Notes as HTML for the clipboard: line breaks as <br>, links as <a href>, inline images as
// <img src> (resolveUrl makes the image addresses absolute for other apps).
export function notesToHtml(notes, images, formatOrRuns, resolveUrl = url => url) {
  notes = notes || "";
  images = images || [];
  const initialRuns = typeof formatOrRuns === "string"
    ? runsToJs(notes, parseFormat(formatOrRuns))
    : (formatOrRuns || []);
  const migrated = migrateLinks(notes, initialRuns);
  notes = migrated.notes;
  const runs = migrated.runs;
  const out = [];
  let imageIndex = 0;
  for (const seg of segments(notes, runs)) {
    const part = notes.slice(seg.start, seg.end);
    const pieces = part.split(OBJECT);
    pieces.forEach((piece, index) => {
      if (piece) {
        const escaped = escapeHtml(piece).replace(/\n/g, "<br>");
        out.push(seg.href ? `<a href="${escapeAttr(seg.href)}">${escaped}</a>` : escaped);
      }
      if (index < pieces.length - 1) {
        const src = images[imageIndex++];
        if (src) out.push(`<img src="${escapeAttr(resolveUrl(src))}" alt="">`);
      }
    });
  }
  return `<div style="white-space:pre-wrap;">${out.join("")}</div>`;
}

function appendLinkified(parent, text) {
  let pos = 0;
  URL_RE.lastIndex = 0;
  let match;
  while ((match = URL_RE.exec(text)) !== null) {
    const url = match[0].replace(TRAILING, "");
    if (!url) continue;
    if (match.index > pos) {
      parent.appendChild(document.createTextNode(text.slice(pos, match.index)));
    }
    const href = /^http/i.test(url) ? url : "http://" + url;
    const a = document.createElement("a");
    a.className = "notes-link";
    a.href = href;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.textContent = url;
    a.addEventListener("click", event => event.stopPropagation());
    parent.appendChild(a);
    pos = match.index + url.length;
    URL_RE.lastIndex = pos;
  }
  if (pos < text.length) parent.appendChild(document.createTextNode(text.slice(pos)));
}

export function renderNotes(notes, images, format, options = {}) {
  notes = notes || "";
  images = images || [];
  const migrated = migrateLinks(notes, runsToJs(notes, parseFormat(format)));
  notes = migrated.notes;
  const runs = migrated.runs;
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
          const network = isNetworkAddress(seg.href);
          if (network) {
            a.href = normalizeLink(seg.href);
            a.target = "_blank";
            a.rel = "noopener noreferrer";
          } else {
            a.setAttribute("role", "button");
            a.tabIndex = 0;
          }
          a.textContent = piece;
          a.addEventListener("click", event => {
            event.stopPropagation();
            if (!network) event.preventDefault();
            if (options.onLinkClick) {
              event.preventDefault();
              options.onLinkClick(seg.href);
            }
          });
          if (!network && options.onLinkClick) {
            a.addEventListener("keydown", event => {
              if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                options.onLinkClick(seg.href);
              }
            });
          }
          fragment.appendChild(a);
        } else {
          appendLinkified(fragment, piece);
        }
      }
      if (index < pieces.length - 1) {
        const src = images[imageIndex++];
        if (src) {
          const img = document.createElement("img");
          img.className = "notes-image";
          img.src = src;
          img.alt = "";
          img.draggable = false;
          img.addEventListener("click", event => {
            event.preventDefault();
            event.stopPropagation();
            if (options.onImageClick) options.onImageClick(src);
          });
          fragment.appendChild(img);
        }
      }
    });
  }
  return fragment;
}
