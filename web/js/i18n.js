import { apiI18n } from "./api.js";

let currentLang = "en";
let messages = {};
const listeners = [];

export function effectiveLanguage(setting) {
  if (setting === "zh_CN" || setting === "en") return setting;
  const languages = (navigator.languages && navigator.languages.length)
    ? navigator.languages : [navigator.language || "en"];
  for (const lang of languages) {
    if (/^zh/i.test(lang)) return "zh_CN";
  }
  return "en";
}

export async function loadLanguage(setting) {
  const lang = effectiveLanguage(setting);
  if (lang !== currentLang || Object.keys(messages).length === 0) {
    const data = await apiI18n(lang);
    messages = data && typeof data === "object" ? data : {};
    currentLang = lang;
    document.documentElement.lang = lang === "zh_CN" ? "zh-CN" : "en";
    listeners.forEach(fn => {
      try { fn(lang); } catch (err) { console.error(err); }
    });
  }
  return lang;
}

export function language() {
  return currentLang;
}

export function locale() {
  return currentLang === "zh_CN" ? "zh-CN" : "en-US";
}

export function t(source, ...args) {
  let text = Object.prototype.hasOwnProperty.call(messages, source) ? messages[source] : source;
  args.forEach((value, index) => {
    text = text.split("%" + (index + 1)).join(String(value));
  });
  return text;
}
