import {
  apiGet, apiPost, apiPut, apiPatch, apiDelete, apiLogin, apiLogout, uploadImage,
  setConnectionHandler,
} from "./api.js";

const SERVER_TIME_FORMAT = /^(\d{4})-(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d)$/;

function parseServerStamp(text) {
  const m = SERVER_TIME_FORMAT.exec(text || "");
  if (!m) return null;
  return Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]), Number(m[4]), Number(m[5]), Number(m[6]));
}

function pad2(n) {
  return (n < 10 ? "0" : "") + n;
}

// localStorage key of this browser's notes expand / collapse choices (event uuid -> true / false).
const EXPANDED_KEY = "ctod.expanded";

export class Store {
  constructor() {
    this.state = null;
    this.listeners = new Set();
    this.clockBase = null;
    this.refreshing = null;
    this._refreshingNow = null;
    this._pollingRevision = null;
    this._lastPollStarted = 0;
    this._manualSyncing = false;
    // Whether each row shows its notes is kept in this browser only (see setExpanded); it is not
    // saved on the server and not synced between devices.
    this._expanded = {};
    this._loadExpanded();
    this.listening = false;
    setConnectionHandler(connected => this._setConnection(connected ? "connected" : "disconnected"));
  }

  _setConnection(status) {
    if (this._manualSyncing && status !== "syncing") return;
    if (!this.state || this.state.connection === status) return;
    this.state.connection = status;
    this.emit({ kind: "connection" });
  }

