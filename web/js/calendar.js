import {
  h, clear, isoFromDate, parseIsoDate, formatMonthYear, weekdayShortNames, firstDayOfWeek,
} from "./util.js";
import { t } from "./i18n.js";
import { lunarService } from "./lunar.js";

const WEEK_GAP = 4;
const SIDE_MARGIN = 8;

export class Calendar {
  constructor(container, options = {}) {
    this.container = container;
    this.options = {
      selectedDate: options.selectedDate || "",
      today: options.today || "",
      markers: options.markers === undefined ? null : options.markers,
      minimumDay: options.minimumDay || "",
      lunar: Boolean(options.lunar),
      responsive: options.responsive !== false,
      heightBudget: options.heightBudget || 0,
      weekStart: options.weekStart === undefined ? firstDayOfWeek() : options.weekStart,
      onPick: options.onPick || (() => {}),
      onHold: options.onHold || (() => {}),
      className: options.className || "",
    };
    this.viewYear = 0;
    this.viewMonth = 0;
    this._lastSelected = "";
    this._destroyed = false;
    this._lunarLoading = false;
    this._pointer = null;
    this._wheelAccum = 0;
    this._wheelLock = 0;
    this._build();
    this._syncViewToSelected();
    this._observeResize();
    this.render();
  }

  _build() {
    const classes = ["calendar", this.options.responsive ? "responsive" : "fixed"];
    if (this.options.lunar) classes.push("has-lunar");
    if (this.options.markers) classes.push("has-markers");
    if (this.options.className) classes.push(this.options.className);
    const root = h("div", { class: classes.join(" ") });
    this.root = root;
    this.monthLabel = h("div", { class: "cal-month" });
    this.todayButton = h("button", { type: "button", class: "cal-today", text: t("Today") });
    this.prevButton = h("button", { type: "button", class: "cal-arrow", text: "‹", "aria-label": "Previous month" });
    this.nextButton = h("button", { type: "button", class: "cal-arrow", text: "›", "aria-label": "Next month" });
    this.todayButton.addEventListener("click", () => this.goToday());
    this.prevButton.addEventListener("click", () => this.slideMonth(-1));
    this.nextButton.addEventListener("click", () => this.slideMonth(1));
    const headerInner = h("div", { class: "cal-header-inner" },
      this.monthLabel, this.todayButton, this.prevButton, this.nextButton);
    this.header = h("div", { class: "cal-header" }, headerInner);
    this.weekdays = h("div", { class: "cal-weekdays" });
    this.grid = h("div", { class: "cal-grid" });
    root.appendChild(this.header);
    root.appendChild(this.weekdays);
    root.appendChild(this.grid);
    clear(this.container);
    this.container.appendChild(root);
    this._attachPointer();
  }

  _observeResize() {
    this._onResize = () => {
      if (this._destroyed) return;
      this._applySize();
    };
    if (typeof ResizeObserver !== "undefined") {
      this._resizeObserver = new ResizeObserver(this._onResize);
      this._resizeObserver.observe(this.container);
    } else {
      window.addEventListener("resize", this._onResize);
    }
  }

  _attachPointer() {
    const grid = this.grid;
    grid.addEventListener("pointerdown", event => {
      if (event.pointerType === "mouse" && event.button !== 0) return;
      const cell = event.target.closest ? event.target.closest(".cal-cell") : null;
      const date = cell ? cell.dataset.date : "";
      const allowed = cell ? !cell.classList.contains("disabled") : false;
      const state = {
        id: event.pointerId, x: event.clientX, y: event.clientY, date, allowed,
        moved: false, swiping: false, longPressed: false, timer: null, lastX: event.clientX,
      };
      state.timer = setTimeout(() => {
        if (this._pointer !== state || state.moved || state.swiping) return;
        state.longPressed = true;
        if (state.allowed && state.date) this.options.onHold(state.date);
      }, 500);
      this._pointer = state;
      try { grid.setPointerCapture(event.pointerId); } catch { /* ignore */ }
    });
    grid.addEventListener("pointermove", event => {
      const state = this._pointer;
      if (!state || state.id !== event.pointerId) return;
      const dx = event.clientX - state.x;
      const dy = event.clientY - state.y;
      state.lastX = event.clientX;
      if (!state.moved && Math.hypot(dx, dy) > 10) {
        state.moved = true;
        clearTimeout(state.timer);
      }
      if (!state.moved) return;
      if (!state.swiping && Math.abs(dx) > Math.abs(dy) && Math.abs(dx) > 10) {
        state.swiping = true;
        grid.style.transition = "none";
      }
      if (state.swiping) {
        grid.style.transform = `translateX(${dx}px)`;
        grid.style.opacity = String(1 - Math.min(Math.abs(dx) / 300, 0.5));
      }
    });
    const finish = event => {
      const state = this._pointer;
      if (!state || state.id !== event.pointerId) return;
      clearTimeout(state.timer);
      this._pointer = null;
      try { grid.releasePointerCapture(event.pointerId); } catch { /* ignore */ }
      if (state.swiping) {
        const dx = event.clientX - state.x;
        if (dx <= -40) {
          this.slideMonth(1);
        } else if (dx >= 40) {
          this.slideMonth(-1);
        } else {
          grid.style.transition = "transform 180ms cubic-bezier(.215,.61,.355,1), opacity 180ms";
          grid.style.transform = "translateX(0)";
          grid.style.opacity = "1";
        }
      } else if (event.type === "pointerup" && !state.moved && !state.longPressed && state.allowed && state.date) {
        this.options.onPick(state.date);
      }
    };
    grid.addEventListener("pointerup", finish);
    grid.addEventListener("pointercancel", event => {
      const state = this._pointer;
      if (!state || state.id !== event.pointerId) return;
      clearTimeout(state.timer);
      this._pointer = null;
      grid.style.transition = "transform 180ms cubic-bezier(.215,.61,.355,1), opacity 180ms";
      grid.style.transform = "translateX(0)";
      grid.style.opacity = "1";
    });
    grid.addEventListener("wheel", event => {
      if (Math.abs(event.deltaX) <= Math.abs(event.deltaY)) return;
      const now = Date.now();
      if (now < this._wheelLock) return;
      event.preventDefault();
      this._wheelAccum += event.deltaX;
      if (this._wheelAccum <= -40) {
        this._wheelAccum = 0;
        this._wheelLock = now + 300;
        this.slideMonth(1);
      } else if (this._wheelAccum >= 40) {
        this._wheelAccum = 0;
        this._wheelLock = now + 300;
        this.slideMonth(-1);
      }
    }, { passive: false });
  }

