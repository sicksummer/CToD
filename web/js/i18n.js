import { apiI18n } from "./api.js";

const LANG = "en";
let messages = {};
let loaded = false;
let loading = null;

export async function loadLanguage() {
  if (loaded) return LANG;
  if (!loading) {
    loading = apiI18n(LANG).then(data => {
      messages = data && typeof data === "object" ? data : {};
      loaded = true;
      document.documentElement.lang = "en";
    }).finally(() => { loading = null; });
  }
  await loading;
  return LANG;
}

export function locale() {
  return "en-US";
}

export function t(source, ...args) {
  let text = Object.prototype.hasOwnProperty.call(messages, source) ? messages[source] : source;
  args.forEach((value, index) => {
    text = text.split("%" + (index + 1)).join(String(value));
  });
  return text;
}
