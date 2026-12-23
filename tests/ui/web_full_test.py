"""Full browser UI test for the CToD web app (real Edge/Chrome over CDP, temporary data).

Usage: python tests/ui/web_full_test.py
Screenshots go to .pytest_cache/web_full_test/ (ignored by git). Exit code is 1 on any failure.
"""

import json
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from ctod.common.storage import TodoRepository
from ctod.platform.web.accounts import Accounts
from web_cdp import CDP

LINK = "\U0001F517"
BROWSER_LINKS = ["https://example.com", "www.example.org", "example.net",
                 "localhost:8080", "192.168.1.20:3000"]
PNG_B64 = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAF"
           "gwIAH0KF2QAAAABJRU5ErkJggg==")


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class WebUiTest:
    def __init__(self):
        self.checks = 0
        self.failures = []
        self.base = Path(tempfile.mkdtemp(prefix="ctod-web-ui-"))
        self.out = ROOT / ".pytest_cache" / "web_full_test"
        self.out.mkdir(parents=True, exist_ok=True)
        self.data_dir = self.base / "data"
        self.data_dir.mkdir()
        self.today = date.today()
        self.yesterday = self.today - timedelta(days=1)
        accounts = Accounts(self.data_dir)
        user = accounts.create_user("alice", "1")
        accounts.close()
        # The API marks a todo done on the current day, so seed a completed todo from an earlier
        # day directly to cover the locked-row behavior.
        self.user_id = int(user["id"])
        user_dir = self.data_dir / "users" / str(self.user_id)
        user_dir.mkdir(parents=True, exist_ok=True)
        repo = TodoRepository(str(user_dir / "todos.db"))
        locked = repo.add("Old Done", "old note", due_date=(self.today - timedelta(days=1)).isoformat())
        repo.set_done(locked.id, True, self.today - timedelta(days=1))
        repo.close()
        self.locked_id = locked.id
        self.port = free_port()
        self.server = subprocess.Popen(
            [sys.executable, str(ROOT / "web_server.py"), "--host", "127.0.0.1",
             "--port", str(self.port), "--data-dir", str(self.data_dir)],
            cwd=str(ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
        )
        self.cdp = None

    def wait_server(self):
        for _ in range(120):
            try:
                urllib.request.urlopen("http://127.0.0.1:%d/api/v1/i18n/en" % self.port,
                                       timeout=1).read()
                return True
            except Exception:
                time.sleep(0.1)
        return False

    def check(self, name, condition, detail=""):
        self.checks += 1
        if condition:
            print("PASS", name, flush=True)
        else:
            text = name + (": " + str(detail) if detail != "" else "")
            print("FAIL", text, flush=True)
            self.failures.append(text)

    def run_step(self, name, func):
        try:
            func()
        except Exception as exc:  # noqa: BLE001
            self.checks += 1
            text = name + ": " + repr(exc)
            print("FAIL", text, flush=True)
            import traceback
            traceback.print_exc()
            self.failures.append(text)
            self.screenshot("FAIL-" + name.replace(" ", "_").replace("/", "_"))

    def screenshot(self, name):
        try:
            self.cdp.screenshot(str(self.out / (name + ".png")))
        except Exception:
            pass

    def js(self, expression):
        return self.cdp.eval(expression)

    def wait(self, expression, timeout=10.0):
        return self.cdp.wait_for(expression, timeout=timeout)

    def click(self, selector):
        result = self.js("""(() => {
          const el = document.querySelector(%s);
          if (!el) return false;
          el.click();
          return true;
        })()""" % json.dumps(selector))
        if not result:
            raise RuntimeError("element not found: " + selector)
        time.sleep(0.15)

    def click_button(self, root_selector, text):
        result = self.js("""(() => {
          const root = document.querySelector(%s) || document;
          const button = [...root.querySelectorAll('button')].find(
            b => b.textContent.trim() === %s);
          if (!button) return false;
          button.click();
          return true;
        })()""" % (json.dumps(root_selector), json.dumps(text)))
        if not result:
            raise RuntimeError("button %r not found in %s" % (text, root_selector))
        time.sleep(0.2)

    def set_value(self, selector, value):
        result = self.js("""(() => {
          const el = document.querySelector(%s);
          if (!el) return false;
          el.value = %s;
          el.dispatchEvent(new Event('input', {bubbles: true}));
          el.dispatchEvent(new Event('change', {bubbles: true}));
          return true;
        })()""" % (json.dumps(selector), json.dumps(value)))
        if not result:
            raise RuntimeError("input not found: " + selector)
        time.sleep(0.15)

    def fetch_api(self, method, path, body=None):
        options = {
            "method": method,
            "headers": {"X-Requested-With": "CToD", "Content-Type": "application/json"},
        }
        if body is not None:
            options["body"] = json.dumps(body)
        return self.js("""(async () => {
          const response = await fetch(%s, %s);
          let data = null;
          try { data = await response.json(); } catch (err) {}
          return {status: response.status, data};
        })()""" % (json.dumps(path), json.dumps(options)))

    def install_helpers(self):
        self.js("""(() => {
          window.__opened = [];
          window.open = (url) => {
            window.__opened.push(String(url || ""));
            return { close() {}, location: { set href(value) { window.__opened.push(String(value)); } } };
          };
          window.__copied = [];
          try {
            Object.defineProperty(navigator, "clipboard", {
              configurable: true,
              value: {
                writeText: async (text) => { window.__copied.push(String(text)); },
                write: async () => { window.__copied.push("[image]"); },
              },
            });
          } catch (err) {}
          try {
            const originalExec = document.execCommand ? document.execCommand.bind(document) : null;
            document.execCommand = (command, ...args) => {
              if (command === "copy") {
                const el = document.activeElement;
                if (el && typeof el.value === "string" && el.value) window.__copied.push(el.value);
                return true;
              }
              return originalExec ? originalExec(command, ...args) : false;
            };
          } catch (err) {}
          window.__clickNotesLink = (todoId, text) => {
            const host = document.querySelector(
              '.row-wrap[data-todo-id="' + todoId + '"] .notes-view');
            if (!host) return false;
            const link = [...host.querySelectorAll('a.notes-link')].find(a => a.textContent === text);
            if (!link) return false;
            link.click();
            return true;
          };
          window.__idForTitle = (title) => {
            const rows = [...document.querySelectorAll('.row-wrap')];
            const row = rows.find(r => {
              const el = r.querySelector('.row-title');
              return el && el.textContent === title;
            });
            return row ? row.dataset.todoId : null;
          };
          window.__rowForTitle = (title) => {
            const rows = [...document.querySelectorAll('.row-wrap')];
            return rows.find(r => {
              const el = r.querySelector('.row-title');
              return el && el.textContent === title;
            }) || null;
          };
          window.__clickText = (selector, text) => {
            const el = [...document.querySelectorAll(selector)].find(
              e => e.textContent.trim() === text);
            if (!el) return false;
            el.click();
            return true;
          };
          window.__key = (key, ctrl) => {
            document.dispatchEvent(new KeyboardEvent('keydown', {
              key, ctrlKey: Boolean(ctrl), bubbles: true, cancelable: true,
            }));
          };
          return true;
        })()""")

    def login(self):
        self.wait("document.querySelector('input[name=username]') !== null")
        self.set_value("input[name=username]", "alice")
        self.set_value("input[name=password]", "1")
        self.click("form.login-card button[type=submit]")
        self.wait("document.querySelector('.calendar .cal-cell.selected') !== null")

    def seed(self):
        today = self.today.isoformat()
        seeds = [
            {"title": "Alpha", "notes": "alpha notes", "dueDate": today},
            {"title": "Beta", "dueDate": today},
            {"title": "Gamma", "dueDate": today},
            {"title": "Done Today", "dueDate": today},
            {"title": "Office", "location": "Main Street 1", "dueDate": today},
            {"title": "Record", "notes": "record note", "dueDate": today, "achievable": False},
            {"title": "Links", "notes": " ".join(BROWSER_LINKS), "dueDate": today},
        ]
        ids = {"Old Done": self.locked_id}
        for seed in seeds:
            response = self.fetch_api("POST", "/api/v1/todos", seed)
            assert response["status"] == 200, response
            ids[seed["title"]] = response["data"]["id"]
        assert self.fetch_api("POST", "/api/v1/todos/%d/done" % ids["Done Today"],
                              {"done": True})["status"] == 200
        self.ids = ids

    def reload_app(self):
        self.cdp.navigate(self.url)
        self.wait("document.querySelector('.main-root .topbar') !== null")
        self.install_helpers()
        time.sleep(0.5)

    def get_todo(self, todo_id):
        data = self.fetch_api("GET", "/api/v1/todos")["data"]["todos"]
        return next(todo for todo in data if todo["id"] == todo_id)

    def pick_date(self, day):
        iso = day.isoformat() if hasattr(day, "isoformat") else str(day)
        selected = self.js("""(() => {
          const cell = document.querySelector('.cal-cell[data-date="%s"]');
          if (!cell) return false;
          const rect = cell.getBoundingClientRect();
          const opts = {bubbles: true, cancelable: true, pointerId: 5, pointerType: 'mouse',
                        button: 0, clientX: rect.left + rect.width / 2,
                        clientY: rect.top + rect.height / 2};
          cell.dispatchEvent(new PointerEvent('pointerdown', opts));
          cell.dispatchEvent(new PointerEvent('pointerup', opts));
          return true;
        })()""" % iso)
        if not selected:
            raise RuntimeError("calendar cell not found: " + iso)
        time.sleep(0.35)

    def press_escape(self):
        params = {"key": "Escape", "code": "Escape", "windowsVirtualKeyCode": 27,
                  "nativeVirtualKeyCode": 27}
        self.cdp.send("Input.dispatchKeyEvent", dict(params, type="keyDown"))
        self.cdp.send("Input.dispatchKeyEvent", dict(params, type="keyUp"))
        time.sleep(0.15)

    def open_trash_from_menu(self):
        self.click("button.more-button")
        self.wait("document.querySelector('.popover') !== null")
        self.js("window.__clickText('.popover .popover-item', 'Trash'); 1")
        self.wait("document.querySelector('.trash-page') !== null")

    def run(self):
        try:
            if not self.wait_server():
                raise RuntimeError("web server did not start")
            self.url = "http://127.0.0.1:%d/" % self.port
            cdp_port = free_port()
            self.cdp = CDP(port=cdp_port, profile=str(self.base / "edge"), width=420, height=760)
            try:
                self.cdp.send("Emulation.setLocaleOverride", {"locale": "zh-CN"})
            except Exception:
                pass
            self.cdp.set_viewport(420, 760, mobile=True, scale=2)
            self.cdp.navigate(self.url)
            self.phase_login()
            self.seed()
            self.reload_app()
            self.phase_calendar_and_settings()
            self.phase_rows_and_notes()
            self.phase_links_and_media()
            self.phase_lists()
            self.phase_locked_copy_trash()
            self.phase_drag_shortcuts_and_layout()
            self.phase_removed_and_logout()
            logs = [line for line in self.cdp.logs() if "EXCEPTION" in line]
            self.check("no uncaught JavaScript exceptions", not logs, logs)
        finally:
            self.screenshot("final")
            if self.cdp is not None:
                self.cdp.close()
            self.server.terminate()
            try:
                self.server.wait(timeout=5)
            except Exception:
                self.server.kill()
            shutil.rmtree(self.base, ignore_errors=True)
        print("WEB FULL TEST: %d passed, %d failed" % (
            self.checks - len(self.failures), len(self.failures)), flush=True)
        for failure in self.failures:
            print("  FAILED:", failure, flush=True)
        return 1 if self.failures else 0

    def phase_login(self):
        def login_checks():
            self.wait("document.querySelector('input[name=username]') !== null")
            self.check("web UI default language is English even for Chinese locale",
                       self.js("document.documentElement.lang") == "en"
                       and self.js("document.querySelector('.login-card button[type=submit]').textContent") == "Log in")
            self.check("login view has no language or test mode controls",
                       self.js("document.querySelector('.login-card select, .test-mode-tag') === null"))
            self.click("form.login-card button[type=submit]")
            self.wait("document.querySelector('.login-error').textContent.length > 0")
            self.check("empty login shows error",
                       self.js("document.querySelector('.login-error').textContent")
                       == "Enter the username and password")
            self.set_value("input[name=username]", "alice")
            self.set_value("input[name=password]", "wrong")
            self.click("form.login-card button[type=submit]")
            self.wait("document.querySelector('.login-error').textContent === 'Wrong username or password'")
            self.check("wrong password shows error", True)
            self.set_value("input[name=password]", "1")
            self.click("form.login-card button[type=submit]")
            self.wait("document.querySelector('.calendar .cal-cell.selected') !== null")
            self.check("one-character password logs in", True)
            self.install_helpers()
            self.screenshot("01-login-app")
        self.run_step("login screen", login_checks)

    def phase_calendar_and_settings(self):
        def calendar():
            state = self.js("""(() => {
              const cal = document.querySelector('.calendar');
              const sel = cal.querySelector('.cal-cell.selected');
              const circle = sel.querySelector('.cal-day-circle');
              const lunar = sel.querySelector('.cal-lunar');
              const c = circle.getBoundingClientRect();
              const l = lunar ? lunar.getBoundingClientRect() : null;
              const cs = getComputedStyle(circle);
              const ls = lunar ? getComputedStyle(lunar) : null;
              return {
                month: cal.querySelector('.cal-month').textContent,
                weekdays: [...cal.querySelectorAll('.cal-weekday')].map(x => x.textContent),
                weekRows: cal.querySelectorAll('.cal-week').length,
                bg: cs.backgroundColor,
                lunarColor: ls ? ls.color : '',
                lunarInside: l ? (l.y >= c.y && l.y + l.height <= c.y + c.height) : true,
                lunarText: lunar ? lunar.textContent : '',
                hasTestTag: document.querySelector('.test-mode-tag') !== null,
              };
            })()""")
            self.check("calendar selected day has blue background with lunar inside",
                       state["bg"] == "rgb(0, 122, 255)" and state["lunarInside"]
                       and state["lunarColor"] == "rgb(255, 255, 255)"
                       and bool(state["lunarText"]), state)
            self.check("calendar shows English month, Sunday first and week rows",
                       state["month"].split(" ")[0] in (
                           "January", "February", "March", "April", "May", "June", "July",
                           "August", "September", "October", "November", "December")
                       and state["weekdays"][0] == "Sun" and state["weekRows"] >= 5, state)
            self.check("no test mode tag in web UI", state["hasTestTag"] is False)
            self.screenshot("02-calendar")
        self.run_step("calendar", calendar)

        def selected_date_navigation():
            today = self.today
            yesterday = self.yesterday
            today_iso = today.isoformat()
            yesterday_iso = yesterday.isoformat()
            today_label = "%04d/%02d/%02d" % (today.year, today.month, today.day)
            yesterday_label = "%04d/%02d/%02d" % (
                yesterday.year, yesterday.month, yesterday.day)
            next_year = today.year + 1
            jan1_iso = "%04d-01-01" % next_year
            jan1_label = "%04d/01/01" % next_year
            dec31_label = "%04d/12/31" % today.year

            state = self.js("""(() => ({
              label: document.querySelector('.selected-date')?.textContent || '',
              todayDisabled: document.querySelector('.today-day')?.disabled,
              previousDisabled: document.querySelector('.previous-day')?.disabled,
              nextDisabled: document.querySelector('.next-day')?.disabled,
              selected: document.querySelector('.cal-cell.selected')?.dataset.date || '',
            }))()""")
            self.check("selected date label starts on today in yyyy/MM/dd",
                       state["label"] == today_label and state["selected"] == today_iso,
                       state)
            self.check("today button disabled on today and previous/next enabled",
                       state["todayDisabled"] is True
                       and state["previousDisabled"] is False
                       and state["nextDisabled"] is False, state)

            self.click(".previous-day")
            self.wait("document.querySelector('.selected-date').textContent === %s"
                      % json.dumps(yesterday_label))
            prev_state = self.js("""(() => ({
              label: document.querySelector('.selected-date').textContent,
              todayDisabled: document.querySelector('.today-day').disabled,
              selected: document.querySelector('.cal-cell.selected')?.dataset.date || '',
            }))()""")
            self.check("Web previous day button shows yesterday and enables today",
                       prev_state["label"] == yesterday_label
                       and prev_state["selected"] == yesterday_iso
                       and prev_state["todayDisabled"] is False, prev_state)
            self.click(".next-day")
            self.wait("document.querySelector('.selected-date').textContent === %s"
                      % json.dumps(today_label))
            self.check("Web next day button returns to today and disables today",
                       self.js("document.querySelector('.today-day').disabled") is True
                       and self.js("document.querySelector('.cal-cell.selected')?.dataset.date")
                       == today_iso)

            # Move the calendar to January of next year and pick Jan 1, then cross the year
            # boundary with previous/next day.
            for _ in range(12):
                month = self.js("document.querySelector('.cal-month').textContent")
                if month == "January %d" % next_year:
                    break
                self.click(".cal-arrow[aria-label='Next month']")
            self.check("calendar can page to next January",
                       self.js("document.querySelector('.cal-month').textContent")
                       == "January %d" % next_year)
            self.pick_date(jan1_iso)
            self.wait("document.querySelector('.selected-date').textContent === %s"
                      % json.dumps(jan1_label))
            cross = self.js("""(() => ({
              label: document.querySelector('.selected-date').textContent,
              selected: document.querySelector('.cal-cell.selected')?.dataset.date || '',
              todayDisabled: document.querySelector('.today-day').disabled,
            }))()""")
            self.check("picking Jan 1 shows zero padded new-year label",
                       cross["label"] == jan1_label and cross["selected"] == jan1_iso
                       and cross["todayDisabled"] is False, cross)
            self.click(".previous-day")
            self.wait("document.querySelector('.selected-date').textContent === %s"
                      % json.dumps(dec31_label))
            back = self.js("""(() => ({
              label: document.querySelector('.selected-date').textContent,
              selected: document.querySelector('.cal-cell.selected')?.dataset.date || '',
              todayDisabled: document.querySelector('.today-day').disabled,
            }))()""")
            self.check("previous day crosses back to New Year's Eve with zero padding",
                       back["label"] == dec31_label
                       and back["selected"] == "%04d-12-31" % today.year
                       and back["todayDisabled"] is False, back)
            self.click(".next-day")
            self.wait("document.querySelector('.selected-date').textContent === %s"
                      % json.dumps(jan1_label))
            self.check("next day crosses forward to Jan 1 again",
                       self.js("document.querySelector('.cal-cell.selected')?.dataset.date")
                       == jan1_iso)
            self.click(".today-day")
            self.wait("document.querySelector('.selected-date').textContent === %s"
                      % json.dumps(today_label))
            self.check("today button returns to today and is disabled again",
                       self.js("document.querySelector('.today-day').disabled") is True
                       and self.js("document.querySelector('.cal-cell.selected')?.dataset.date")
                       == today_iso)

            # Hidden calendar: the selected date and the day buttons still work.
            self.click("button.calendar-toggle")
            self.wait("getComputedStyle(document.querySelector('.calendar-host')).display === 'none'")
            self.click(".previous-day")
            self.wait("document.querySelector('.selected-date').textContent === %s"
                      % json.dumps(yesterday_label))
            self.check("hidden calendar still switches to the previous day",
                       self.js("document.querySelector('.selected-date').textContent") == yesterday_label
                       and self.js("document.querySelector('.today-day').disabled") is False)
            self.click(".next-day")
            self.wait("document.querySelector('.selected-date').textContent === %s"
                      % json.dumps(today_label))
            self.check("hidden calendar switches back and today is disabled",
                       self.js("document.querySelector('.today-day').disabled") is True)
            self.click("button.calendar-toggle")
            self.wait("getComputedStyle(document.querySelector('.calendar-host')).display !== 'none'")
            self.wait("document.querySelector('.cal-cell.selected')?.dataset.date === %s"
                      % json.dumps(today_iso))

            # 360px: all date controls stay inside the viewport without horizontal overflow.
            self.cdp.set_viewport(360, 640, mobile=True, scale=2)
            self.wait("window.innerWidth === 360", 5)
            self.wait("document.documentElement.scrollWidth <= window.innerWidth + 1", 5)
            controls = self.js("""(() => {
              const selectors = ['.selected-date', '.previous-day', '.today-day', '.next-day',
                                 '.completed-toggle', '.calendar-toggle'];
              return selectors.map(sel => {
                const el = document.querySelector(sel);
                if (!el) return {sel, missing: true};
                const r = el.getBoundingClientRect();
                return {sel, left: r.left, right: r.right, top: r.top, bottom: r.bottom,
                        innerWidth: window.innerWidth};
              });
            })()""")
            self.check("360px date controls all fit in the viewport",
                       all(not c.get("missing") and c["left"] >= 0 and c["right"] <= c["innerWidth"] + 1
                           and c["top"] >= 0 and c["bottom"] <= 640 + 1 for c in controls),
                       controls)
            self.cdp.set_viewport(420, 760, mobile=True, scale=2)
            self.wait("window.innerWidth === 420", 5)
            self.wait("document.documentElement.scrollWidth <= window.innerWidth + 1", 5)
        self.run_step("selected date and day navigation", selected_date_navigation)

        def hide_calendar_and_completed():
            self.click("button.calendar-toggle")
            self.wait("getComputedStyle(document.querySelector('.calendar-host')).display === 'none'")
            settings = self.fetch_api("GET", "/api/v1/settings")["data"]["settings"]
            self.check("hide calendar is saved on the server",
                       settings["calendarShown"] is False, settings)
            self.reload_app()
            self.check("hidden calendar survives reload",
                       self.js("getComputedStyle(document.querySelector('.calendar-host')).display") == "none")
            self.click("button.calendar-toggle")
            self.wait("getComputedStyle(document.querySelector('.calendar-host')).display !== 'none'")
            settings = self.fetch_api("GET", "/api/v1/settings")["data"]["settings"]
            self.check("show calendar is saved on the server", settings["calendarShown"] is True)

            self.click("button.completed-toggle")
            self.wait("document.querySelector('button.completed-toggle').classList.contains('active')")
            titles = self.js("[...document.querySelectorAll('.day-list .row-title')].map(x => x.textContent)")
            self.check("hide completed removes completed row",
                       "Done Today" not in titles and "Alpha" in titles, titles)
            settings = self.fetch_api("GET", "/api/v1/settings")["data"]["settings"]
            self.check("hide completed is saved on the server",
                       settings["showCompleted"] is False, settings)
            self.reload_app()
            titles = self.js("[...document.querySelectorAll('.day-list .row-title')].map(x => x.textContent)")
            self.check("hidden completed survives reload", "Done Today" not in titles, titles)
            self.click("button.completed-toggle")
            self.wait("!document.querySelector('button.completed-toggle').classList.contains('active')")
            titles = self.js("[...document.querySelectorAll('.day-list .row-title')].map(x => x.textContent)")
            self.check("show completed brings row back", "Done Today" in titles, titles)
        self.run_step("hide calendar and completed", hide_calendar_and_completed)

        def menu_content():
            self.click("button.more-button")
            self.wait("document.querySelector('.popover') !== null")
            items = self.js("[...document.querySelectorAll('.popover .popover-item')].map(x => x.textContent.trim())")
            self.check("main menu has expected entries and no removed features",
                       items == ["Trash", "AMap key\u2026", "Search\u2026", "About", "Log out"],
                       items)
            for gone in ("Language", "Follow system", "\u7b80\u4f53\u4e2d\u6587", "Import desktop data",
                         "Change password", "Test mode"):
                self.check("menu does not contain " + gone, gone not in items, items)
            self.js("window.__key('Escape', false); 1")
            time.sleep(0.25)
            self.click("button.more-button")
            self.wait("document.querySelector('.popover') !== null")
            self.js("window.__clickText('.popover .popover-item', 'About'); 1")
            self.wait("document.querySelector('.modal-backdrop') !== null")
            about = self.js("[...document.querySelectorAll('.about-line')].map(x => x.textContent)")
            self.check("about dialog shows version and author",
                       len(about) >= 2 and about[0].startswith("Version")
                       and about[1].startswith("Author:"), about)
            self.js("for (const line of document.querySelectorAll('.about-line')) for (let i = 0; i < 6; i++) line.click(); 1")
            time.sleep(0.2)
            self.check("tapping version does not enable test mode",
                       self.js("document.querySelector('.test-mode-tag') === null")
                       and "Test mode" not in self.js("document.querySelector('.modal-backdrop').textContent"))
            self.click_button(".modal-backdrop", "OK")
            time.sleep(0.2)
        self.run_step("main menu and about", menu_content)

    def phase_rows_and_notes(self):
        def expand_collapse():
            alpha_id = self.ids["Alpha"]
            self.check("task with notes expanded by default",
                       self.js("!!document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-view')" % alpha_id)
                       and not self.js("!!document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-indicator')" % alpha_id))
            gamma_id = self.ids["Gamma"]
            self.check("task without notes collapsed by default",
                       not self.js("!!document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-view')" % gamma_id))
            self.click(".row-wrap[data-todo-id=\"%d\"] .row-title-line" % alpha_id)
            self.wait("!!document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-indicator')" % alpha_id)
            self.check("clicking title line collapses row and shows indicator",
                       not self.js("!!document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-view')" % alpha_id))
            stored = self.js("JSON.parse(localStorage.getItem('ctod.expanded') || '{}')")
            todo = self.get_todo(alpha_id)
            self.check("collapsed state is kept in the browser only",
                       stored.get(todo["uuid"]) is False and "expanded" not in todo,
                       (stored, todo))
            self.reload_app()
            self.check("collapsed state survives reload",
                       not self.js("!!document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-view')" % alpha_id)
                       and self.js("!!document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-indicator')" % alpha_id))
            self.click(".row-wrap[data-todo-id=\"%d\"] .row-title-line" % alpha_id)
            self.wait("!!document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-view')" % alpha_id)
            self.click(".row-wrap[data-todo-id=\"%d\"] .notes-view" % alpha_id)
            time.sleep(0.3)
            self.check("clicking notes does not collapse row",
                       self.js("!!document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-view')" % alpha_id))
        self.run_step("expand and collapse", expand_collapse)

        def detail_validation():
            alpha_id = self.ids["Alpha"]
            self.click(".row-wrap[data-todo-id=\"%d\"] .swipe-action.edit" % alpha_id)
            self.wait("document.querySelector('.detail-page') !== null")
            self.check("edit opens details page with title",
                       self.js("document.querySelector('.title-input').value") == "Alpha")
            self.set_value(".detail-page .title-input", "")
            self.check("empty title disables save",
                       self.js("document.querySelector('.detail-page .round-button.primary').disabled") is True)
            self.set_value(".detail-page .title-input", "Alpha edited")
            self.check("valid title enables save",
                       self.js("document.querySelector('.detail-page .round-button.primary').disabled") is False)
            self.click(".detail-page .round-button.primary")
            self.wait("document.querySelector('.detail-page') === null")
            todo = self.get_todo(alpha_id)
            self.check("edit saved immediately on server",
                       todo["title"] == "Alpha edited" and bool(todo["modifiedAt"]), todo)
            self.wait("document.querySelector('.save-status .save-status-text') !== null"
                      " && document.querySelector('.save-status .save-status-text').textContent === 'Saved'", 3)
            self.check("auto-save shows Saved beside the Sync button", True)
            self.ids["AlphaEdited"] = alpha_id

            # Cancel with changes asks to discard them.
            self.click(".row-wrap[data-todo-id=\"%d\"] .swipe-action.edit" % alpha_id)
            self.wait("document.querySelector('.detail-page') !== null")
            self.set_value(".detail-page .title-input", "Do not save")
            self.click(".detail-page .overlay-header .round-button:not(.primary)")
            self.wait("document.querySelector('.modal-backdrop') !== null")
            self.click_button(".modal-backdrop", "Discard")
            self.wait("document.querySelector('.detail-page') === null")
            todo = self.get_todo(alpha_id)
            self.check("discard cancels edits", todo["title"] == "Alpha edited", todo["title"])
        self.run_step("details and validation", detail_validation)

    def phase_links_and_media(self):
        alpha_id = self.ids["AlphaEdited"]
        links_id = self.ids["Links"]

        def link_toolbars_and_editor():
            self.click(".row-wrap[data-todo-id=\"%d\"] .swipe-action.edit" % alpha_id)
            self.wait("document.querySelector('.detail-page .notes-editor') !== null")
            toolbar = self.js("""(() => {
              const title = document.querySelector('.detail-page .title-toolbar');
              const notes = document.querySelector('.detail-page .notes-card .notes-toolbar');
              return {
                titleCount: title ? title.querySelectorAll('.notes-tool-button').length : -1,
                titlePattern: !!(title && title.querySelector('.pattern-tool-button')),
                notesCount: notes ? notes.querySelectorAll('.notes-tool-button').length : -1,
                notesPattern: !!(notes && notes.querySelector('.pattern-tool-button')),
                titleTitles: title ? [...title.querySelectorAll('.notes-tool-button')].map(b => b.title) : [],
                notesTitles: notes ? [...notes.querySelectorAll('.notes-tool-button')].map(b => b.title) : [],
              };
            })()""")
            self.check("title toolbar has patterns while notes toolbar has no pattern button",
                       toolbar["titleCount"] == 3 and toolbar["titlePattern"]
                       and toolbar["notesCount"] == 3 and not toolbar["notesPattern"]
                       and any("Patterns" in text for text in toolbar["titleTitles"])
                       and any("link" in text.lower() for text in toolbar["notesTitles"])
                       and not any("pattern" in text.lower() for text in toolbar["notesTitles"]),
                       toolbar)
            self.click(".detail-page .title-toolbar .pattern-tool-button")
            self.wait("document.querySelector('.pattern-popover') !== null")
            pattern_items = self.js(
                "[...document.querySelectorAll('.pattern-popover .popover-item')].map(x => x.textContent.trim())")
            self.check("title pattern button opens the pattern popover",
                       "Add" in pattern_items, pattern_items)
            self.js("window.__key('Escape', false); 1")
            self.wait("document.querySelector('.pattern-popover') === null")

            raw_text = " ".join(BROWSER_LINKS)
            self.js("""(() => {
              const ed = document.querySelector('.detail-page .notes-editor');
              ed.focus();
              document.execCommand('selectAll');
              document.execCommand('insertText', false, %s);
            })()""" % json.dumps(raw_text))
            self.wait("document.querySelectorAll('.detail-page .notes-editor .notes-auto-link').length === 5")
            auto_links = self.js("""(() => [...document.querySelectorAll(
                '.detail-page .notes-editor .notes-auto-link')].map(a => ({
                  text: a.textContent, href: a.dataset.href,
                  color: getComputedStyle(a).color,
                })))()""")
            self.check("editor shows raw browser addresses as blue auto links",
                       [item["text"] for item in auto_links] == BROWSER_LINKS
                       and all(item["href"] == item["text"] for item in auto_links)
                       and all(item["color"] == "rgb(0, 122, 255)" for item in auto_links),
                       auto_links)
            self.js("window.__opened = []; 1")
            self.js("""(() => {
              const a = [...document.querySelectorAll(
                '.detail-page .notes-editor .notes-auto-link')]
                .find(x => x.textContent === 'example.net');
              a.dispatchEvent(new MouseEvent('click', {
                bubbles: true, cancelable: true, ctrlKey: true,
              }));
            })()""")
            time.sleep(0.2)
            opened = self.js("window.__opened")
            self.check("Ctrl+click an editor auto link opens the browser directly",
                       "https://example.net" in opened
                       and self.js("document.querySelector('.link-copy-dialog, .link-dialog') === null"),
                       opened)

            self.js("""(() => {
              const ed = document.querySelector('.detail-page .notes-editor');
              ed.focus();
              document.execCommand('selectAll');
              document.execCommand('insertText', false, 'hello ');
            })()""")
            time.sleep(0.2)
            self.js("document.querySelectorAll('.detail-page .notes-card .notes-toolbar .notes-tool-button')[0].click(); 1")
            self.wait("document.querySelector('.link-dialog input') !== null")
            add_dialog = self.js("""(() => {
              const d = document.querySelector('.link-dialog');
              return {title: d.querySelector('.dialog-title')?.textContent || '',
                      buttons: [...d.querySelectorAll('.dialog-button')].map(b => b.textContent.trim()),
                      value: d.querySelector('input')?.value || ''};
            })()""")
            self.check("add-link dialog has an address field and Cancel / OK",
                       add_dialog["title"] == "Add link"
                       and add_dialog["buttons"] == ["Cancel", "OK"]
                       and add_dialog["value"] == "", add_dialog)
            self.set_value(".link-dialog input", "example.com")
            self.click(".link-dialog [data-action=ok]")
            self.wait("document.querySelector('.detail-page .notes-editor a.notes-link') !== null")
            editor = self.js("""(() => {
              const root = document.querySelector('.detail-page .notes-editor');
              const a = root.querySelector('a.notes-link');
              return {text: root.textContent, href: a ? a.dataset.href : null,
                      anchor: a ? a.textContent : null,
                      blue: a ? getComputedStyle(a).color : ''};
            })()""")
            self.check("notes link inserts a blue link icon with its href",
                       editor["text"] == "hello " + LINK and editor["href"] == "example.com"
                       and editor["anchor"] == LINK
                       and editor["blue"] == "rgb(0, 122, 255)", editor)

            self.js("""(() => {
              const ed = document.querySelector('.detail-page .notes-editor');
              ed.focus();
              const a = ed.querySelector('a.notes-link');
              const range = document.createRange();
              range.selectNodeContents(a);
              const sel = window.getSelection();
              sel.removeAllRanges();
              sel.addRange(range);
            })()""")
            time.sleep(0.1)
            self.js("document.querySelectorAll('.detail-page .notes-card .notes-toolbar .notes-tool-button')[0].click(); 1")
            self.wait("document.querySelector('.link-dialog input') !== null")
            edit_dialog = self.js("""(() => {
              const d = document.querySelector('.link-dialog');
              const input = d.querySelector('input');
              return {title: d.querySelector('.dialog-title')?.textContent || '',
                      buttons: [...d.querySelectorAll('.dialog-button')].map(b => b.textContent.trim()),
                      value: input ? input.value : '',
                      editable: !!(input && !input.disabled && !input.readOnly)};
            })()""")
            self.check("selected link opens the editable Edit link dialog with Copy / Save / Cancel",
                       edit_dialog["title"] == "Edit link"
                       and edit_dialog["buttons"] == ["Copy", "Save", "Cancel"]
                       and edit_dialog["value"] == "example.com"
                       and edit_dialog["editable"], edit_dialog)
            self.set_value(".link-dialog input", "example.org")
            self.click(".link-dialog [data-action=save]")
            self.wait("document.querySelector('.link-dialog') === null")
            edited = self.js("""(() => {
              const a = document.querySelector('.detail-page .notes-editor a.notes-link');
              return a ? {href: a.dataset.href, text: a.textContent} : null;
            })()""")
            self.check("Edit link saves the new address",
                       edited is not None and edited["href"] == "example.org"
                       and edited["text"] == LINK, edited)

            self.js("""(() => {
              const ed = document.querySelector('.detail-page .notes-editor');
              ed.focus();
              const a = ed.querySelector('a.notes-link');
              const range = document.createRange();
              range.selectNodeContents(a);
              const sel = window.getSelection();
              sel.removeAllRanges();
              sel.addRange(range);
            })()""")
            time.sleep(0.1)
            self.js("document.querySelectorAll('.detail-page .notes-card .notes-toolbar .notes-tool-button')[0].click(); 1")
            self.wait("document.querySelector('.link-dialog input') !== null")
            self.js("window.__copied = []; 1")
            self.click(".link-dialog [data-action=copy]")
            self.wait("window.__copied.includes('example.org')", 3)
            self.wait("document.querySelector('.link-dialog') === null")
            self.check("Edit link Copy copies the current address and closes",
                       "example.org" in self.js("window.__copied"))

            self.js("window.__opened = []; 1")
            self.js("""(() => {
              const a = document.querySelector('.detail-page .notes-editor a.notes-link');
              a.dispatchEvent(new MouseEvent('click', {
                bubbles: true, cancelable: true, ctrlKey: true,
              }));
            })()""")
            time.sleep(0.2)
            opened = self.js("window.__opened")
            self.check("Ctrl+click an editor link icon opens the browser directly",
                       "https://example.org" in opened
                       and self.js("document.querySelector('.link-copy-dialog, .link-dialog') === null"),
                       opened)

            # Number and icon buttons insert emoji at the cursor.
            self.js("""(() => {
              const ed = document.querySelector('.detail-page .notes-editor');
              ed.focus();
              const range = document.createRange();
              range.selectNodeContents(ed);
              range.collapse(false);
              const sel = window.getSelection();
              sel.removeAllRanges();
              sel.addRange(range);
            })()""")
            self.js("document.querySelectorAll('.detail-page .notes-card .notes-toolbar .notes-tool-button')[1].click(); 1")
            self.wait("document.querySelector('.emoji-popover') !== null")
            self.click(".emoji-popover .emoji-button")
            self.js("document.querySelectorAll('.detail-page .notes-card .notes-toolbar .notes-tool-button')[2].click(); 1")
            self.wait("document.querySelector('.emoji-popover') !== null")
            self.click(".emoji-popover .emoji-button")
            editor_text = self.js("document.querySelector('.detail-page .notes-editor').textContent")
            self.check("number and icon buttons insert emoji",
                       "\u0030\ufe0f\u20e3" in editor_text and "\U0001F4CC" in editor_text,
                       editor_text)

            self.js("""(() => {
              const input = document.querySelector('.detail-page .hidden-file-input');
              const binary = atob(%s);
              const bytes = new Uint8Array(binary.length);
              for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
              const file = new File([bytes], 'dot.png', {type: 'image/png'});
              const transfer = new DataTransfer();
              transfer.items.add(file);
              input.files = transfer.files;
              input.dispatchEvent(new Event('change', {bubbles: true}));
            })()""" % json.dumps(PNG_B64))
            self.wait("document.querySelector('.detail-page .notes-editor img') !== null", 10)
            self.click(".detail-page .round-button.primary")
            self.wait("document.querySelector('.detail-page') === null")
        self.run_step("link toolbars and editor", link_toolbars_and_editor)

        def expanded_links_and_media():
            self.wait("document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-view img') !== null" % alpha_id)
            self.check("uploaded image saved with the task", True)
            icon = self.js("""(() => {
              const row = document.querySelector('.row-wrap[data-todo-id="%d"]');
              const a = [...row.querySelectorAll('.notes-view a.notes-link')]
                .find(x => x.textContent === %s);
              return a ? {href: a.dataset.href, color: getComputedStyle(a).color} : null;
            })()""" % (alpha_id, json.dumps(LINK)))
            self.check("expanded notes show the link icon in blue with the saved href",
                       icon is not None and icon["href"] == "example.org"
                       and icon["color"] == "rgb(0, 122, 255)", icon)
            self.js("window.__opened = []; 1")
            self.js("window.__clickNotesLink(%d, %s); 1" % (alpha_id, json.dumps(LINK)))
            self.wait("document.querySelector('.link-copy-dialog') !== null")
            dialog = self.js("""(() => {
              const d = document.querySelector('.link-copy-dialog');
              return {title: d.querySelector('.dialog-title')?.textContent || '',
                      content: d.querySelector('.link-copy-content').textContent,
                      buttons: [...d.querySelectorAll('.dialog-button')].map(b => b.textContent.trim())};
            })()""")
            self.check("clicking the link icon opens the Link popup with Copy / Go / Cancel",
                       dialog["title"] == "Link" and dialog["content"] == "example.org"
                       and dialog["buttons"] == ["Copy", "Go", "Cancel"], dialog)
            self.click_button(".link-copy-dialog", "Go")
            time.sleep(0.25)
            self.check("Go opens the saved link address in the browser",
                       "https://example.org" in self.js("window.__opened")
                       and self.js("document.querySelector('.link-copy-dialog') === null"))
            self.js("window.__copied = []; 1")
            self.js("window.__clickNotesLink(%d, %s); 1" % (alpha_id, json.dumps(LINK)))
            self.wait("document.querySelector('.link-copy-dialog') !== null")
            self.click_button(".link-copy-dialog", "Copy")
            self.wait("window.__copied.includes('example.org')", 3)
            self.wait("document.querySelector('.link-copy-dialog') === null")
            self.check("Copy from the Link popup copies the content and closes", True)

            self.wait("!!document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-view')" % links_id)
            note_links = self.js("""(() => {
              const row = document.querySelector('.row-wrap[data-todo-id="%d"]');
              return [...row.querySelectorAll('.notes-view a.notes-link')].map(a => ({
                text: a.textContent, href: a.dataset.href,
                color: getComputedStyle(a).color,
              }));
            })()""" % links_id)
            self.check("expanded notes show raw browser addresses as blue links",
                       [item["text"] for item in note_links] == BROWSER_LINKS
                       and all(item["href"] == item["text"] for item in note_links)
                       and all(item["color"] == "rgb(0, 122, 255)" for item in note_links),
                       note_links)
            for address in BROWSER_LINKS:
                expected = address if "://" in address else "https://" + address
                self.js("window.__opened = []; 1")
                clicked = self.js("window.__clickNotesLink(%d, %s)" % (links_id, json.dumps(address)))
                self.check("raw address link clickable: " + address, bool(clicked))
                self.wait("document.querySelector('.link-copy-dialog') !== null")
                raw_dialog = self.js("""(() => {
                  const d = document.querySelector('.link-copy-dialog');
                  return {content: d.querySelector('.link-copy-content').textContent,
                          buttons: [...d.querySelectorAll('.dialog-button')].map(b => b.textContent.trim())};
                })()""")
                self.check("raw address opens Link popup Copy / Go / Cancel: " + address,
                           raw_dialog["content"] == address
                           and raw_dialog["buttons"] == ["Copy", "Go", "Cancel"], raw_dialog)
                self.click_button(".link-copy-dialog", "Go")
                time.sleep(0.2)
                self.check("Go opens normalized raw address: " + address,
                           expected in self.js("window.__opened"))
            self.js("window.__copied = []; 1")
            self.js("window.__clickNotesLink(%d, %s); 1" % (links_id, json.dumps("example.net")))
            self.wait("document.querySelector('.link-copy-dialog') !== null")
            self.click_button(".link-copy-dialog", "Copy")
            self.wait("window.__copied.includes('example.net')", 3)
            self.wait("document.querySelector('.link-copy-dialog') === null")
            self.check("raw address Copy copies its text", True)

            self.click(".row-wrap[data-todo-id=\"%d\"] .notes-view img" % alpha_id)
            self.wait("document.querySelector('.image-viewer') !== null")
            self.check("clicking notes image opens viewer",
                       self.js("document.querySelector('.image-viewer-img') !== null"))
            self.js("""(() => {
              const stage = document.querySelector('.image-viewer-stage');
              stage.dispatchEvent(new MouseEvent('contextmenu', {bubbles: true, cancelable: true,
                clientX: 100, clientY: 100}));
            })()""")
            self.wait("document.querySelector('.image-viewer-menu') !== null")
            items = self.js("[...document.querySelectorAll('.image-viewer-menu .popover-item')].map(x => x.textContent.trim())")
            self.check("image viewer right click shows Copy", "Copy" in items, items)
            self.js("window.__clickText('.image-viewer-menu .popover-item', 'Copy'); 1")
            time.sleep(0.3)
            self.click(".image-viewer-close")
            self.wait("document.querySelector('.image-viewer') === null")
            self.check("image viewer closes", True)
        self.run_step("expanded notes links and image viewer", expanded_links_and_media)

    def phase_lists(self):
        def record_location_and_map():
            record = self.js("""(() => {
              const row = window.__rowForTitle('Record');
              const done = row ? row.querySelector('.row-done') : null;
              return {disabled: done ? done.disabled : null,
                      circle: !!(done && done.querySelector('.done-circle')),
                      svg: !!(done && done.querySelector('svg'))};
            })()""")
            self.check("record cannot be completed and shows a notebook icon",
                       record["disabled"] is True and not record["circle"] and record["svg"], record)
            office_id = self.ids["Office"]
            self.check("location task shows a status icon on the title line",
                       self.js("""(() => {
                         const row = document.querySelector('.row-wrap[data-todo-id="%d"]');
                         return !!(row && row.querySelector(
                           '.status-icons .status-icon[title="Main Street 1"]'));
                       })()""" % office_id))
            self.click(".row-wrap[data-todo-id=\"%d\"] .swipe-action.edit" % office_id)
            self.wait("document.querySelector('.detail-page .location-input') !== null")
            self.check("editing a location task shows its address",
                       self.js("document.querySelector('.detail-page .location-input').value") == "Main Street 1")
            self.js("window.__opened = []; 1")
            self.click(".detail-page .map-button")
            self.wait("document.querySelector('.map-picker') !== null")
            map_state = self.js("""(() => {
              const p = document.querySelector('.map-picker');
              return {title: p.querySelector('.overlay-title')?.textContent || '',
                      search: !!p.querySelector('.map-search-input'),
                      area: !!p.querySelector('.map-area')};
            })()""")
            self.check("map picker opens with a search bar and map area",
                       map_state["title"] == "Choose location" and map_state["search"]
                       and map_state["area"], map_state)
            self.click(".map-picker .map-open-button")
            time.sleep(0.6)
            opened = self.js("window.__opened.filter(x => x !== '')")
            self.check("map picker Open in Maps opens an AMap link",
                       any("amap.com" in url for url in opened), opened)
            self.click(".map-picker .overlay-header .round-button:not(.primary)")
            self.wait("document.querySelector('.map-picker') === null")
            self.click(".detail-page .overlay-header .round-button:not(.primary)")
            self.wait("document.querySelector('.detail-page') === null")
        self.run_step("records, locations and map", record_location_and_map)

        def create_task():
            self.click("button.fab")
            self.wait("document.querySelector('.detail-page') !== null")
            self.check("new task defaults to achievable", self.js("""(() => {
              const card = document.querySelector('.detail-page .type-card');
              const input = card ? card.querySelector('input[type=checkbox]') : null;
              return !!input && input.checked;
            })()"""))
            self.set_value(".detail-page .title-input", "New Task")
            self.click(".detail-page .round-button.primary")
            self.wait("document.querySelector('.detail-page') === null")
            self.wait("!!window.__rowForTitle('New Task')")
            new_id = int(self.js("window.__idForTitle('New Task')"))
            self.ids["New Task"] = new_id
            todo = self.get_todo(new_id)
            self.check("new task is created and saved", todo["title"] == "New Task", todo)
        self.run_step("create task", create_task)

        def search():
            today = self.today.isoformat()
            created = self.fetch_api("POST", "/api/v1/todos", {
                "title": "Needle Title", "notes": "first line\nNeedle in notes",
                "location": "Needle Street 12", "dueDate": today, "dueTime": "10:15",
                "repeat": True, "repeatUnit": "day", "repeatEvery": 1,
            })
            assert created["status"] == 200, created
            needle_id = created["data"]["id"]
            needle = self.get_todo(needle_id)
            self.ids["Needle"] = needle_id
            self.reload_app()
            self.wait("!!window.__rowForTitle('Needle Title')")

            def open_search():
                self.click("button.more-button")
                self.wait("document.querySelector('.popover') !== null")
                self.js("window.__clickText('.popover .popover-item', 'Search\\u2026'); 1")
                self.wait("document.querySelector('.search-page') !== null")

            def close_search():
                self.click(".search-page .overlay-header .round-button")
                self.wait("document.querySelector('.search-page') === null")

            def set_query(query):
                self.set_value(".search-input", query)

            def row_ids():
                return self.js("""[...document.querySelectorAll(
                    '.search-list .row-wrap.search-row')].map(row => Number(row.dataset.todoId))""")

            def row_selector(todo_id, extra=""):
                return (".search-list .row-wrap.search-row[data-todo-id=\"%d\"]%s"
                        % (todo_id, extra))

            def row_html(todo_id):
                return self.js("""(() => {
                  const row = document.querySelector(%s);
                  if (!row) return null;
                  const title = row.querySelector('.row-title');
                  const notes = row.querySelector('.notes-view');
                  const loc = row.querySelector('.search-location');
                  const history = row.querySelector('.history-label');
                  return {
                    titleText: title?.textContent || '',
                    titleHtml: title?.innerHTML || '',
                    titleMarks: title ? title.querySelectorAll('mark.search-match').length : 0,
                    notesText: notes?.textContent || '',
                    notesHtml: notes?.innerHTML || '',
                    notesWhiteSpace: notes ? getComputedStyle(notes).whiteSpace : '',
                    notesMarks: notes ? notes.querySelectorAll('mark.search-match').length : 0,
                    locationText: loc?.textContent || '',
                    locationHtml: loc?.innerHTML || '',
                    locationMarks: loc ? loc.querySelectorAll('mark.search-match').length : 0,
                    historyText: history?.textContent || '',
                    historyMarks: history ? history.querySelectorAll('mark').length : 0,
                    repeatTitle: row.querySelector('.status-icons .repeat-indicator')?.title || '',
                    actions: [...row.querySelectorAll('.row-actions .swipe-action')]
                      .map(b => b.textContent.trim()),
                    doneDisabled: !!row.querySelector('.row-done')?.disabled,
                    collapsed: row.classList.contains('collapsed'),
                  };
                })()""" % json.dumps(row_selector(todo_id)))

            def detail_state():
                return self.js("""(() => {
                  const d = document.querySelector('.detail-page');
                  if (!d) return null;
                  const input = d.querySelector('.title-input');
                  const actions = d.querySelector('.header-actions');
                  const edit = d.querySelector('.header-action.edit');
                  const copy = d.querySelector('.header-action.copy');
                  const hint = d.querySelector('.locked-hint');
                  return {
                    title: input?.value || '',
                    disabled: !!input?.disabled,
                    actionsDisplay: actions ? getComputedStyle(actions).display : '',
                    editDisplay: edit ? getComputedStyle(edit).display : '',
                    editText: edit?.textContent.trim() || '',
                    copyDisplay: copy ? getComputedStyle(copy).display : '',
                    copyText: copy?.textContent.trim() || '',
                    hintDisplay: hint ? getComputedStyle(hint).display : '',
                  };
                })()""")

            def search_geometry():
                return self.js("""(() => {
                  const page = document.querySelector('.search-page').getBoundingClientRect();
                  const field = document.querySelector('.search-field-wrap').getBoundingClientRect();
                  const tags = document.querySelector('.search-tags').getBoundingClientRect();
                  const input = document.querySelector('.search-input').getBoundingClientRect();
                  return {
                    pageWidth: page.width, pageHeight: page.height,
                    innerWidth: window.innerWidth, innerHeight: window.innerHeight,
                    fieldTop: field.top, tagsTop: tags.top, inputTop: input.top,
                  };
                })()""")

            def count_state():
                return self.js("""(() => {
                  const el = document.querySelector('.search-count');
                  return {display: getComputedStyle(el).display, text: el.textContent};
                })()""")

            open_search()
            self.wait("document.querySelector('.search-page .overlay-title')?.textContent === 'Search'")
            geometry_empty = search_geometry()
            self.check("search view opens full-window from the main menu",
                       geometry_empty["pageWidth"] == geometry_empty["innerWidth"]
                       and geometry_empty["pageHeight"] == geometry_empty["innerHeight"],
                       geometry_empty)
            self.check("search input and tags stay near the top with no query",
                       geometry_empty["fieldTop"] < 130
                       and geometry_empty["tagsTop"] < 190
                       and geometry_empty["inputTop"] < 140,
                       geometry_empty)
            close_rect = self.js("""(() => {
              const button = document.querySelector('.search-page .overlay-header .round-button');
              const rect = button.getBoundingClientRect();
              return {text: button.textContent.trim(), left: rect.left, right: rect.right,
                      top: rect.top, innerWidth: window.innerWidth};
            })()""")
            self.check("search close button is a top-right X",
                       close_rect["text"] == "\u2715"
                       and close_rect["left"] > close_rect["innerWidth"] * 0.8
                       and close_rect["right"] <= close_rect["innerWidth"] + 1
                       and close_rect["top"] < 40, close_rect)

            tags = self.js("""[...document.querySelectorAll('.search-tag')].map(button => ({
              tag: button.dataset.tag, text: button.textContent.trim(),
              on: button.classList.contains('on'),
            }))""")
            self.check("search has only the three field tags, all selected by default",
                       tags == [{"tag": "title", "text": "In title", "on": True},
                                {"tag": "notes", "text": "In notes", "on": True},
                                {"tag": "address", "text": "In address", "on": True}], tags)

            # Full event details, highlighting, date first and UUID last.
            set_query("record note")
            self.wait("document.querySelectorAll('.search-list .row-wrap.search-row').length === 1")
            record = row_html(self.ids["Record"])
            self.check("search matches notes and shows full notes text",
                       record is not None and record["titleText"] == "Record"
                       and "record note" in record["notesText"]
                       and record["notesWhiteSpace"] == "pre-wrap"
                       and record["notesMarks"] == 1
                       and record["titleMarks"] == 0, record)
            record_history = record["historyText"].split("\n") if record else []
            self.check("search result history starts with Date and ends with UUID",
                       bool(record_history)
                       and record_history[0].startswith("Date: ")
                       and record_history[-1] == "UUID: " + self.get_todo(self.ids["Record"])["uuid"]
                       and any(line.startswith("Created: ") for line in record_history[1:-1])
                       and (record is None or record["historyMarks"] == 0),
                       record_history)
            self.check("search shows one match count",
                       count_state()["display"] != "none"
                       and count_state()["text"] == "1 match", count_state())

            set_query("no-such-event-xyz")
            self.wait("getComputedStyle(document.querySelector('.search-empty')).display !== 'none'")
            self.check("search shows no matching events message and hides the count",
                       self.js("document.querySelector('.search-empty').textContent")
                       == "No matching events"
                       and count_state()["display"] == "none"
                       and row_ids() == [], (count_state(), row_ids()))
            set_query("note")
            self.wait("document.querySelectorAll('.search-list .row-wrap.search-row').length > 1")
            note_count = len(row_ids())
            self.check("search shows plural match count",
                       count_state()["display"] != "none"
                       and count_state()["text"] == "%d matches" % note_count,
                       (note_count, count_state()))

            set_query("needle")
            self.wait("document.querySelectorAll('.search-list .row-wrap.search-row').length === 1")
            rich = row_html(needle_id)
            self.check("search result is an expanded date-view row by default",
                       rich is not None and rich["collapsed"] is False
                       and row_ids() == [needle_id], rich)
            if rich is not None:
                self.check("search highlights title, notes and location matches",
                           rich["titleMarks"] == 1 and "Needle" in rich["titleText"]
                           and rich["notesMarks"] == 1 and "first line" in rich["notesText"]
                           and rich["locationText"].startswith("Location: ")
                           and rich["locationMarks"] == 1, rich)
                self.check("search result shows location and repeat information",
                           "Needle Street 12" in rich["locationText"]
                           and "Every day" in rich["repeatTitle"], rich)
                history_lines = rich["historyText"].split("\n")
                self.check("search result history shows Date and ends with UUID",
                           history_lines[0].startswith("Date: ")
                           and "10:15" in history_lines[0]
                           and history_lines[-1] == "UUID: " + needle["uuid"]
                           and any(line.startswith("Created: ") for line in history_lines[1:-1])
                           and rich["historyMarks"] == 0, history_lines)
                self.check("search result actions are Edit, Copy to, View and Delete",
                           rich["actions"] == ["Edit", "Copy to", "View", "Delete"], rich["actions"])
            geometry_result = search_geometry()
            self.check("search input and tags stay top aligned when results appear",
                       abs(geometry_result["fieldTop"] - geometry_empty["fieldTop"]) <= 1
                       and abs(geometry_result["tagsTop"] - geometry_empty["tagsTop"]) <= 1
                       and geometry_result["fieldTop"] < 130
                       and geometry_result["tagsTop"] < 190, geometry_result)
            set_query(needle["uuid"])
            self.wait("getComputedStyle(document.querySelector('.search-empty')).display !== 'none'")
            self.check("UUID text does not match in Web search",
                       row_ids() == [] and count_state()["display"] == "none")

            # Tag chips choose where to look and what is highlighted.
            set_query("needle")
            self.wait("document.querySelectorAll('.search-list .row-wrap.search-row').length === 1")
            self.click(".search-tag[data-tag=title]")
            self.wait("!document.querySelector('.search-tag[data-tag=title]').classList.contains('on')")
            no_title = row_html(needle_id)
            self.check("unchecking In title keeps the row without title highlight",
                       no_title is not None and no_title["titleMarks"] == 0
                       and no_title["notesMarks"] == 1 and no_title["locationMarks"] == 1,
                       no_title)
            self.click(".search-tag[data-tag=notes]")
            self.wait("!document.querySelector('.search-tag[data-tag=notes]').classList.contains('on')")
            no_notes = row_html(needle_id)
            self.check("unchecking In notes removes notes highlight and keeps address match",
                       no_notes is not None and no_notes["titleMarks"] == 0
                       and no_notes["notesMarks"] == 0 and no_notes["locationMarks"] == 1,
                       no_notes)
            self.click(".search-tag[data-tag=address]")
            self.wait("document.querySelector('.search-tag.on') === null")
            self.wait("getComputedStyle(document.querySelector('.search-empty')).display !== 'none'")
            self.check("unchecking all search tags shows no matches", row_ids() == [])
            self.click(".search-tag[data-tag=address]")
            self.wait("document.querySelectorAll('.search-list .row-wrap.search-row').length === 1")
            address_only = row_html(needle_id)
            self.check("address-only tag matches and highlights only the address",
                       address_only is not None and address_only["titleMarks"] == 0
                       and address_only["notesMarks"] == 0 and address_only["locationMarks"] == 1,
                       address_only)

            # Clicking the title collapses/expands the row without opening the details.
            self.click(row_selector(needle_id, " .row-title-line"))
            self.wait("document.querySelector(%s)?.classList.contains('collapsed')"
                      % json.dumps(row_selector(needle_id)))
            collapsed = row_html(needle_id)
            self.check("clicking a search title collapses the details without opening them",
                       collapsed is not None and collapsed["collapsed"] is True
                       and collapsed["notesText"] == "" and collapsed["locationText"] == ""
                       and self.js("document.querySelector('.detail-page') === null"), collapsed)
            self.click(row_selector(needle_id, " .row-title-line"))
            self.wait("!document.querySelector(%s).classList.contains('collapsed')"
                      % json.dumps(row_selector(needle_id)))
            self.check("clicking the search title again expands the row",
                       row_html(needle_id)["notesText"].startswith("first line"))

            # View opens read-only details with Edit / Copy to; Edit switches to editable and
            # closing returns to search with the same query and selected tags.
            self.click(row_selector(needle_id, " .swipe-action.view"))
            self.wait("document.querySelector('.detail-page') !== null")
            view_state = detail_state()
            self.check("View opens read-only details with Edit and Copy to",
                       view_state is not None and view_state["title"] == "Needle Title"
                       and view_state["disabled"] is True
                       and view_state["actionsDisplay"] != "none"
                       and view_state["editDisplay"] != "none"
                       and view_state["editText"] == "Edit"
                       and view_state["copyDisplay"] != "none"
                       and view_state["copyText"] == "Copy to"
                       and view_state["hintDisplay"] == "none", view_state)
            self.click(".detail-page .header-action.copy")
            self.wait("document.querySelector('.copy-dialog') !== null")
            self.check("View's Copy to opens the copy dialog", True)
            self.press_escape()
            self.wait("document.querySelector('.copy-dialog') === null")
            self.check("closing the copy dialog keeps the read-only details", self.js(
                "document.querySelector('.detail-page .title-input')?.disabled === true"))
            self.click(".detail-page .header-action.edit")
            self.wait("document.querySelector('.detail-page .title-input') && "
                      "!document.querySelector('.detail-page .title-input').disabled")
            edited_state = detail_state()
            self.check("View's Edit switches to editable details",
                       edited_state is not None and edited_state["disabled"] is False
                       and edited_state["actionsDisplay"] == "none", edited_state)
            self.click(".detail-page .overlay-header .round-button:not(.primary)")
            self.wait("document.querySelector('.detail-page') === null && "
                      "document.querySelector('.search-page') !== null")
            restored_tags = self.js("""[...document.querySelectorAll('.search-tag.on')]
                .map(button => button.dataset.tag)""")
            self.check("closing details returns to search with query and tags preserved",
                       self.js("document.querySelector('.search-input').value") == "needle"
                       and restored_tags == ["address"]
                       and row_ids() == [needle_id]
                       and row_html(needle_id)["locationMarks"] == 1,
                       (restored_tags, row_ids()))
            # Restore all tags for the remaining checks.
            self.click(".search-tag[data-tag=title]")
            self.click(".search-tag[data-tag=notes]")
            self.wait("document.querySelectorAll('.search-tag.on').length === 3")

            # Past completed event: locked, no Edit; View shows only Copy to and the lock hint.
            set_query("Old Done")
            self.wait("document.querySelectorAll('.search-list .row-wrap.search-row').length === 1")
            locked = row_html(self.locked_id)
            self.check("old completed search row is locked with Copy to, View and Delete",
                       locked is not None and locked["doneDisabled"] is True
                       and locked["actions"] == ["Copy to", "View", "Delete"]
                       and locked["collapsed"] is False, locked)
            self.click(row_selector(self.locked_id, " .swipe-action.view"))
            self.wait("document.querySelector('.detail-page') !== null")
            locked_view = detail_state()
            self.check("locked View shows read-only details with only Copy to and the lock hint",
                       locked_view is not None and locked_view["title"] == "Old Done"
                       and locked_view["disabled"] is True
                       and locked_view["actionsDisplay"] != "none"
                       and locked_view["editDisplay"] == "none"
                       and locked_view["copyDisplay"] != "none"
                       and locked_view["copyText"] == "Copy to"
                       and locked_view["hintDisplay"] != "none", locked_view)
            self.click(".detail-page .overlay-header .round-button:not(.primary)")
            self.wait("document.querySelector('.detail-page') === null && "
                      "document.querySelector('.search-page') !== null")
            self.check("closing locked View returns to the old-done search",
                       self.js("document.querySelector('.search-input').value") == "Old Done"
                       and row_ids() == [self.locked_id], row_ids())

            # Edit from a search result opens editable details and returns to search.
            set_query("Needle")
            self.wait("document.querySelectorAll('.search-list .row-wrap.search-row').length === 1")
            self.click(row_selector(needle_id, " .swipe-action.edit"))
            self.wait("document.querySelector('.detail-page .title-input') && "
                      "!document.querySelector('.detail-page .title-input').disabled")
            edit_state = detail_state()
            self.check("search Edit opens editable details for the event",
                       edit_state is not None and edit_state["title"] == "Needle Title"
                       and edit_state["disabled"] is False
                       and edit_state["actionsDisplay"] == "none", edit_state)
            self.click(".detail-page .overlay-header .round-button:not(.primary)")
            self.wait("document.querySelector('.detail-page') === null && "
                      "document.querySelector('.search-page') !== null")
            self.check("closing Edit returns to the original search",
                       self.js("document.querySelector('.search-input').value") == "Needle"
                       and row_ids() == [needle_id], row_ids())

            # Copy to from a search result stays in search; the copy also matches and can be
            # deleted from search directly.
            self.click(row_selector(needle_id, " .swipe-action.copy"))
            self.wait("document.querySelector('.copy-dialog') !== null")
            self.check("search Copy to opens the copy dialog",
                       self.js("document.querySelector('.copy-dialog .dialog-title')?.textContent")
                       == "Copy to")
            self.click(".copy-dialog [data-action=copy]")
            self.wait("document.querySelector('.copy-dialog') === null")
            self.wait("document.querySelectorAll('.search-list .row-wrap.search-row').length === 2")
            self.check("search Copy to creates a copy and keeps search open",
                       self.js("document.querySelector('.search-page') !== null")
                       and self.js("document.querySelector('.search-input').value") == "Needle")
            todos = self.fetch_api("GET", "/api/v1/todos")["data"]["todos"]
            copy_id = next(todo["id"] for todo in todos
                           if todo["title"] == "Needle Title" and todo["id"] != needle_id)
            self.wait("!!document.querySelector(%s)" % json.dumps(row_selector(copy_id)))
            self.click(row_selector(copy_id, " .swipe-action.delete"))
            self.wait("document.querySelector('.modal-backdrop') !== null")
            self.click_button(".modal-backdrop", "Delete")
            self.wait("document.querySelector(%s) === null"
                      % json.dumps(row_selector(copy_id)))
            self.wait("document.querySelectorAll('.search-list .row-wrap.search-row').length === 1")
            self.check("confirming search Delete removes only that result and keeps search open",
                       row_ids() == [needle_id]
                       and self.js("document.querySelector('.search-page') !== null")
                       and self.js("document.querySelector('.search-input').value") == "Needle",
                       row_ids())

            # Esc closes an upper dialog first and then search; the X also closes search.
            self.press_escape()
            self.wait("document.querySelector('.search-page') === null")
            self.check("Esc closes search", True)
            open_search()
            set_query("Needle")
            self.wait("document.querySelectorAll('.search-list .row-wrap.search-row').length === 1")
            self.click(row_selector(needle_id, " .swipe-action.delete"))
            self.wait("document.querySelector('.modal-backdrop') !== null")
            self.press_escape()
            self.wait("document.querySelector('.modal-backdrop') === null")
            self.check("Esc closes the confirmation first and keeps search open",
                       self.js("document.querySelector('.search-page') !== null"))
            self.press_escape()
            self.wait("document.querySelector('.search-page') === null")
            self.check("Esc then closes search", True)
            open_search()
            close_search()
            self.check("top-right X closes search", self.js(
                "document.querySelector('.search-page') === null"))

            # Empty the search-deleted copy from the trash so the later trash checks start clean.
            emptied = self.fetch_api("POST", "/api/v1/trash/empty", {})
            self.check("search test trash cleaned", emptied["status"] == 200, emptied)
            self.reload_app()
        self.run_step("search", search)

    def phase_locked_copy_trash(self):
        def locked_copy():
            self.pick_date(self.yesterday)
            self.wait("!!window.__rowForTitle('Old Done')")
            self.check("old completed row is locked",
                       self.js("""(() => {
                         const row = window.__rowForTitle('Old Done');
                         const done = row.querySelector('.row-done');
                         return done && done.disabled;
                       })()"""))
            actions = self.js("""(() => {
              const row = window.__rowForTitle('Old Done');
              return [...row.querySelectorAll('.swipe-action')].map(x => x.textContent.trim());
            })()""")
            self.check("locked row swipe has View, Copy, Delete",
                       actions == ["View", "Copy", "Delete"], actions)
            self.click(".row-wrap[data-todo-id=\"%d\"] .swipe-action.copy" % self.ids["Old Done"])
            self.wait("document.querySelector('.copy-dialog') !== null")
            self.click(".copy-dialog [data-action=copy]")
            self.wait("document.querySelector('.copy-dialog') === null")
            time.sleep(0.4)
            self.pick_date(self.today)
            self.wait("!!window.__rowForTitle('Old Done')")
            self.check("locked todo copied to today",
                       self.js("[...document.querySelectorAll('.day-list .row-title')].filter(x => x.textContent === 'Old Done').length") >= 1)
        self.run_step("locked row copy", locked_copy)

        def swipe_delete_trash_restore():
            gamma_id = self.ids["Gamma"]
            self.pick_date(self.today)
            self.wait("!!window.__rowForTitle('Gamma')")
            # Swipe left with pointer events.
            self.js("""(() => {
              const row = window.__rowForTitle('Gamma');
              const card = row.querySelector('.row-card');
              const rect = card.getBoundingClientRect();
              const opts = {bubbles: true, cancelable: true, pointerId: 7, pointerType: 'mouse',
                            button: 0, clientX: rect.left + rect.width - 20, clientY: rect.top + 20};
              card.dispatchEvent(new PointerEvent('pointerdown', opts));
              window.dispatchEvent(new PointerEvent('pointermove', Object.assign({}, opts, {
                clientX: opts.clientX - 60})));
              window.dispatchEvent(new PointerEvent('pointermove', Object.assign({}, opts, {
                clientX: opts.clientX - 160})));
              window.dispatchEvent(new PointerEvent('pointerup', Object.assign({}, opts, {
                clientX: opts.clientX - 160})));
            })()""")
            time.sleep(0.5)
            self.check("left swipe opens row actions",
                       self.js("window.__rowForTitle('Gamma').classList.contains('swipe-open')"))
            self.click(".row-wrap[data-todo-id=\"%d\"] .swipe-action.delete" % gamma_id)
            self.wait("document.querySelector('.modal-backdrop') !== null")
            self.click_button(".modal-backdrop", "Delete")
            self.wait("!window.__rowForTitle('Gamma')")
            self.check("deleted row leaves date view", True)
            self.open_trash_from_menu()
            trash_titles = self.js("[...document.querySelectorAll('.trash-page .trash-title')].map(x => x.textContent)")
            self.check("trash page lists deleted task", "Gamma" in trash_titles, trash_titles)
            self.js("window.__clickText('.trash-title', 'Gamma'); 1")
            self.wait("document.querySelector('.popover') !== null")
            self.js("window.__clickText('.popover .popover-item', 'Restore to today'); 1")
            time.sleep(0.5)
            self.check("restore brings task back",
                       self.js("document.querySelectorAll('.trash-page .trash-row').length") == 0
                       and "Gamma" in self.js("[...document.querySelectorAll('.day-list .row-title')].map(x => x.textContent)"))
            self.click(".trash-page .overlay-header .round-button")
            self.wait("document.querySelector('.trash-page') === null")

            # Delete again, open trash and clear all.
            self.click(".row-wrap[data-todo-id=\"%d\"] .swipe-action.delete" % gamma_id)
            self.wait("document.querySelector('.modal-backdrop') !== null")
            self.click_button(".modal-backdrop", "Delete")
            self.wait("!window.__rowForTitle('Gamma')")
            self.open_trash_from_menu()
            self.click(".trash-page .trash-clear-button")
            self.wait("document.querySelector('.modal-backdrop') !== null")
            self.click_button(".modal-backdrop", "Delete")
            time.sleep(0.4)
            self.check("clear all empties trash",
                       self.js("document.querySelectorAll('.trash-page .trash-row').length") == 0)
            self.click(".trash-page .overlay-header .round-button")
            self.wait("document.querySelector('.trash-page') === null")
        self.run_step("swipe, trash and restore", swipe_delete_trash_restore)

    def phase_drag_shortcuts_and_layout(self):
        def drag_reorder():
            alpha_id = self.ids["AlphaEdited"]
            if self.js("!!document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-view')" % alpha_id):
                self.click(".row-wrap[data-todo-id=\"%d\"] .row-title-line" % alpha_id)
                time.sleep(0.2)
            # Current order of today's tasks before the drag.
            before = self.js("[...document.querySelectorAll('.day-list .row-title')].map(x => x.textContent)")
            self.check("drag rows available including Beta and Office",
                       all(name in before for name in ("Beta", "Office")), before)
            self.check("Beta starts before Office", before.index("Beta") < before.index("Office"), before)
            self.js("""(async () => {
              const row = window.__rowForTitle('Beta');
              const card = row.querySelector('.row-card');
              const rect = card.getBoundingClientRect();
              const opts = {bubbles: true, cancelable: true, pointerId: 9, pointerType: 'mouse',
                            button: 0, clientX: rect.left + 80, clientY: rect.top + 20};
              card.dispatchEvent(new PointerEvent('pointerdown', opts));
              await new Promise(resolve => setTimeout(resolve, 650));
              for (const offset of [40, 100, 170, 240]) {
                window.dispatchEvent(new PointerEvent('pointermove', Object.assign({}, opts, {
                  clientY: opts.clientY + offset})));
                await new Promise(resolve => setTimeout(resolve, 50));
              }
              window.dispatchEvent(new PointerEvent('pointerup', Object.assign({}, opts, {
                clientY: opts.clientY + 240})));
            })()""")
            time.sleep(0.8)
            after = self.js("[...document.querySelectorAll('.day-list .row-title')].map(x => x.textContent)")
            self.check("long press drag changes the order", after != before, (before, after))
            server_order = self.js("""fetch('/api/v1/todos').then(r => r.json()).then(d =>
              d.todos.filter(t => !t.done).sort((a, b) => a.sortIndex - b.sortIndex || a.id - b.id)
                .map(t => t.title))""")
            self.check("dragged order saved on server",
                       server_order.index("Beta") > server_order.index("Office"), server_order)
        self.run_step("long press drag", drag_reorder)

        def sync_from_server():
            response = self.fetch_api("POST", "/api/v1/todos", {
                "title": "Synced", "dueDate": self.today.isoformat(),
            })
            self.check("external server change created", response["status"] == 200, response)
            # Server-side trash, title-pattern and AMap-key changes are fetched by Sync too.
            trash_task = self.fetch_api("POST", "/api/v1/todos", {
                "title": "Trash Sync", "dueDate": self.today.isoformat(),
            })
            self.check("external trash task created", trash_task["status"] == 200, trash_task)
            deleted = self.fetch_api("DELETE", "/api/v1/todos/%d" % trash_task["data"]["id"])
            self.check("external trash task deleted on server", deleted["status"] == 200, deleted)
            patterns = self.fetch_api("PUT", "/api/v1/patterns",
                                      {"patterns": ["Server One", "Server Two"]})
            self.check("server title patterns changed", patterns["status"] == 200, patterns)
            settings = self.fetch_api("PATCH", "/api/v1/settings", {
                "amapKey": "server-key", "amapSecret": "server-secret",
            })
            self.check("server AMap key changed", settings["status"] == 200, settings)

            self.click(".topbar-status")
            self.wait("!!window.__rowForTitle('Synced')", 10)
            self.check("Sync button pulls changes made on the server", True)
            self.wait("document.querySelector('.sync-result [data-key=newFromServer] .sync-result-count')?.textContent === '1'", 5)
            self.check("sync result shows one new event from server", True)
            self.wait("document.querySelector('.sync-result [data-key=trashFromServer] .sync-result-count')?.textContent === '1'", 5)
            self.wait("document.querySelector('.sync-result [data-key=patternsFromServer] .sync-result-count')?.textContent === '2'", 5)
            self.wait("document.querySelector('.sync-result [data-key=amapFromServer] .sync-result-count')?.textContent === '1'", 5)
            summary = self.js("""(() => {
              const out = {};
              for (const item of document.querySelectorAll('.sync-result .sync-result-item')) {
                out[item.dataset.key] = {
                  text: item.textContent.trim(), title: item.title,
                  aria: item.getAttribute('aria-label'),
                  icons: item.querySelectorAll('svg').length,
                };
              }
              return out;
            })()""")
            self.check("sync result summary shows trash, pattern and AMap changes from server",
                       {"newFromServer", "trashFromServer", "patternsFromServer",
                        "amapFromServer"} <= set(summary)
                       and "deletedServerToLocal" not in summary
                       and summary["newFromServer"]["title"] == "1 new from server"
                       and summary["trashFromServer"]["title"] == "1 trash change synced from server"
                       and summary["patternsFromServer"]["title"]
                       == "2 title pattern change synced from server"
                       and summary["amapFromServer"]["title"] == "1 AMap key change synced from server"
                       and all(summary[key]["aria"] == summary[key]["title"] for key in summary)
                       and all(summary[key]["icons"] == 2 for key in (
                           "trashFromServer", "patternsFromServer", "amapFromServer")),
                       summary)
            state = self.js("""(async () => {
              const mod = await import('/static/js/store.js');
              return {
                trash: mod.store.state.trash.map(item => item.title),
                patterns: mod.store.state.patterns,
                amapKey: mod.store.state.settings.amapKey,
                amapSecret: mod.store.state.settings.amapSecret,
              };
            })()""")
            self.check("Sync refresh fetches settings and updates trash, patterns and AMap key",
                       state["trash"] == ["Trash Sync"]
                       and state["patterns"] == ["Server One", "Server Two"]
                       and state["amapKey"] == "server-key"
                       and state["amapSecret"] == "server-secret", state)
        self.run_step("manual sync from server", sync_from_server)

        def removed_shortcuts():
            self.js("document.body.click(); window.__key('a', true); 1")
            time.sleep(0.2)
            self.check("Ctrl+A no longer opens the removed address list",
                       self.js("document.querySelector('.address-view') === null")
                       and self.js("document.querySelectorAll('.trash-page').length") == 0)
            self.js("window.__key('d', true); 1")
            time.sleep(0.2)
            self.check("Ctrl+D no longer opens the removed diary list",
                       self.js("document.querySelector('.diary-view') === null"))
            self.js("window.__key('t', true); 1")
            self.js("window.__key('m', true); 1")
            self.js("window.__key('e', true); 1")
            time.sleep(0.25)
            self.check("Ctrl+T / Ctrl+M / Ctrl+E no longer open trash, view or edit",
                       self.js("document.querySelector('.trash-page') === null")
                       and self.js("document.querySelector('.detail-page') === null")
                       and self.js("document.querySelector('.date-view').style.display") != "none")

            self.click(".row-wrap[data-todo-id=\"%d\"] .swipe-action.edit" % self.ids["Beta"])
            self.wait("document.querySelector('.detail-page') !== null")
            self.click(".detail-page .overlay-header .round-button:not(.primary)")
            self.wait("document.querySelector('.detail-page') === null")
            self.check("Close returns from the details page", True)
        self.run_step("removed keyboard shortcuts and Escape", removed_shortcuts)

        def layout():
            self.cdp.set_viewport(1024, 800, mobile=False, scale=1)
            self.wait("window.innerWidth === 1024", 5)
            self.wait("document.documentElement.scrollWidth <= window.innerWidth + 1", 5)
            self.wait("!!document.querySelector('.calendar') && "
                      "document.querySelector('.calendar').getBoundingClientRect().right "
                      "<= window.innerWidth + 1", 5)
            time.sleep(0.3)
            desktop = self.js("""(() => ({
              width: document.documentElement.scrollWidth, inner: window.innerWidth,
              calendar: !!document.querySelector('.calendar'),
              calendarWidth: document.querySelector('.calendar') ?
                document.querySelector('.calendar').getBoundingClientRect().width : 0,
            }))()""")
            self.check("desktop layout has no horizontal overflow and keeps a calendar",
                       desktop["width"] <= desktop["inner"] + 1
                       and desktop["calendar"] and desktop["calendarWidth"] < desktop["inner"],
                       desktop)
            self.screenshot("03-desktop-layout")
            self.cdp.set_viewport(360, 640, mobile=True, scale=2)
            self.wait("window.innerWidth === 360", 5)
            self.wait("document.documentElement.scrollWidth <= window.innerWidth + 1", 5)
            self.wait("document.querySelector('.calendar').getBoundingClientRect().right "
                      "<= window.innerWidth + 1", 5)
            time.sleep(0.3)
            narrow = self.js("""(() => ({
              width: document.documentElement.scrollWidth, inner: window.innerWidth,
              fab: !!document.querySelector('.fab') &&
                   getComputedStyle(document.querySelector('.fab')).display !== 'none',
            }))()""")
            self.check("narrow layout has no horizontal overflow and shows the add button",
                       narrow["width"] <= narrow["inner"] + 1 and narrow["fab"], narrow)
            self.screenshot("04-narrow-layout")
            self.cdp.set_viewport(420, 760, mobile=True, scale=2)
            self.wait("window.innerWidth === 420", 5)
            time.sleep(0.4)
        self.run_step("desktop and narrow layout", layout)

    def phase_removed_and_logout(self):
        def removed_features():
            bootstrap = self.fetch_api("GET", "/api/v1/bootstrap")["data"]
            settings = self.fetch_api("GET", "/api/v1/settings")["data"]
            self.check("bootstrap and settings have no test mode or language",
                       "testMode" not in bootstrap and "language" not in bootstrap.get("settings", {})
                       and "testMode" not in settings and "language" not in settings.get("settings", {}))
            for method, path in (("POST", "/api/v1/test-mode"),
                                 ("POST", "/api/v1/import/desktop"),
                                 ("POST", "/api/v1/auth/password")):
                response = self.fetch_api(method, path, {})
                self.check("removed endpoint %s returns 404" % path,
                           response["status"] == 404, response["status"])
        self.run_step("removed web features", removed_features)

        def logout_login():
            self.click("button.more-button")
            self.wait("document.querySelector('.popover') !== null")
            self.js("window.__clickText('.popover .popover-item', 'Log out'); 1")
            self.wait("document.querySelector('form.login-card') !== null")
            self.check("log out returns to the login screen", True)
            self.js("""(() => {
              const token = document.cookie;
              return !/ctod_session=/.test(token);
            })()""")
            self.login()
            self.install_helpers()
            self.check("logging in again works",
                       self.js("document.querySelector('.calendar .cal-cell.selected') !== null"))
            self.screenshot("05-after-relogin")
        self.run_step("logout and login", logout_login)


def main():
    test = WebUiTest()
    return test.run()


if __name__ == "__main__":
    sys.exit(main())