  _syncViewToSelected() {
    const iso = this.options.selectedDate || this.options.today;
    if (!iso) {
      const now = new Date();
      this.viewYear = now.getFullYear();
      this.viewMonth = now.getMonth();
      return;
    }
    const date = parseIsoDate(iso);
    this.viewYear = date.getFullYear();
    this.viewMonth = date.getMonth();
    this._lastSelected = iso;
  }

  setData(partial) {
    Object.assign(this.options, partial);
    if (this.options.selectedDate && this.options.selectedDate !== this._lastSelected) {
      this._syncViewToSelected();
    }
    this.render();
  }

  setHeightBudget(value) {
    this.options.heightBudget = value;
    this._applySize();
  }

  _applySize() {
    const root = this.root;
    if (!root || this._destroyed) return;
    const responsive = this.options.responsive;
    const lunar = this.options.lunar;
    const markers = Boolean(this.options.markers);
    const rowExtra = (lunar ? 8 : 0) + (markers ? 6 : 0);
    const circleRatio = lunar ? 1.1 : 0.9;
    const width = this.container.clientWidth || (this.container.getBoundingClientRect && this.container.getBoundingClientRect().width) || 360;
    let cellWidth = 38;
    let cellSize = 38;
    if (responsive) {
      const widthSize = (width - 2 * SIDE_MARGIN) / 7;
      cellWidth = Math.max(34, Math.min(64, widthSize));
      // Height budget keeps the rows from pushing the tasks off screen, but the columns still
      // fill the available width instead of leaving blank space on the right.
      let size = widthSize;
      const budget = typeof this.options.heightBudget === "function"
        ? this.options.heightBudget() : this.options.heightBudget;
      if (budget > 0) {
        const headerHeight = 44 + 18 + 2 * 4;
        const room = (budget - headerHeight - 5 * WEEK_GAP) / 6;
        size = Math.min(size, markers ? (room - 4) / (circleRatio + 0.21) : room - rowExtra);
      }
      cellSize = Math.max(34, Math.min(64, size));
    }
    const circleSize = cellSize * circleRatio;
    const markerSize = Math.max(6, Math.round(cellSize * 0.16));
    const markerGap = Math.round(cellSize * 0.05);
    const cellHeight = markers
      ? Math.max(cellSize + rowExtra, Math.ceil(1 + circleSize + markerGap + markerSize + 2))
      : cellSize + rowExtra;
    const blockWidth = 7 * cellWidth + 2 * SIDE_MARGIN;
    const headerWidth = responsive
      ? Math.min(width - 8, Math.max(blockWidth, 340))
      : blockWidth;
    root.style.setProperty("--cell-size", cellSize.toFixed(2) + "px");
    root.style.setProperty("--cell-height", cellHeight.toFixed(2) + "px");
    root.style.setProperty("--circle-size", circleSize.toFixed(2) + "px");
    // With lunar dates the number sits near the top of the circle (like the app), so the date
    // number and the lunar text both stay inside the selected blue background.
    root.style.setProperty("--day-height", (lunar ? Math.round(cellSize * 0.60) : cellSize).toFixed(2) + "px");
    root.style.setProperty("--day-font", Math.round(cellSize * 0.42) + "px");
    root.style.setProperty("--lunar-font", Math.max(8, Math.round(cellSize * 0.26)) + "px");
    root.style.setProperty("--week-font", Math.max(11, Math.round(cellSize * 0.31)) + "px");
    root.style.setProperty("--month-font", Math.max(15, Math.round(cellSize * 0.45)) + "px");
    root.style.setProperty("--marker-size", markerSize + "px");
    root.style.setProperty("--marker-gap", markerGap + "px");
    root.style.setProperty("--block-width", blockWidth.toFixed(2) + "px");
    root.style.setProperty("--header-width", headerWidth.toFixed(2) + "px");
  }

