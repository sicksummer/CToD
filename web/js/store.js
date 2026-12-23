import {
  apiGet, apiPost, apiPut, apiPatch, apiDelete, apiLogin, apiLogout, uploadImage,
  setConnectionHandler, setSaveActivityHandler,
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

function patternChangeCount(before, after) {
  const a = Array.isArray(before) ? before : [];
  const b = Array.isArray(after) ? after : [];
  if (a.length === b.length && a.every((item, index) => item === b[index])) return 0;
  const counts = new Map();
  for (const item of a) counts.set(item, (counts.get(item) || 0) + 1);
  let removed = 0;
  for (const item of b) {
    const count = counts.get(item) || 0;
    if (count > 0) counts.set(item, count - 1);
  }
  for (const count of counts.values()) removed += count;
  const remaining = new Map();
  for (const item of b) remaining.set(item, (remaining.get(item) || 0) + 1);
  for (const item of a) {
    const count = remaining.get(item) || 0;
    if (count > 0) remaining.set(item, count - 1);
  }
  let added = 0;
  for (const count of remaining.values()) added += count;
  return Math.max(1, removed, added);
}

function amapCredentials(settings) {
  return {
    amapKey: String((settings && settings.amapKey) || ""),
    amapSecret: String((settings && settings.amapSecret) || ""),
  };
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
    this._manualSyncing = false;
    this.lastSyncResult = null;
    this.hasLocalChanges = false;
    this.saveStatus = "idle";
    this._pendingSaves = 0;
    this._saveStatusTimer = null;
    this._syncedOrder = null;
    this.conflicts = [];
    this._rowHashes = {};
    // Whether each row shows its notes is kept in this browser only (see setExpanded); it is not
    // saved on the server and not synced between devices.
    this._expanded = {};
    this._loadExpanded();
    this.listening = false;
    setConnectionHandler(connected => this._setConnection(connected ? "connected" : "disconnected"));
    setSaveActivityHandler(event => this._onSaveActivity(event));
  }

  _clearSaveStatusTimer() {
    if (this._saveStatusTimer) {
      clearTimeout(this._saveStatusTimer);
      this._saveStatusTimer = null;
    }
  }

  _setSaveStatus(status) {
    if (this.saveStatus === status) return;
    this.saveStatus = status;
    this.emit({ kind: "saveStatus" });
  }

  _onSaveActivity(event) {
    if (event === "start") {
      this._pendingSaves += 1;
      this._clearSaveStatusTimer();
      this._setSaveStatus("saving");
      return;
    }
    this._pendingSaves = Math.max(0, this._pendingSaves - 1);
    if (event === "error") {
      this._clearSaveStatusTimer();
      this._setSaveStatus("error");
      this._saveStatusTimer = setTimeout(() => {
        this._saveStatusTimer = null;
        if (this._pendingSaves === 0 && this.saveStatus === "error") this._setSaveStatus("idle");
      }, 4000);
      return;
    }
    if (this._pendingSaves > 0) {
      this._setSaveStatus("saving");
      return;
    }
    this._clearSaveStatusTimer();
    this._setSaveStatus("saved");
    this._saveStatusTimer = setTimeout(() => {
      this._saveStatusTimer = null;
      if (this._pendingSaves === 0 && this.saveStatus === "saved") this._setSaveStatus("idle");
    }, 2500);
  }

  _resetSaveStatus() {
    this._clearSaveStatusTimer();
    this._pendingSaves = 0;
    this.saveStatus = "idle";
  }

  // Saves the detail page's pending edit while the page is being unloaded (keepalive fetch);
  // tracked like the normal auto-saves so the status beside Sync reflects it while possible.
  saveTodoOnPageHide(todoId, payload) {
    const url = todoId >= 0 ? `/api/v1/todos/${todoId}` : "/api/v1/todos";
    const existing = todoId >= 0 ? this.findTodo(todoId) : null;
    this._onSaveActivity("start");
    try {
      fetch(url, {
        method: todoId >= 0 ? "PUT" : "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Requested-With": "CToD",
          ...this._baseHeaders(existing),
        },
        body: JSON.stringify(payload),
        credentials: "same-origin",
        keepalive: true,
      }).then(response => {
        this._onSaveActivity(response.ok ? "success" : "error");
      }, () => {
        this._onSaveActivity("error");
      });
    } catch {
      this._onSaveActivity("error");
    }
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
    this._rowHashes = {};
    this._rememberHashes(data.todos || []);
    this._rememberHashes(data.trash || []);
    this.conflicts = this._loadStoredConflicts();
    for (const conflict of this.conflicts) {
      const server = (data.todos || []).find(todo =>
        this._expandedKey(todo) === conflict.uuid) || null;
      conflict.server = server;
      conflict.serverHash = server && server.hash ? server.hash : "";
    }
    if (this.conflicts.length) this._persistConflicts();
    this._applyConflictsToState();
    this._applyExpanded();
    this.hasLocalChanges = this.conflicts.length > 0;
    this._syncedOrder = (data.todos || []).map(todo => todo.id);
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
    this.state = null;
    this.clockBase = null;
    this._syncedOrder = null;
    this.conflicts = [];
    this._rowHashes = {};
    this._resetSaveStatus();
  }

  _syncTodoSignature(todo) {
    const copy = { ...todo };
    delete copy.expanded;
    delete copy.sortIndex;
    return JSON.stringify(copy);
  }

  _orderChanged(oldOrder, newOrder) {
    const oldSet = new Set(oldOrder);
    const newSet = new Set(newOrder);
    if (oldOrder.filter(id => newSet.has(id)).join(",") !== newOrder.filter(id => oldSet.has(id)).join(",")) {
      return true;
    }
    let seenExisting = false;
    for (let i = newOrder.length - 1; i >= 0; i--) {
      if (oldSet.has(newOrder[i])) seenExisting = true;
      else if (seenExisting) return true;
    }
    return false;
  }

  _syncSummary(oldTodos, newTodos, syncedOrder, options = {}) {
    const oldTrash = options.oldTrash || [];
    const newTrash = options.newTrash || [];
    const oldPatterns = options.oldPatterns || [];
    const newPatterns = options.newPatterns || [];
    const oldAmap = amapCredentials(options.oldAmap);
    const newAmap = amapCredentials(options.newAmap);
    const oldByUuid = new Map(oldTodos.map(todo => [this._expandedKey(todo), todo]));
    const newByUuid = new Map(newTodos.map(todo => [this._expandedKey(todo), todo]));
    const oldTrashByUuid = new Map(oldTrash.map(todo => [this._expandedKey(todo), todo]));
    const newTrashByUuid = new Map(newTrash.map(todo => [this._expandedKey(todo), todo]));
    let newFromServer = 0;
    let updatedFromServer = 0;
    let deletedServerToLocal = 0;
    let trashFromServer = 0;
    const trashUuids = new Set([...oldTrashByUuid.keys(), ...newTrashByUuid.keys()]);
    for (const uuid of trashUuids) {
      const before = oldTrashByUuid.get(uuid);
      const after = newTrashByUuid.get(uuid);
      if (before && after) {
        if (this._syncTodoSignature(before) !== this._syncTodoSignature(after)) trashFromServer += 1;
      } else {
        trashFromServer += 1;
      }
    }
    for (const [uuid, todo] of newByUuid) {
      const previous = oldByUuid.get(uuid);
      if (!previous) {
        if (oldTrashByUuid.has(uuid)) continue;
        newFromServer += 1;
      } else if (this._syncTodoSignature(previous) !== this._syncTodoSignature(todo)) {
        updatedFromServer += 1;
      }
    }
    for (const uuid of oldByUuid.keys()) {
      if (!newByUuid.has(uuid)) {
        if (newTrashByUuid.has(uuid)) continue;
        deletedServerToLocal += 1;
      }
    }
    const patternsFromServer = patternChangeCount(oldPatterns, newPatterns);
    const amapFromServer = oldAmap.amapKey !== newAmap.amapKey
      || oldAmap.amapSecret !== newAmap.amapSecret ? 1 : 0;
    const baselineOrder = Array.isArray(syncedOrder)
      ? syncedOrder
      : oldTodos.map(todo => todo.id);
    return {
      newFromServer, newToServer: 0, updatedFromServer, updatedToServer: 0,
      deletedLocalToServer: 0, deletedServerToLocal, conflicts: 0,
      orderChanged: this._orderChanged(baselineOrder, newTodos.map(todo => todo.id)),
      trashToServer: 0, trashFromServer,
      patternsToServer: 0, patternsFromServer,
      amapToServer: 0, amapFromServer,
    };
  }

  async refresh() {
    if (!this.state) return;
    if (this.refreshing) return this.refreshing;
    this.refreshing = (async () => {
      const oldTodos = (this.state.todos || []).map(todo => ({ ...todo }));
      const oldTrash = (this.state.trash || []).map(todo => ({ ...todo }));
      const oldPatterns = Array.isArray(this.state.patterns) ? [...this.state.patterns] : [];
      const oldAmap = amapCredentials(this.state.settings);
      const syncedOrder = this._syncedOrder;
      const [todosData, trashData, patternsData, settingsData] = await Promise.all([
        apiGet("/api/v1/todos"),
        apiGet("/api/v1/trash"),
        apiGet("/api/v1/patterns"),
        apiGet("/api/v1/settings"),
      ]);
      if (!this.state) return;
      const fetchedTodos = todosData.todos || [];
      const fetchedTrash = trashData.trash || [];
      const fetchedPatterns = patternsData && Array.isArray(patternsData.patterns)
        ? patternsData.patterns
        : oldPatterns;
      const fetchedSettings = settingsData && settingsData.settings ? settingsData.settings : null;
      const newAmap = fetchedSettings ? amapCredentials(fetchedSettings) : oldAmap;
      this.state.todos = fetchedTodos;
      this.state.revision = todosData.revision;
      this._rowHashes = {};
      this._rememberHashes(fetchedTodos);
      this._rememberHashes(fetchedTrash);
      for (const conflict of this.conflicts) {
        const server = fetchedTodos.find(todo =>
          this._expandedKey(todo) === conflict.uuid) || null;
        conflict.server = server;
        conflict.serverHash = server && server.hash ? server.hash : "";
      }
      if (this.conflicts.length) this._persistConflicts();
      this._applyConflictsToState();
      this._applyExpanded();
      this.state.trash = fetchedTrash;
      this.state.patterns = fetchedPatterns;
      if (fetchedSettings) {
        this.state.settings = {
          ...(this.state.settings || {}),
          amapKey: newAmap.amapKey,
          amapSecret: newAmap.amapSecret,
        };
      }
      if (settingsData && typeof settingsData.amapEnabled === "boolean") {
        this.state.amapEnabled = settingsData.amapEnabled;
      } else if (typeof todosData.amapEnabled === "boolean") {
        this.state.amapEnabled = todosData.amapEnabled;
      }
      if (todosData.today) this.state.today = todosData.today;
      this.syncClock(todosData.serverNow, todosData.today);
      this.lastSyncResult = this._syncSummary(oldTodos, this.state.todos, syncedOrder, {
        oldTrash, newTrash: fetchedTrash,
        oldPatterns, newPatterns: fetchedPatterns,
        oldAmap, newAmap,
      });
      this._syncedOrder = fetchedTodos.map(todo => todo.id);
      this.hasLocalChanges = this.conflicts.length > 0;
      this.emit({ kind: "refresh" });
    })().finally(() => { this.refreshing = null; });
    return this.refreshing;
  }

  async refreshNow() {
    if (!this.state) return false;
    if (this._refreshingNow) return this._refreshingNow;
    const started = Date.now();
    this.lastSyncResult = null;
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
    // Data comes from the last bootstrap / manual Sync; opening the detail page does not hit
    // the server.
    return this.findTodo(todoId);
  }

  _applyExpandedTodo(todo) {
    const saved = this._expanded[this._expandedKey(todo)];
    todo.expanded = typeof saved === "boolean" ? saved : Boolean(todo.hasNotes);
  }

  _sortTodos() {
    this.state.todos.sort((a, b) =>
      (Number(a.sortIndex) || 0) - (Number(b.sortIndex) || 0)
      || (Number(a.id) || 0) - (Number(b.id) || 0));
  }

  // Applies a mutation's own response locally; no server data is re-fetched (only clicking
  // Sync fetches the account again).
  _upsertTodo(todo) {
    if (!todo) return;
    const list = this.state.todos || (this.state.todos = []);
    const index = list.findIndex(item => item.id === todo.id);
    if (index >= 0) list[index] = todo;
    else list.push(todo);
    this._applyExpandedTodo(todo);
    this._sortTodos();
  }

  _commitTodos(data) {
    if (data && typeof data.revision === "number") this.state.revision = data.revision;
    this.hasLocalChanges = this.conflicts.length > 0;
    this.emit({ kind: "todos" });
  }

  _rememberHashes(todos) {
    for (const todo of todos || []) {
      if (todo && typeof todo.hash === "string" && todo.hash) {
        this._rowHashes[this._expandedKey(todo)] = todo.hash;
      }
    }
  }

  _baseHeaders(todo) {
    if (!todo) return {};
    const hash = this._rowHashes[this._expandedKey(todo)];
    return hash ? { "X-Base-Hash": hash } : {};
  }

  _conflictStorageKey() {
    const user = this.state && this.state.user;
    const name = user && typeof user === "object"
      ? (user.username || user.id || "")
      : (user || "");
    return "ctod.conflicts." + String(name || "default");
  }

  _loadStoredConflicts() {
    try {
      const saved = JSON.parse(localStorage.getItem(this._conflictStorageKey()) || "[]");
      if (!Array.isArray(saved)) return [];
      return saved
        .filter(item => item && typeof item === "object" && item.uuid)
        .map(item => ({
          uuid: String(item.uuid),
          id: Number(item.id) || -1,
          action: item.action || "save",
          local: item.local || null,
          server: item.server || null,
          serverHash: String(item.serverHash || ""),
        }));
    } catch {
      return [];
    }
  }

  _persistConflicts() {
    try {
      localStorage.setItem(this._conflictStorageKey(), JSON.stringify(this.conflicts));
    } catch {
      // Storage unavailable: conflicts stay in memory for this page.
    }
  }

  findConflict(todoId) {
    const todo = this.findTodo(todoId);
    const uuid = todo ? this._expandedKey(todo) : "";
    return this.conflicts.find(item => item.uuid === uuid || item.id === todoId) || null;
  }

  _localRowAfterSave(existing, payload) {
    const row = { ...(existing || {}) };
    const fields = ["title", "notes", "notesFormat", "dueDate", "dueTime", "urgent",
      "repeat", "repeatUnit", "repeatEvery", "location", "images", "achievable"];
    for (const field of fields) {
      if (payload && payload[field] !== undefined) {
        row[field] = field === "images" ? [...(payload[field] || [])] : payload[field];
      }
    }
    row.plain = row.achievable === false;
    row.hasNotes = Boolean(row.notes);
    row.hasModified = true;
    if (payload && payload.repeatStart !== undefined
        && (row.repeatUnit === "minute" || row.repeatUnit === "hour") && payload.repeatStart) {
      row.repeatAt = payload.repeatStart;
    }
    return row;
  }

  _applyConflictRow(conflict) {
    const list = this.state.todos || (this.state.todos = []);
    const index = list.findIndex(todo =>
      this._expandedKey(todo) === conflict.uuid || (conflict.id >= 0 && todo.id === conflict.id));
    if (conflict.local) {
      const local = { ...conflict.local, conflict: true };
      if (index >= 0) list[index] = local;
      else list.push(local);
      this._applyExpandedTodo(local);
    } else if (conflict.server) {
      const serverRow = { ...conflict.server, conflict: true };
      if (index >= 0) list[index] = serverRow;
      else list.push(serverRow);
      this._applyExpandedTodo(serverRow);
    } else if (index >= 0) {
      list.splice(index, 1);
    }
    this._sortTodos();
  }

  _applyConflictsToState() {
    for (const todo of this.state.todos || []) todo.conflict = false;
    for (const conflict of this.conflicts) this._applyConflictRow(conflict);
  }

  _registerConflict({ uuid, id, action, local, server, serverHash, autoOpen = false }) {
    const next = {
      uuid: String(uuid),
      id: Number(id),
      action: action || "save",
      local: local ? { ...local } : null,
      server: server ? { ...server } : null,
      serverHash: String(serverHash || ""),
    };
    const existing = this.conflicts.find(item => item.uuid === next.uuid);
    if (existing) Object.assign(existing, next);
    else this.conflicts.push(next);
    const conflict = existing || next;
    if (conflict.server && conflict.server.hash) {
      this._rowHashes[conflict.uuid] = conflict.server.hash;
    } else if (conflict.serverHash) {
      this._rowHashes[conflict.uuid] = conflict.serverHash;
    }
    this._applyConflictRow(conflict);
    this._persistConflicts();
    this.hasLocalChanges = true;
    this.emit({ kind: "conflict", autoOpen: Boolean(autoOpen), todoId: conflict.id });
  }

  _updateConflictLocal(conflict, local, action) {
    if (action) conflict.action = action;
    conflict.local = local ? { ...local } : null;
    this._applyConflictRow(conflict);
    this._persistConflicts();
    this.hasLocalChanges = true;
    this.emit({ kind: "conflict", autoOpen: false, todoId: conflict.id });
  }

  _removeConflict(uuid) {
    const index = this.conflicts.findIndex(item => item.uuid === uuid);
    if (index < 0) return;
    this.conflicts.splice(index, 1);
    this._persistConflicts();
    const row = (this.state.todos || []).find(todo => this._expandedKey(todo) === uuid);
    if (row) row.conflict = false;
    this.hasLocalChanges = this.conflicts.length > 0;
  }

  _todoSavePayload(row) {
    const isShort = row.repeatUnit === "minute" || row.repeatUnit === "hour";
    return {
      title: row.title || "",
      notes: row.notes || "",
      notesFormat: row.notesFormat || "",
      dueDate: row.dueDate || "",
      dueTime: row.dueTime || "",
      urgent: Boolean(row.urgent),
      repeat: Boolean(row.repeat),
      repeatUnit: row.repeatUnit || "day",
      repeatEvery: Number(row.repeatEvery) || 1,
      repeatStart: row.repeat && isShort ? (row.repeatAt || "") : "",
      location: row.location || "",
      images: [...(row.images || [])],
      achievable: row.achievable !== false,
    };
  }

  async resolveConflict(uuid, resolution = {}) {
    const conflict = this.conflicts.find(item => item.uuid === uuid);
    if (!conflict) return false;
    const source = resolution.source || "";
    if (source === "server") {
      if (conflict.server) {
        this._rowHashes[uuid] = conflict.serverHash || conflict.server.hash || "";
        this._upsertTodo({ ...conflict.server, conflict: false });
      } else {
        this.state.todos = (this.state.todos || [])
          .filter(todo => this._expandedKey(todo) !== uuid);
      }
      this._removeConflict(uuid);
      this.emit({ kind: "todos" });
      return true;
    }
    const headers = conflict.serverHash ? { "X-Base-Hash": conflict.serverHash } : {};
    try {
      if (resolution.delete) {
        if (conflict.server) {
          await apiDelete(`/api/v1/todos/${conflict.id}`, headers);
        }
        this.state.todos = (this.state.todos || [])
          .filter(todo => this._expandedKey(todo) !== uuid);
        this._removeConflict(uuid);
        this.emit({ kind: "todos" });
        return true;
      }
      if (conflict.action === "done" && (source === "local" || source === "merged")) {
        const local = conflict.local || conflict.server;
        const data = await apiPost(`/api/v1/todos/${conflict.id}/done`,
          { done: Boolean(local && local.done) }, headers);
        if (data && data.todo) {
          this._rememberHashes([data.todo]);
          this._upsertTodo({ ...data.todo, conflict: false });
        }
        this._removeConflict(uuid);
        this.emit({ kind: "todos" });
        return true;
      }
      const base = source === "merged"
        ? { ...(conflict.local || conflict.server || {}) }
        : { ...(conflict.local || {}) };
      if (!base || base.id === undefined) return false;
      if (source === "merged") {
        base.title = String(resolution.title || "");
        base.notes = String(resolution.notes || "");
        base.hasNotes = Boolean(base.notes);
        if (resolution.dueDate !== undefined) base.dueDate = String(resolution.dueDate || "");
        if (resolution.dueTime !== undefined) base.dueTime = String(resolution.dueTime || "");
      }
      let data;
      if (!conflict.server) {
        data = await apiPost("/api/v1/todos", this._todoSavePayload({ ...base, id: -1 }));
      } else {
        data = await apiPut(`/api/v1/todos/${conflict.id}`,
          this._todoSavePayload(base), headers);
      }
      if (data && data.todo) {
        this.state.todos = (this.state.todos || []).filter(todo =>
          this._expandedKey(todo) !== uuid && todo.id !== data.todo.id);
        this._rememberHashes([data.todo]);
        this._upsertTodo({ ...data.todo, conflict: false });
      }
      this._removeConflict(uuid);
      this.emit({ kind: "todos" });
      return true;
    } catch (err) {
      if (err && err.status === 409 && err.code === "conflict" && err.data) {
        conflict.server = err.data.server || null;
        conflict.serverHash = String(err.data.serverHash || "");
        if (conflict.server && conflict.server.hash) {
          this._rowHashes[uuid] = conflict.server.hash;
        }
        this._persistConflicts();
        this.emit({ kind: "conflict", autoOpen: false, todoId: conflict.id });
      }
      throw err;
    }
  }

  async saveTodo(todoId, payload) {
    const existing = todoId >= 0 ? this.findTodo(todoId) : null;
    if (existing) {
      const conflict = this.findConflict(todoId);
      if (conflict) {
        this._updateConflictLocal(conflict, this._localRowAfterSave(existing, payload), "save");
        return todoId;
      }
    }
    let data;
    try {
      data = todoId >= 0
        ? await apiPut(`/api/v1/todos/${todoId}`, payload, this._baseHeaders(existing))
        : await apiPost("/api/v1/todos", payload);
    } catch (err) {
      if (todoId >= 0 && err && err.status === 409 && err.code === "conflict" && existing) {
        const local = this._localRowAfterSave(existing, payload);
        this._registerConflict({
          uuid: existing.uuid || String(existing.id),
          id: todoId,
          action: "save",
          local,
          server: err.data && err.data.server ? err.data.server : null,
          serverHash: err.data && err.data.serverHash ? err.data.serverHash : "",
          autoOpen: true,
        });
        return todoId;
      }
      throw err;
    }
    if (data && data.todo) {
      this._rememberHashes([data.todo]);
      this._upsertTodo(data.todo);
    }
    this._commitTodos(data);
    return data.id;
  }

  async setDone(todoId, done) {
    const existing = this.findTodo(todoId);
    if (existing) {
      const conflict = this.findConflict(todoId);
      if (conflict) {
        this._updateConflictLocal(conflict, {
          ...existing, done: Boolean(done), hasModified: true,
        }, "done");
        return;
      }
    }
    let data;
    try {
      data = await apiPost(`/api/v1/todos/${todoId}/done`, { done }, this._baseHeaders(existing));
    } catch (err) {
      if (err && err.status === 409 && err.code === "conflict" && existing) {
        this._registerConflict({
          uuid: existing.uuid || String(existing.id),
          id: todoId,
          action: "done",
          local: { ...existing, done: Boolean(done), hasModified: true },
          server: err.data && err.data.server ? err.data.server : null,
          serverHash: err.data && err.data.serverHash ? err.data.serverHash : "",
          autoOpen: true,
        });
        return;
      }
      throw err;
    }
    if (data && data.todo) {
      this._rememberHashes([data.todo]);
      this._upsertTodo(data.todo);
    }
    this._commitTodos(data);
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
    const data = await apiPost("/api/v1/todos/move", { id: todoId, toId });
    if (data && Array.isArray(data.order)) {
      const byId = new Map((this.state.todos || []).map(todo => [todo.id, todo]));
      const ordered = [];
      data.order.forEach((id, index) => {
        const todo = byId.get(id);
        if (!todo) return;
        todo.sortIndex = index + 1;
        ordered.push(todo);
        byId.delete(id);
      });
      for (const todo of byId.values()) ordered.push(todo);
      this.state.todos = ordered;
    }
    this._commitTodos(data);
  }

  async copyTodo(todoId, day) {
    const data = await apiPost(`/api/v1/todos/${todoId}/copy`, { day });
    if (data && data.todo) {
      this._rememberHashes([data.todo]);
      this._upsertTodo(data.todo);
    }
    this._commitTodos(data);
    return data.id;
  }

  async deleteTodo(todoId) {
    const existing = this.findTodo(todoId);
    if (existing) {
      const conflict = this.findConflict(todoId);
      if (conflict) {
        this._updateConflictLocal(conflict, null, "delete");
        return;
      }
    }
    let data;
    try {
      data = await apiDelete(`/api/v1/todos/${todoId}`, this._baseHeaders(existing));
    } catch (err) {
      if (err && err.status === 409 && err.code === "conflict") {
        const server = err.data && err.data.server ? err.data.server : null;
        const serverHash = err.data && err.data.serverHash ? err.data.serverHash : "";
        if (!server && !serverHash) {
          // Already deleted on the server: the local delete matches it.
          this.state.todos = (this.state.todos || []).filter(todo => todo.id !== todoId);
          this._commitTodos({ revision: this.state.revision });
          return;
        }
        this._registerConflict({
          uuid: (existing && existing.uuid) || (server && server.uuid) || String(todoId),
          id: todoId,
          action: "delete",
          local: null,
          server: server || existing || null,
          serverHash,
          autoOpen: true,
        });
        return;
      }
      throw err;
    }
    this.state.todos = (this.state.todos || []).filter(todo => todo.id !== todoId);
    if (data && data.todo) {
      this._rememberHashes([data.todo]);
      const trash = (this.state.trash || []).filter(todo => todo.id !== todoId);
      trash.unshift(data.todo);
      this.state.trash = trash;
    }
    this._commitTodos(data);
  }

  async restoreTodo(todoId, toToday) {
    const data = await apiPost(`/api/v1/trash/${todoId}/restore`, { toToday });
    this.state.trash = (this.state.trash || []).filter(todo => todo.id !== todoId);
    if (data && data.todo) {
      this._rememberHashes([data.todo]);
      this._upsertTodo(data.todo);
    }
    this._commitTodos(data);
  }

  async emptyTrash() {
    const data = await apiPost("/api/v1/trash/empty", {});
    this.state.trash = [];
    this._commitTodos(data);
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
