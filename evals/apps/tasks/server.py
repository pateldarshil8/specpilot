"""TaskBoard: a small to-do list with filters, a counter and local persistence.

The defects are substituted into the page when it is built (see the ``# DEFECT Dn`` markers), so
the served page carries no flag that says which version it is. labels.json maps each defect to the
criteria it breaks.
"""

from __future__ import annotations

import argparse
import time

from evals.apps import common

BODY = """
<section aria-labelledby="add-h"><h2 id="add-h">Add a task</h2>
<form id="add-form" class="field">
<label for="title">Task title</label>
<input id="title" type="text" autocomplete="off">
<p id="error" class="error" role="alert"></p>
<div><button type="submit">Add task</button></div>
</form></section>
<section aria-labelledby="list-h"><h2 id="list-h">Your tasks</h2>
<p id="count" role="status">0 open</p>
<div id="filters" role="group" aria-label="Filter tasks">
<button type="button" data-filter="all" aria-pressed="true">All</button>
<button type="button" data-filter="active" aria-pressed="false">Active</button>
<button type="button" data-filter="done" aria-pressed="false">Done</button>
</div>
<ul id="tasks" aria-label="Tasks"></ul>
<p id="empty">No tasks yet</p>
__CLEAR_BUTTON__
</section>
"""

SCRIPT = """
const TOO_LONG = "Title must be 60 characters or fewer";
const REQUIRED = "Task title is required";
const $ = (id) => document.getElementById(id);
const read = () => { try { return JSON.parse(localStorage.getItem("tasks")) || []; } catch (e) { return []; } };
let tasks = read();
let nextId = tasks.reduce((m, t) => Math.max(m, t.id), 0) + 1;
let filter = "all";
const save = () => { try { localStorage.setItem("tasks", JSON.stringify(tasks)); } catch (e) {} };

function render() {
  const list = $("tasks");
  list.innerHTML = "";
  const visible = tasks.filter((t) => filter === "all" ? true : filter === "active" ? !t.done : __DONE_TEST__);
  visible.forEach((t) => {
    const li = document.createElement("li");
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = t.done;
    box.setAttribute("aria-label", "Complete " + t.title);
    box.addEventListener("change", () => { t.done = box.checked; save(); render(); });
    const name = document.createElement("span");
    name.className = "grow title";
    name.textContent = t.title;
    li.append(box, name);
    if (t.done) {
      const badge = document.createElement("span");
      badge.className = "badge";
      badge.textContent = "Done";
      li.append(badge);
    }
    const del = document.createElement("button");
    del.type = "button";
    del.textContent = "Delete";
    del.setAttribute("aria-label", "Delete " + t.title);
    del.addEventListener("click", () => { tasks = tasks.filter((x) => x.id !== t.id); save(); render(); });
    li.append(del);
    list.append(li);
  });
  $("empty").hidden = visible.length > 0;
  $("count").textContent = __OPEN_COUNT__ + " open";
  document.querySelectorAll("[data-filter]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.filter === filter)));
}

$("add-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const title = __READ_TITLE__;
  if (title === "") { $("error").textContent = REQUIRED; return; }
  if (__TOO_LONG_TEST__) { $("error").textContent = TOO_LONG; return; }
  $("error").textContent = "";
  tasks.push({id: nextId++, title: title, done: false});
  $("title").value = "";
  save();
  render();
});

document.querySelectorAll("[data-filter]").forEach((b) => b.addEventListener("click", () => { filter = b.dataset.filter; render(); }));
const clear = document.getElementById("clear");
if (clear) { clear.addEventListener("click", () => { tasks = tasks.filter((t) => !t.done); save(); render(); }); }
render();
"""


def build(buggy: bool) -> dict[str, common.Page]:
    # DEFECT D1: a title made only of spaces is accepted
    read_title = "$('title').value" if buggy else "$('title').value.trim()"
    # DEFECT D2: a title of exactly 60 characters is rejected
    too_long = "title.length >= 60" if buggy else "title.length > 60"
    # DEFECT D3: the open counter counts every task, finished or not
    open_count = "tasks.length" if buggy else "tasks.filter((t) => !t.done).length"
    # DEFECT D4: the Done filter lists the tasks that are not done
    done_test = "!t.done" if buggy else "t.done"
    # DEFECT D5: there is no Clear completed button
    clear_button = "" if buggy else '<button id="clear" type="button">Clear completed</button>'

    body = BODY.replace("__CLEAR_BUTTON__", clear_button)
    script = (
        SCRIPT.replace("__READ_TITLE__", read_title)
        .replace("__TOO_LONG_TEST__", too_long)
        .replace("__OPEN_COUNT__", open_count)
        .replace("__DONE_TEST__", done_test)
    )
    return {"/": common.html(common.shell("TaskBoard", body, script))}


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve TaskBoard locally for manual checks.")
    parser.add_argument("--buggy", action="store_true", help="serve the version with defects")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    running = common.start(build(args.buggy), port=args.port)
    print(f"TaskBoard ({'buggy' if args.buggy else 'clean'}) at {running.url}  (Ctrl+C to stop)")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        running.close()


if __name__ == "__main__":
    main()