  render() {
    if (this._destroyed) return;
    this._applySize();
    this.monthLabel.textContent = formatMonthYear(this.viewYear, this.viewMonth);
    const today = this.options.today || "";
    const selected = this.options.selectedDate || "";
    const todayDate = today ? parseIsoDate(today) : null;
    const todayDisabled = today && this.viewYear === todayDate.getFullYear()
      && this.viewMonth === todayDate.getMonth() && selected === today;
    this.todayButton.disabled = Boolean(todayDisabled);
    this.todayButton.textContent = t("Today");

    const names = weekdayShortNames();
    const weekStart = this.options.weekStart;
    clear(this.weekdays);
    for (let i = 0; i < 7; i++) {
      this.weekdays.appendChild(h("div", { class: "cal-weekday", text: names[(weekStart + i) % 7] }));
    }

    const first = new Date(this.viewYear, this.viewMonth, 1);
    const offset = (first.getDay() - weekStart + 7) % 7;
    const gridStart = new Date(this.viewYear, this.viewMonth, 1 - offset);
    const startIso = isoFromDate(gridStart);
    const endDate = new Date(gridStart.getFullYear(), gridStart.getMonth(), gridStart.getDate() + 41);
    const endIso = isoFromDate(endDate);
    if (this.options.lunar) {
      let missing = false;
      for (let i = 0; i < 42; i++) {
        const d = new Date(gridStart.getFullYear(), gridStart.getMonth(), gridStart.getDate() + i);
        if (!lunarService.cache.has(isoFromDate(d))) { missing = true; break; }
      }
      if (missing && !this._lunarLoading) {
        this._lunarLoading = true;
        lunarService.loadRange(startIso, endIso).then(() => {
          this._lunarLoading = false;
          if (!this._destroyed) this.render();
        });
      }
    }

    const markers = this.options.markers;
    const minimumDay = this.options.minimumDay || "";
    clear(this.grid);
    for (let week = 0; week < 6; week++) {
      const weekRow = h("div", { class: "cal-week" });
      for (let dayIndex = 0; dayIndex < 7; dayIndex++) {
        const d = new Date(gridStart.getFullYear(), gridStart.getMonth(), gridStart.getDate() + week * 7 + dayIndex);
        const key = isoFromDate(d);
        const inMonth = d.getMonth() === this.viewMonth && d.getFullYear() === this.viewYear;
        const isSelected = key === selected;
        const isToday = key === today;
        const allowed = !minimumDay || key >= minimumDay;
        const lunar = this.options.lunar ? lunarService.get(key) : null;
        const marker = markers ? markers[key] : undefined;
        const classes = ["cal-cell"];
        if (isSelected) classes.push("selected");
        if (isToday) classes.push("today");
        if (!inMonth) classes.push("outside");
        if (!allowed) classes.push("disabled");
        const cell = h("div", { class: classes.join(" "), dataset: { date: key } });
        const circle = h("div", { class: "cal-day-circle" });
        const number = h("div", { class: "cal-day-number", text: String(d.getDate()) });
        cell.appendChild(circle);
        cell.appendChild(number);
        if (lunar && lunar.text) {
          const lunarEl = h("div", {
            class: "cal-lunar" + (lunar.kind ? " " + lunar.kind : ""),
            text: lunar.text,
          });
          cell.appendChild(lunarEl);
        }
        if (marker !== undefined) {
          cell.appendChild(h("div", {
            class: "cal-marker" + (marker ? " done" : " pending"),
          }));
        }
        weekRow.appendChild(cell);
      }
      this.grid.appendChild(weekRow);
    }
    this.grid.style.transform = "translateX(0)";
    this.grid.style.opacity = "1";
  }

  _animateIn(delta) {
    const grid = this.grid;
    grid.style.transition = "none";
    grid.style.transform = `translateX(${delta > 0 ? 60 : -60}px)`;
    grid.style.opacity = "0.5";
    requestAnimationFrame(() => {
      if (this._destroyed) return;
      grid.style.transition = "transform 180ms cubic-bezier(.215,.61,.355,1), opacity 180ms";
      grid.style.transform = "translateX(0)";
      grid.style.opacity = "1";
    });
  }

  slideMonth(delta) {
    const d = new Date(this.viewYear, this.viewMonth + delta, 1);
    this.viewYear = d.getFullYear();
    this.viewMonth = d.getMonth();
    this.render();
    this._animateIn(delta);
  }

  goToday() {
    const today = this.options.today;
    if (!today) return;
    const date = parseIsoDate(today);
    const delta = (date.getFullYear() - this.viewYear) * 12 + date.getMonth() - this.viewMonth;
    if (delta !== 0) this.slideMonth(delta);
    this.options.onPick(today);
  }

  destroy() {
    this._destroyed = true;
    if (this._resizeObserver) this._resizeObserver.disconnect();
    else window.removeEventListener("resize", this._onResize);
    clear(this.container);
  }
}
