import { apiGet } from "./api.js";
import { addDaysIso } from "./util.js";

export class LunarService {
  constructor() {
    this.cache = new Map();
    this.pending = new Map();
  }

  get(iso) {
    return this.cache.get(iso) || { text: "", kind: "", full: "" };
  }

  async loadRange(startIso, endIso) {
    const key = `${startIso}..${endIso}`;
    if (this.pending.has(key)) return this.pending.get(key);
    const promise = apiGet(`/api/v1/lunar?start=${encodeURIComponent(startIso)}&end=${encodeURIComponent(endIso)}`)
      .then(data => {
        const days = (data && data.days) || {};
        for (const [iso, value] of Object.entries(days)) {
          this.cache.set(iso, value);
        }
        return days;
      })
      .catch(err => {
        console.warn("lunar load failed", err);
        return {};
      })
      .finally(() => this.pending.delete(key));
    this.pending.set(key, promise);
    return promise;
  }

  async ensureDay(iso) {
    if (this.cache.has(iso)) return this.cache.get(iso);
    await this.loadRange(iso, iso);
    return this.get(iso);
  }

  async ensureRange(startIso, endIso) {
    let missing = false;
    let cursor = startIso;
    while (cursor <= endIso) {
      if (!this.cache.has(cursor)) {
        missing = true;
        break;
      }
      cursor = addDaysIso(cursor, 1);
    }
    if (missing) await this.loadRange(startIso, endIso);
    return this.cache;
  }
}

export const lunarService = new LunarService();