  subscribe(fn) {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  emit(detail = {}) {
    for (const fn of [...this.listeners]) {
      try { fn(detail); } catch (err) { console.error(err); }
    }
  }

  syncClock(serverNow, today) {
    const base = parseServerStamp(serverNow);
    if (base !== null) {
      this.clockBase = { baseUtc: base, localAtSync: Date.now() };
    }
    if (this.state && today) this.state.today = today;
  }

  serverNowParts() {
    if (!this.clockBase) {
      const now = new Date();
      return {
        year: now.getFullYear(), month: now.getMonth() + 1, day: now.getDate(),
        hour: now.getHours(), minute: now.getMinutes(), second: now.getSeconds(),
        date: `${now.getFullYear()}-${pad2(now.getMonth() + 1)}-${pad2(now.getDate())}`,
        clock: `${pad2(now.getHours())}:${pad2(now.getMinutes())}`,
      };
    }
    const d = new Date(this.clockBase.baseUtc + (Date.now() - this.clockBase.localAtSync));
    const year = d.getUTCFullYear();
    const month = d.getUTCMonth() + 1;
    const day = d.getUTCDate();
    const hour = d.getUTCHours();
    const minute = d.getUTCMinutes();
    const second = d.getUTCSeconds();
    return {
      year, month, day, hour, minute, second,
      date: `${year}-${pad2(month)}-${pad2(day)}`,
      clock: `${pad2(hour)}:${pad2(minute)}`,
    };
  }

  applyBootstrap(data) {
    const settings = data.settings || {};
    this.state = {
      user: data.user,
      settings,
      appInfo: data.appInfo || {},
      todos: data.todos || [],
      trash: data.trash || [],
      patterns: data.patterns || [],
      revision: data.revision || 0,
      connection: "connected",
      today: data.today,
      serverNow: data.serverNow,
      amapEnabled: Boolean(data.amapEnabled),
      selectedDate: data.today,
      calendarShown: settings.calendarShown !== false,
      showCompleted: settings.showCompleted !== false,
    };
    this._applyExpanded();
    this.clockBase = null;
    this.syncClock(data.serverNow, data.today);
  }

  async login(username, password) {
    const data = await apiLogin(username, password);
    await this.loadBootstrap();
    return data.user;
  }

  async loadBootstrap() {
    const data = await apiGet("/api/v1/bootstrap");
    this.applyBootstrap(data);
    this.emit({ kind: "bootstrap" });
    return data;
  }

  async logout() {
    try { await apiLogout(); } catch { /* session may already be gone */ }
    this.stopPolling();
    this.state = null;
    this.clockBase = null;
  }

  startPolling() {
    if (this.pollingTimer) clearInterval(this.pollingTimer);
    this.pollingTimer = setInterval(() => {
      // Do not check document.visibilityState here: in an iOS standalone Web App it can stay
      // "hidden" after returning from the background, which stopped all polling until a reopen.
      if (this.state) this.pollRevision();
    }, 15000);
  }

  stopPolling() {
    if (this.pollingTimer) clearInterval(this.pollingTimer);
    this.pollingTimer = null;
  }

  async pollRevision() {
    if (!this.state) return;
    if (this._pollingRevision) return this._pollingRevision;
    this._lastPollStarted = Date.now();
    this._pollingRevision = (async () => {
      try {
        const data = await apiGet("/api/v1/revision");
        const todayChanged = data.today !== this.state.today;
        this.syncClock(data.serverNow, data.today);
        if (data.revision !== this.state.revision) {
          await this.refresh();
        } else if (todayChanged) {
          this.state.today = data.today;
          this.emit({ kind: "clock" });
        }
      } catch (err) {
        if (err && err.status === 401) return;
        console.warn("poll failed", err);
      } finally {
        this._pollingRevision = null;
      }
    })();
    return this._pollingRevision;
  }

  pollRevisionIfStale(maxAgeMs = 5000) {
    if (!this.state || this._pollingRevision) return;
    if (Date.now() - this._lastPollStarted < maxAgeMs) return;
    this.pollRevision();
  }

  async refresh() {
    if (!this.state) return;
    if (this.refreshing) return this.refreshing;
    this.refreshing = (async () => {
      const [todosData, trashData, patternsData] = await Promise.all([
        apiGet("/api/v1/todos"),
        apiGet("/api/v1/trash"),
        apiGet("/api/v1/patterns"),
      ]);
      if (!this.state) return;
      this.state.todos = todosData.todos || [];
      this.state.revision = todosData.revision;
      this._applyExpanded();
      this.state.trash = trashData.trash || [];
      if (patternsData && Array.isArray(patternsData.patterns)) {
        this.state.patterns = patternsData.patterns;
      }
      if (typeof todosData.amapEnabled === "boolean") this.state.amapEnabled = todosData.amapEnabled;
      if (todosData.today) this.state.today = todosData.today;
      this.syncClock(todosData.serverNow, todosData.today);
      this.emit({ kind: "refresh" });
    })().finally(() => { this.refreshing = null; });
    return this.refreshing;
  }

  async refreshNow() {
    if (!this.state) return false;
    if (this._refreshingNow) return this._refreshingNow;
    const started = Date.now();
    this._manualSyncing = true;
    this._setConnection("syncing");
    this._refreshingNow = (async () => {
      try {
        await this.refresh();
        // Keep the Syncing… state visible long enough to be noticed on fast local connections.
        const remaining = Math.max(0, 600 - (Date.now() - started));
        if (remaining > 0) await new Promise(resolve => setTimeout(resolve, remaining));
        this._manualSyncing = false;
        this._setConnection("connected");
        return true;
      } catch (err) {
        this._manualSyncing = false;
        if (err && err.code === "network_error") this._setConnection("disconnected");
        else if (err && err.status !== 401) this._setConnection("connected");
        throw err;
      } finally {
        this._refreshingNow = null;
      }
    })();
    return this._refreshingNow;
  }

  async getTodo(todoId) {
    const data = await apiGet(`/api/v1/todos/${todoId}`);
    return data.todo;
  }

  async saveTodo(todoId, payload) {
    const data = todoId >= 0
      ? await apiPut(`/api/v1/todos/${todoId}`, payload)
      : await apiPost("/api/v1/todos", payload);
    await this.refresh();
    return data.id;
  }

  async setDone(todoId, done) {
    await apiPost(`/api/v1/todos/${todoId}/done`, { done });
    await this.refresh();
  }

  _loadExpanded() {
    try {
      const saved = JSON.parse(localStorage.getItem(EXPANDED_KEY) || "{}");
      this._expanded = saved && typeof saved === "object" && !Array.isArray(saved) ? saved : {};
    } catch (err) {
      this._expanded = {};
    }
  }

  _saveExpanded() {
    try {
      localStorage.setItem(EXPANDED_KEY, JSON.stringify(this._expanded));
    } catch (err) {
      // Storage unavailable (e.g. private mode): the choice then lasts until the page is closed.
    }
  }

  _expandedKey(todo) {
    return String(todo.uuid || todo.id);
  }

  // Each todo's `expanded`: this browser's remembered choice, or shown by default when it has
  // notes. The server does not send or store this state.
  _applyExpanded() {
    for (const todo of this.state.todos || []) {
      const saved = this._expanded[this._expandedKey(todo)];
      todo.expanded = typeof saved === "boolean" ? saved : Boolean(todo.hasNotes);
    }
  }

  // Local only: remembered in this browser, nothing is sent to the server.
  setExpanded(todoId, expanded) {
    const todo = this.findTodo(todoId);
    if (!todo) return;
    todo.expanded = Boolean(expanded);
    this._expanded[this._expandedKey(todo)] = todo.expanded;
    this._saveExpanded();
    this.emit({ kind: "expand", todoId });
  }

  async moveTodo(todoId, toId) {
    await apiPost("/api/v1/todos/move", { id: todoId, toId });
    await this.refresh();
  }

  async copyTodo(todoId, day) {
    const data = await apiPost(`/api/v1/todos/${todoId}/copy`, { day });
    await this.refresh();
    return data.id;
  }

  async deleteTodo(todoId) {
    await apiDelete(`/api/v1/todos/${todoId}`);
    await this.refresh();
  }

  async restoreTodo(todoId, toToday) {
    await apiPost(`/api/v1/trash/${todoId}/restore`, { toToday });
    await this.refresh();
  }

  async emptyTrash() {
    await apiPost("/api/v1/trash/empty", {});
    await this.refresh();
  }

  async updateSettings(partial) {
    const data = await apiPatch("/api/v1/settings", partial);
    this.state.settings = data.settings;
    if (typeof data.amapEnabled === "boolean") this.state.amapEnabled = data.amapEnabled;
    if (Object.prototype.hasOwnProperty.call(partial, "calendarShown")) {
      this.state.calendarShown = Boolean(data.settings.calendarShown);
    }
    if (Object.prototype.hasOwnProperty.call(partial, "showCompleted")) {
      this.state.showCompleted = Boolean(data.settings.showCompleted);
    }
    this.emit({ kind: "settings" });
    return data.settings;
  }

  async setViewSetting(key, value) {
    this.state[key] = Boolean(value);
    this.emit({ kind: "settings" });
    try {
      await this.updateSettings({ [key]: Boolean(value) });
    } catch (err) {
      this.state[key] = !value;
      this.emit({ kind: "settings" });
      throw err;
    }
  }

  async setPatterns(patterns) {
    const data = await apiPut("/api/v1/patterns", { patterns });
    this.state.patterns = data.patterns || [];
    if (typeof data.revision === "number") this.state.revision = data.revision;
    this.emit({ kind: "patterns" });
    return this.state.patterns;
  }

  addPattern(text) {
    return this.setPatterns([...(this.state.patterns || []), text]);
  }

  updatePattern(index, text) {
    const patterns = [...(this.state.patterns || [])];
    if (index < 0 || index >= patterns.length) return Promise.resolve(patterns);
    patterns[index] = text;
    return this.setPatterns(patterns);
  }

  removePattern(index) {
    const patterns = [...(this.state.patterns || [])];
    if (index < 0 || index >= patterns.length) return Promise.resolve(patterns);
    patterns.splice(index, 1);
    return this.setPatterns(patterns);
  }

  async uploadImage(file) {
    return uploadImage(file, file.type);
  }

  findTodo(todoId) {
    if (!this.state) return null;
    return this.state.todos.find(todo => todo.id === todoId) || null;
  }

  locked(todo) {
    if (!todo) return false;
    if (todo.carried) return true;
    const doneDay = todo.doneDate || todo.dueDate;
    return Boolean(todo.done && doneDay && doneDay < this.state.today);
  }

  // The last day a todo shows on (see model.shown_until): a todo that can be completed stays the
  // same todo and also shows on every later day until it is completed (until today while it is
  // not); records, minute / hour repeats, days carried over by older versions and future todos
  // show on their date only.
  lastDay(todo) {
    if (!todo.dueDate) return "";
    const shortRepeat = todo.repeat && (todo.repeatUnit === "minute" || todo.repeatUnit === "hour");
    if (todo.achievable === false || todo.carried || shortRepeat) return todo.dueDate;
    const end = todo.done ? (todo.doneDate || todo.dueDate) : this.state.today;
    return end > todo.dueDate ? end : todo.dueDate;
  }

  showsOn(todo, dateIso) {
    return Boolean(todo.dueDate) && todo.dueDate <= dateIso && dateIso <= this.lastDay(todo);
  }

  dueDays() {
    const days = {};
    for (const todo of this.state.todos) {
      if (!todo.dueDate || todo.achievable === false) continue;
      const last = this.lastDay(todo);
      const day = new Date(todo.dueDate + "T00:00:00");
      for (let key = todo.dueDate; key <= last;) {
        days[key] = (key in days ? days[key] : true) && todo.done;
        day.setDate(day.getDate() + 1);
        key = day.getFullYear() + "-" + String(day.getMonth() + 1).padStart(2, "0") + "-"
          + String(day.getDate()).padStart(2, "0");
      }
    }
    return days;
  }

  dayCounts(dateIso) {
    let total = 0;
    let done = 0;
    for (const todo of this.state.todos) {
      if (todo.achievable !== false && this.showsOn(todo, dateIso)) {
        total += 1;
        if (todo.done) done += 1;
      }
    }
    return { done, total };
  }

  dayTodos() {
    const date = this.state.selectedDate;
    return this.state.todos.filter(todo =>
      this.showsOn(todo, date) && (this.state.showCompleted || !todo.done));
  }
}

export const store = new Store();
