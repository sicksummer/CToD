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

from ctod.platform.web.accounts import Accounts
from web_cdp import CDP

LINK = "\U0001F517"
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
        accounts = Accounts(self.data_dir)
        accounts.create_user("alice", "1")
        accounts.close()
        self.port = free_port()
        self.server = subprocess.Popen(
            [sys.executable, str(ROOT / "web_server.py"), "--host", "127.0.0.1",
             "--port", str(self.port), "--data-dir", str(self.data_dir)],
            cwd=str(ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
        )
        self.cdp = None
        self.today = date.today()
        self.yesterday = self.today - timedelta(days=1)
        self.old_day = self.today - timedelta(days=2)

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
        yesterday = self.yesterday.isoformat()
        old_day = self.old_day.isoformat()
        seeds = [
            {"title": "Alpha", "notes": "alpha notes", "dueDate": today},
            {"title": "Beta", "dueDate": today},
            {"title": "Gamma", "dueDate": today},
            {"title": "Done Today", "dueDate": today},
            {"title": "Old Done", "notes": "old note", "dueDate": yesterday},
            {"title": "Office", "location": "Main Street 1", "address": True, "dueDate": today},
            {"title": "No Place", "address": True, "dueDate": today},
            {"title": "Diary Old", "dueDate": old_day, "diary": True},
            {"title": "Diary New", "dueDate": today, "diary": True},
        ]
        ids = {}
        for seed in seeds:
            response = self.fetch_api("POST", "/api/v1/todos", seed)
            assert response["status"] == 200, response
            ids[seed["title"]] = response["data"]["id"]
        assert self.fetch_api("POST", "/api/v1/todos/%d/done" % ids["Done Today"],
                              {"done": True})["status"] == 200
        assert self.fetch_api("POST", "/api/v1/todos/%d/done" % ids["Old Done"],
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
                       items == ["Address list", "Diary list", "Trash", "AMap key\u2026", "About", "Log out"],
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
            todo = self.get_todo(alpha_id)
            self.check("server remembers collapsed state", todo["expanded"] is False, todo.get("expanded"))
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

        def insert_and_open_link():
            self.click(".row-wrap[data-todo-id=\"%d\"] .swipe-action.edit" % alpha_id)
            self.wait("document.querySelector('.detail-page .notes-editor') !== null")
            self.js("""(() => {
              const ed = document.querySelector('.detail-page .notes-editor');
              ed.focus();
              document.execCommand('selectAll');
              document.execCommand('insertText', false, 'hello ');
            })()""")
            self.click(".detail-page .notes-tool-button")
            self.wait("document.querySelector('.link-dialog input') !== null")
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
            self.check("notes link inserts link icon with href",
                       editor["text"] == "hello " + LINK and editor["href"] == "example.com"
                       and editor["anchor"] == LINK, editor)
            self.click(".detail-page .round-button.primary")
            self.wait("document.querySelector('.detail-page') === null")
            self.wait("document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-view a.notes-link') !== null" % alpha_id)
            self.js("window.__opened = []; 1")
            self.click(".row-wrap[data-todo-id=\"%d\"] .notes-view a.notes-link" % alpha_id)
            self.wait("document.querySelector('.link-copy-dialog') !== null")
            dialog = self.js("""(() => {
              const d = document.querySelector('.link-copy-dialog');
              return {content: d.querySelector('.link-copy-content').textContent,
                      buttons: [...d.querySelectorAll('.dialog-button')].map(b => b.textContent.trim())};
            })()""")
            self.check("list link opens details with Copy, Goto and Close",
                       dialog["content"] == "example.com"
                       and dialog["buttons"] == ["Copy", "Goto", "Close"], dialog)
            self.click_button(".link-copy-dialog", "Goto")
            time.sleep(0.3)
            opened = self.js("window.__opened")
            self.check("Goto opens the link as a web address",
                       "https://example.com" in opened, opened)
            self.check("link dialog closes after Goto",
                       self.js("document.querySelector('.link-copy-dialog') === null"))
            self.click(".row-wrap[data-todo-id=\"%d\"] .notes-view a.notes-link" % alpha_id)
            self.wait("document.querySelector('.link-copy-dialog') !== null")
            self.click_button(".link-copy-dialog", "Copy")
            time.sleep(0.3)
            self.check("Copy closes link dialog",
                       self.js("document.querySelector('.link-copy-dialog') === null"))

            # Editing: selected link icon or Ctrl+click shows Copy only.
            self.click(".row-wrap[data-todo-id=\"%d\"] .swipe-action.edit" % alpha_id)
            self.wait("document.querySelector('.detail-page .notes-editor a.notes-link') !== null")
            self.js("""(() => {
              const a = document.querySelector('.detail-page .notes-editor a.notes-link');
              const range = document.createRange();
              range.selectNodeContents(a);
              const sel = window.getSelection();
              sel.removeAllRanges();
              sel.addRange(range);
              a.closest('.notes-editor').focus();
              document.querySelector('.detail-page .notes-tool-button').click();
            })()""")
            self.wait("document.querySelector('.link-copy-dialog') !== null")
            buttons = self.js("[...document.querySelectorAll('.link-copy-dialog .dialog-button')].map(b => b.textContent.trim())")
            self.check("editing selected link shows Copy only",
                       buttons == ["Copy", "Close"], buttons)
            self.click_button(".link-copy-dialog", "Close")
            time.sleep(0.2)
            self.js("""(() => {
              const a = document.querySelector('.detail-page .notes-editor a.notes-link');
              a.dispatchEvent(new MouseEvent('click', {bubbles: true, ctrlKey: true}));
            })()""")
            self.wait("document.querySelector('.link-copy-dialog') !== null")
            buttons = self.js("[...document.querySelectorAll('.link-copy-dialog .dialog-button')].map(b => b.textContent.trim())")
            self.check("Ctrl+click in editor shows Copy only", buttons == ["Copy", "Close"], buttons)
            self.click_button(".link-copy-dialog", "Close")
            time.sleep(0.2)

            # Number and icon toolbars insert content at the cursor.
            self.click(".detail-page .notes-tool-button:nth-of-type(2)")
            self.wait("document.querySelector('.emoji-popover') !== null")
            self.click(".emoji-popover .emoji-button")
            self.click(".detail-page .notes-tool-button:nth-of-type(3)")
            self.wait("document.querySelector('.emoji-popover') !== null")
            self.click(".emoji-popover .emoji-button")
            editor_text = self.js("document.querySelector('.detail-page .notes-editor').textContent")
            self.check("number and icon buttons insert emoji",
                       "\u0030\ufe0f\u20e3" in editor_text and "\U0001F4CC" in editor_text,
                       editor_text)
        self.run_step("links, numbers and icons", insert_and_open_link)

        def image_and_viewer():
            # The detail page is still open from the previous step.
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
            self.wait("document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-view img') !== null" % alpha_id)
            self.check("uploaded image saved with the task", True)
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
        self.run_step("image upload and viewer", image_and_viewer)

    def phase_lists(self):
        def address_list():
            self.click("button.more-button")
            self.wait("document.querySelector('.popover') !== null")
            self.js("window.__clickText('.popover .popover-item', 'Address list'); 1")
            self.wait("document.querySelector('.address-view') !== null")
            title = self.js("document.querySelector('.topbar-title').textContent")
            self.check("address list opens with title", title == "Address list" and
                       self.js("document.querySelector('.address-view').style.display") != "none")
            titles = self.js("[...document.querySelectorAll('.address-list .row-title')].map(x => x.textContent)")
            self.check("address list has only address entries",
                       set(titles) == {"Office", "No Place"}, titles)
            office_id = self.ids["Office"]
            no_place_id = self.ids["No Place"]
            self.check("address with location has navigate button",
                       self.js("!!document.querySelector('.row-wrap[data-todo-id=\"%d\"] .navigate-button')" % office_id)
                       and not self.js("!!document.querySelector('.row-wrap[data-todo-id=\"%d\"] .navigate-button')" % no_place_id))
            expanded_before = self.js("""(() => {
              const row = document.querySelector('.row-wrap[data-todo-id="%d"]');
              return !!(row.querySelector('.row-details'));
            })()""" % office_id)
            self.js("window.__opened = []; 1")
            self.click(".row-wrap[data-todo-id=\"%d\"] .navigate-button" % office_id)
            time.sleep(0.6)
            opened = self.js("window.__opened.filter(x => x !== '')")
            self.check("navigation arrow opens AMap link",
                       any("amap.com" in url for url in opened), opened)
            expanded_after = self.js("""(() => {
              const row = document.querySelector('.row-wrap[data-todo-id="%d"]');
              return !!(row.querySelector('.row-details'));
            })()""" % office_id)
            self.check("clicking navigation does not collapse address row",
                       expanded_before == expanded_after)

            self.click("button.fab")
            self.wait("document.querySelector('.detail-page') !== null")
            self.check("new address hides type card and shows location",
                       self.js("document.querySelector('.detail-page .type-card').style.display") == "none"
                       and self.js("!!document.querySelector('.detail-page .location-input')"))
            self.set_value(".detail-page .title-input", "New Place")
            self.set_value(".detail-page .location-input", "Park Avenue")
            self.click(".detail-page .round-button.primary")
            self.wait("document.querySelector('.detail-page') === null")
            self.wait("!!window.__rowForTitle('New Place')")
            self.check("new address appears in the list", True)
            self.click("button.round-icon-button")
            self.wait("document.querySelector('.date-view') !== null")
        self.run_step("address list", address_list)

        def diary_list():
            self.click("button.more-button")
            self.wait("document.querySelector('.popover') !== null")
            self.js("window.__clickText('.popover .popover-item', 'Diary list'); 1")
            self.wait("document.querySelector('.diary-view') !== null")
            titles = self.js("[...document.querySelectorAll('.diary-list .row-title')].map(x => x.textContent)")
            self.check("diary list sorted by diary day newest first",
                       titles == ["Diary New", "Diary Old"], titles)
            old_row = self.js("""(() => {
              const row = window.__rowForTitle('Diary Old');
              const col = row.querySelector('.diary-col');
              return col ? {main: col.querySelector('.time-main').textContent,
                            end: col.querySelector('.time-end').textContent} : null;
            })()""")
            self.check("diary row shows day and 00:00 for another day",
                       old_row is not None and old_row["end"] == "00:00", old_row)
            self.click("button.fab")
            self.wait("document.querySelector('.detail-page') !== null")
            self.check("new diary hides type card and has date only",
                       self.js("document.querySelector('.detail-page .type-card').style.display") == "none"
                       and self.js("!!document.querySelector('.detail-page .date-section')")
                       and self.js("document.querySelector('.detail-page .repeat-section').style.display") == "none")
            self.set_value(".detail-page .title-input", "New Diary")
            self.click(".detail-page .round-button.primary")
            self.wait("document.querySelector('.detail-page') === null")
            self.wait("!!window.__rowForTitle('New Diary')")
            self.check("new diary appears in diary list", True)
            self.click("button.round-icon-button")
            self.wait("document.querySelector('.date-view') !== null")
        self.run_step("diary list", diary_list)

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
            self.js("window.__key('t', true); 1")
            self.wait("document.querySelector('.trash-page') !== null")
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
            self.js("window.__key('t', true); 1")
            self.wait("document.querySelector('.trash-page') !== null")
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
            # Current order of today's tasks before the drag.
            before = self.js("[...document.querySelectorAll('.day-list .row-title')].map(x => x.textContent)")
            self.check("three task rows available for drag",
                       all(name in before for name in ("Alpha edited", "Beta")), before)
            self.js("""(async () => {
              const row = window.__rowForTitle('Alpha edited');
              const card = row.querySelector('.row-card');
              const rect = card.getBoundingClientRect();
              const opts = {bubbles: true, cancelable: true, pointerId: 9, pointerType: 'mouse',
                            button: 0, clientX: rect.left + 80, clientY: rect.top + 20};
              card.dispatchEvent(new PointerEvent('pointerdown', opts));
              await new Promise(resolve => setTimeout(resolve, 650));
              for (const offset of [40, 90, 150, 200]) {
                window.dispatchEvent(new PointerEvent('pointermove', Object.assign({}, opts, {
                  clientY: opts.clientY + offset})));
                await new Promise(resolve => setTimeout(resolve, 50));
              }
              window.dispatchEvent(new PointerEvent('pointerup', Object.assign({}, opts, {
                clientY: opts.clientY + 200})));
            })()""")
            time.sleep(0.8)
            after = self.js("[...document.querySelectorAll('.day-list .row-title')].map(x => x.textContent)")
            self.check("long press drag changes the order", after != before, (before, after))
            server_order = self.js("fetch('/api/v1/todos').then(r => r.json()).then(d => d.todos.filter(t => t.title === 'Alpha edited' || t.title === 'Beta').map(t => [t.title, t.sortIndex]))")
            self.check("dragged order saved on server",
                       any(title == "Alpha edited" and int(sort_index) > 1
                           for title, sort_index in server_order), server_order)
        self.run_step("long press drag", drag_reorder)

        def shortcuts():
            self.js("document.body.click(); window.__key('a', true); 1")
            self.wait("document.querySelector('.address-view') !== null")
            self.check("Ctrl+A opens address list",
                       self.js("document.querySelector('.address-view').style.display") != "none")
            self.js("window.__key('Escape', false); 1")
            self.wait("document.querySelector('.address-view').style.display === 'none'")
            self.check("Escape returns to date view", True)
            self.js("window.__key('d', true); 1")
            self.wait("document.querySelector('.diary-view') !== null")
            self.check("Ctrl+D opens diary list",
                       self.js("document.querySelector('.diary-view').style.display") != "none")
            self.js("window.__key('Escape', false); 1")
            self.wait("document.querySelector('.diary-view').style.display === 'none'")
            self.js("window.__key('t', true); 1")
            self.wait("document.querySelector('.trash-page') !== null")
            self.check("Ctrl+T opens trash", True)
            self.js("window.__key('t', true); 1")
            time.sleep(0.2)
            self.check("Ctrl+T does not duplicate trash",
                       self.js("document.querySelectorAll('.trash-page').length") == 1)
            self.js("window.__key('Escape', false); 1")
            self.wait("document.querySelector('.trash-page') === null")
            self.js("window.__key('m', true); 1")
            time.sleep(0.2)
            self.check("Ctrl+M shows date view",
                       self.js("document.querySelector('.date-view').style.display") != "none")

            # Ctrl+E edits the hovered row; shortcuts are off in the detail page.
            self.js("""(() => {
              const row = window.__rowForTitle('Beta');
              row.dispatchEvent(new PointerEvent('pointerenter', {bubbles: false}));
            })()""")
            time.sleep(0.2)
            self.js("window.__key('e', true); 1")
            self.wait("document.querySelector('.detail-page') !== null")
            self.check("Ctrl+E opens hovered row",
                       self.js("document.querySelector('.detail-page .title-input').value") == "Beta")
            self.js("window.__key('a', true); 1")
            time.sleep(0.2)
            self.check("view shortcuts are off while editing",
                       self.js("document.querySelector('.address-view').style.display") == "none")
            self.js("window.__key('Escape', false); 1")
            self.wait("document.querySelector('.detail-page') === null")
            self.check("Escape closes details page", True)
        self.run_step("keyboard shortcuts", shortcuts)

        def layout():
            self.cdp.set_viewport(1024, 800, mobile=False, scale=1)
            time.sleep(0.6)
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
            time.sleep(0.6)
            narrow = self.js("""(() => ({
              width: document.documentElement.scrollWidth, inner: window.innerWidth,
              fab: !!document.querySelector('.fab') &&
                   getComputedStyle(document.querySelector('.fab')).display !== 'none',
            }))()""")
            self.check("narrow layout has no horizontal overflow and shows the add button",
                       narrow["width"] <= narrow["inner"] + 1 and narrow["fab"], narrow)
            self.screenshot("04-narrow-layout")
            self.cdp.set_viewport(420, 760, mobile=True, scale=2)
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
