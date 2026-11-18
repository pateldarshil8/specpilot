"""ShelfLife: a small library catalogue with loans and an overdue-fine calculator.

This is the held-out benchmark app: it is never used to tune SpecPilot's prompts. The defects are
substituted into the page when it is built (see the ``# DEFECT Dn`` markers), so the served page
carries no flag that says which version it is. labels.json maps each defect to the criteria it
breaks.
"""

from __future__ import annotations

import argparse
import time

from evals.apps import common

CATALOG = """
<section aria-labelledby="find-h"><h2 id="find-h">Catalogue</h2>
<div class="field"><label for="search">Search by title</label>
<input id="search" type="text" autocomplete="off"></div>
<p id="none" hidden>No books found</p>
<div id="books"></div>
<p><a href="/fines">Overdue fines</a></p>
</section>
<section aria-labelledby="loans-h"><h2 id="loans-h">My loans</h2>
<p id="msg" class="error" role="alert"></p>
<p id="no-loans">You have no loans</p>
<ul id="loans" aria-label="My loans"></ul>
</section>
"""

CATALOG_SCRIPT = """
const BOOKS = [
  {id: "garden", title: "The Silent Garden", author: "Mara Quinn", copies: 2},
  {id: "river", title: "River of Glass", author: "Tomas Reyes", copies: 1},
  {id: "atlas", title: "Atlas of Small Things", author: "Ines Park", copies: 3},
  {id: "trains", title: "Night Trains", author: "Colm Hart", copies: 0},
  {id: "lanterns", title: "Paper Lanterns", author: "Yuki Mori", copies: 4},
];
const LIMIT = __LIMIT__;
const $ = (id) => document.getElementById(id);
let loans = [];

function render() {
  const query = $("search").value.trim();
  const shown = BOOKS.filter((b) => __MATCH__);
  const box = $("books");
  box.innerHTML = "";
  shown.forEach((b) => {
    const card = document.createElement("article");
    card.className = "book";
    card.dataset.id = b.id;
    const info = document.createElement("div");
    info.innerHTML = "<strong></strong> by <span class='author'></span> <span class='copies'></span>";
    info.querySelector("strong").textContent = b.title;
    info.querySelector(".author").textContent = b.author;
    info.querySelector(".copies").textContent = "Available: " + b.copies;
    const button = document.createElement("button");
    button.type = "button";
    button.setAttribute("aria-label", "Borrow " + b.title);
    button.textContent = b.copies > 0 ? "Borrow" : "Unavailable";
    button.disabled = b.copies === 0;
    button.addEventListener("click", () => borrow(b));
    card.append(info, button);
    box.append(card);
  });
  $("none").hidden = __NONE_HIDDEN__;
  const list = $("loans");
  list.innerHTML = "";
  loans.forEach((b) => {
    const li = document.createElement("li");
    const label = document.createElement("span");
    label.className = "grow";
    label.textContent = b.title + " \\u2014 Due in 14 days";
    const back = document.createElement("button");
    back.type = "button";
    back.textContent = "Return";
    back.setAttribute("aria-label", "Return " + b.title);
    back.addEventListener("click", () => giveBack(b));
    li.append(label, back);
    list.append(li);
  });
  $("no-loans").hidden = loans.length > 0;
}

function borrow(b) {
  $("msg").textContent = "";
  if (loans.length >= LIMIT) { $("msg").textContent = "Loan limit reached (3 books)"; return; }
  if (b.copies === 0 || loans.includes(b)) { return; }
  b.copies -= 1;
  loans.push(b);
  render();
}

function giveBack(b) {
  loans = loans.filter((x) => x !== b);
  __RETURN_COPIES__
  $("msg").textContent = "";
  render();
}

$("search").addEventListener("input", render);
render();
"""

FINES = """
<section aria-labelledby="fine-h"><h2 id="fine-h">Overdue fines</h2>
<form id="fine-form" class="field">
<label for="days">Days overdue</label>
<input id="days" type="number" min="0" value="0">
<div><button type="submit">Calculate fine</button></div>
</form>
<p>Fine: <strong id="fine">$0.00</strong></p>
<p><a href="/">Back to the catalogue</a></p>
</section>
"""

FINES_SCRIPT = """
const $ = (id) => document.getElementById(id);
$("fine-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const days = Math.max(0, Number($("days").value) || 0);
  const cents = __FINE_CENTS__;
  $("fine").textContent = "$" + (cents / 100).toFixed(2);
});
"""


def build(buggy: bool) -> dict[str, common.Page]:
    # DEFECT D1: the search only matches when the capitalisation is the same
    match = (
        "b.title.includes(query)"
        if buggy
        else "b.title.toLowerCase().includes(query.toLowerCase())"
    )
    # DEFECT D2: returning a book does not put its copy back on the shelf
    return_copies = "" if buggy else "b.copies += 1;"
    # DEFECT D3: the fine has no upper limit
    fine_cents = "days * 25" if buggy else "Math.min(days * 25, 500)"

    # DEFECT D4: a fourth loan is allowed (the limit is off by one)
    limit = "4" if buggy else "3"
    # DEFECT D5: a search with no match shows nothing, not "No books found"
    none_hidden = "true" if buggy else "shown.length > 0"

    catalog_script = (
        CATALOG_SCRIPT.replace("__MATCH__", match)
        .replace("__RETURN_COPIES__", return_copies)
        .replace("__LIMIT__", limit)
        .replace("__NONE_HIDDEN__", none_hidden)
    )
    fines_script = FINES_SCRIPT.replace("__FINE_CENTS__", fine_cents)
    return {
        "/": common.html(common.shell("ShelfLife", CATALOG, catalog_script)),
        "/fines": common.html(common.shell("ShelfLife: overdue fines", FINES, fines_script)),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve ShelfLife locally for manual checks.")
    parser.add_argument("--buggy", action="store_true", help="serve the version with defects")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    running = common.start(build(args.buggy), port=args.port)
    print(f"ShelfLife ({'buggy' if args.buggy else 'clean'}) at {running.url}  (Ctrl+C to stop)")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        running.close()


if __name__ == "__main__":
    main()
