import { locale, language } from "./i18n.js";
import { iconSvg } from "./icons.js";

export function pad2(n) {
  return (n < 10 ? "0" : "") + n;
}

export function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  if (attrs) {
    for (const [key, value] of Object.entries(attrs)) {
      if (value === undefined || value === null || value === false) continue;
      if (key === "class") {
        el.className = value;
      } else if (key === "dataset") {
        Object.assign(el.dataset, value);
      } else if (key === "style") {
        if (typeof value === "string") el.style.cssText = value;
        else Object.assign(el.style, value);
      } else if (key.startsWith("on") && typeof value === "function") {
        el.addEventListener(key.slice(2).toLowerCase(), value);
      } else if (key === "text") {
        el.textContent = value;
      } else if (key === "html") {
        el.innerHTML = value;
      } else if (key in el && key !== "list" && key !== "form") {
        try { el[key] = value; } catch { el.setAttribute(key, value); }
      } else {
        el.setAttribute(key, value);
      }
    }
  }
  appendChildren(el, children);
  return el;
}

export function appendChildren(el, children) {
  for (const child of children) {
    if (child === null || child === undefined || child === false) continue;
    if (Array.isArray(child)) {
      appendChildren(el, child);
    } else if (child instanceof Node) {
      el.appendChild(child);
    } else {
      el.appendChild(document.createTextNode(String(child)));
    }
  }
}

export function clear(el) {
  while (el.firstChild) el.removeChild(el.firstChild);
  return el;
}

export function iconEl(name, size = 20, color = "#8E8E93") {
  return iconSvg(name, size, color);
}

export function parseIsoDate(iso) {
  const [y, m, d] = String(iso).slice(0, 10).split("-").map(Number);
  return new Date(y, (m || 1) - 1, d || 1);
}

export function isoFromDate(date) {
  return `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(date.getDate())}`;
}

export function addDaysIso(iso, days) {
  const date = parseIsoDate(iso);
  date.setDate(date.getDate() + days);
  return isoFromDate(date);
}

export function weekdayShortNames() {
  const fmt = new Intl.DateTimeFormat(locale(), { weekday: "short" });
  const names = [];
  for (let i = 0; i < 7; i++) {
    names.push(fmt.format(new Date(2024, 0, 7 + i)));
  }
  return names;
}

export function firstDayOfWeek() {
  return language() === "zh_CN" ? 1 : 0;
}

export function formatLongDate(iso) {
  if (!iso) return "";
  const date = parseIsoDate(iso);
  try {
    return new Intl.DateTimeFormat(locale(), {
      weekday: "long", year: "numeric", month: "long", day: "numeric"
    }).format(date);
  } catch {
    return iso;
  }
}

export function formatMonthYear(year, month) {
  try {
    return new Intl.DateTimeFormat(locale(), { year: "numeric", month: "long" })
      .format(new Date(year, month, 1));
  } catch {
    return `${year}-${pad2(month + 1)}`;
  }
}

export function formatYMD(stamp) {
  const part = String(stamp || "").slice(0, 10);
  const [y, m, d] = part.split("-").map(Number);
  if (!y || !m || !d) return "";
  return `${y}/${m}/${d}`;
}

export function formatStamp(stamp) {
  if (!stamp) return "";
  const datePart = String(stamp).slice(0, 10);
  const text = formatYMD(datePart);
  return String(stamp).length > 10 ? `${text} ${String(stamp).slice(11, 16)}` : text;
}

export function formatShortDate(iso) {
  if (!iso) return "";
  const date = parseIsoDate(iso);
  try {
    return new Intl.DateTimeFormat(locale(), { year: "numeric", month: "numeric", day: "numeric" })
      .format(date);
  } catch {
    return iso;
  }
}

export function parseClock(clock) {
  const [h, m] = String(clock || "00:00").split(":").map(Number);
  return { hour: Number.isFinite(h) ? h : 0, minute: Number.isFinite(m) ? m : 0 };
}

export function formatClock(hour, minute) {
  return `${pad2(hour)}:${pad2(minute)}`;
}

export function parseCoordinateText(text) {
  const match = /^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$/.exec(text || "");
  if (!match) return null;
  const lat = Number(match[1]);
  const lon = Number(match[2]);
  if (Math.abs(lat) > 90 || Math.abs(lon) > 180) return null;
  return [lat, lon];
}

export async function copyText(text) {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // fall through to the textarea fallback
  }
  const area = document.createElement("textarea");
  area.value = text;
  area.style.position = "fixed";
  area.style.opacity = "0";
  document.body.appendChild(area);
  area.select();
  let ok = false;
  try { ok = document.execCommand("copy"); } catch { ok = false; }
  area.remove();
  return ok;
}

export const NOTES_CLIPBOARD_MIME = "application/x-ctod-notes";

// Copies rich content: plain text for any app, HTML (images, links) and the app's own notes
// payload so pasting into a CToD note keeps images and links. Works on plain HTTP too (the
// async clipboard API is only available on HTTPS / localhost).
export function copyRich({ text = "", html = "", custom = null } = {}) {
  const onCopy = event => {
    if (!event.clipboardData) return;
    event.preventDefault();
    if (text) event.clipboardData.setData("text/plain", text);
    if (html) event.clipboardData.setData("text/html", html);
    if (custom) event.clipboardData.setData(NOTES_CLIPBOARD_MIME, JSON.stringify(custom));
  };
  document.addEventListener("copy", onCopy, true);
  const area = document.createElement("textarea");
  area.value = text;
  area.style.position = "fixed";
  area.style.opacity = "0";
  document.body.appendChild(area);
  area.select();
  let ok = false;
  try { ok = document.execCommand("copy"); } catch { ok = false; }
  area.remove();
  document.removeEventListener("copy", onCopy, true);
  return ok;
}

export function stopEvent(e) {
  e.stopPropagation();
}

export function deepEqual(a, b) {
  return JSON.stringify(a) === JSON.stringify(b);
}
