"""QuickCart: a tiny shop with a cart, coupons, shipping rules and a checkout page.

All behaviour is plain HTML and JavaScript served from memory. The buggy version differs from the
clean one only at the places marked ``# DEFECT Dn``; labels.json says which criteria each breaks.
The defects are substituted into the page when it is built, so nothing in the served page tells a
reader which version it is.
"""

from __future__ import annotations

import argparse
import time

from evals.apps import common

PRODUCTS = [
    ("notebook", "Notebook", "$10.00"),
    ("pen", "Pen Set", "$4.50"),
    ("backpack", "Backpack", "$40.00"),
]

STYLE = """
body{font-family:system-ui,sans-serif;margin:0;color:#1c1c1c;background:#faf8f4}
header{background:#1f3a2e;color:#fff;padding:14px 24px}h1{margin:0;font-size:22px}
main{max-width:860px;margin:0 auto;padding:20px 24px;display:grid;gap:28px}
.product{border:1px solid #d6d0c4;border-radius:8px;padding:12px 14px;margin:0 0 10px;background:#fff}
.product h3{margin:0 0 4px}.price{margin:0 0 8px;font-weight:600}
input{padding:6px 8px;border:1px solid #9a9486;border-radius:4px;width:5em}
#coupon{width:10em}
button{padding:7px 14px;border:0;border-radius:4px;background:#1f3a2e;color:#fff;cursor:pointer}
button:disabled{background:#a9a597;cursor:not-allowed}
.error{color:#a4261c;margin:6px 0 0;min-height:1.2em}
#lines{list-style:none;padding:0;margin:0}
#lines li{display:flex;gap:12px;align-items:center;padding:6px 0;border-bottom:1px solid #e3dfd5}
#lines .line-name{flex:1}
#totals p{margin:4px 0}.grand{font-weight:700;font-size:18px}
#coupon-msg{min-height:1.2em;margin:6px 0}
"""

SHOP = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>QuickCart</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>__STYLE__</style></head>
<body>
<header><h1>QuickCart</h1></header>
<main>
<section aria-labelledby="products-h"><h2 id="products-h">Products</h2>
__PRODUCTS__
</section>
<section aria-labelledby="cart-h"><h2 id="cart-h">Your cart</h2>
<p id="empty">Your cart is empty</p>
<ul id="lines" aria-label="Cart lines"></ul>
<div id="totals" hidden>
<p>Subtotal: <span id="subtotal">$0.00</span></p>
<p>Discount: <span id="discount">$0.00</span></p>
<p>Shipping: <span id="shipping">$0.00</span></p>
<p class="grand">Total: <span id="total">$0.00</span></p>
</div>
<form id="coupon-form">
<label for="coupon">Coupon code</label>
<input id="coupon" type="text" autocomplete="off">
<button type="submit">Apply coupon</button>
</form>
<p id="coupon-msg" role="status"></p>
<button id="checkout" type="button" disabled>Checkout</button>
</section>
</main>
<script>
const PRODUCTS = {notebook: ["Notebook", 1000], pen: ["Pen Set", 450], backpack: ["Backpack", 4000]};
const QTY_MAX = __QTY_MAX__;
const QTY_MESSAGE = "Quantity must be between 1 and 10";
const $ = (id) => document.getElementById(id);
const money = (cents) => "$" + (cents / 100).toFixed(2);
const read = (key, fallback) => { try { return JSON.parse(sessionStorage.getItem(key)) ?? fallback; } catch (e) { return fallback; } };
let cart = read("cart", []);
let coupon = read("coupon", null);
const save = () => { sessionStorage.setItem("cart", JSON.stringify(cart)); sessionStorage.setItem("coupon", JSON.stringify(coupon)); };

function subtotalCents() {
  return __SUBTOTAL__;
}

function render() {
  const lines = $("lines");
  lines.innerHTML = "";
  cart.forEach((line) => {
    const [name, cents] = PRODUCTS[line.id];
    const li = document.createElement("li");
    const label = document.createElement("span");
    label.className = "line-name";
    label.textContent = name + " × " + line.qty;
    const total = document.createElement("span");
    total.className = "line-total";
    total.textContent = money(cents * line.qty);
    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "Remove";
    remove.setAttribute("aria-label", "Remove " + name);
    remove.addEventListener("click", () => { cart = cart.filter((l) => l.id !== line.id); save(); render(); });
    li.append(label, total, remove);
    lines.append(li);
  });
  const has = cart.length > 0;
  $("empty").hidden = has;
  $("totals").hidden = !has;
  $("checkout").disabled = !has;
  const subtotal = subtotalCents();
  const discount = coupon === "SAVE10" ? Math.round(subtotal * 0.1) : 0;
  const shipping = has && !(__FREE_SHIPPING__) ? 500 : 0;
  $("subtotal").textContent = money(subtotal);
  $("discount").textContent = discount ? "-" + money(discount) : money(0);
  $("shipping").textContent = money(shipping);
  $("total").textContent = money(subtotal - discount + shipping);
}

document.querySelectorAll(".product").forEach((card) => {
  const input = card.querySelector("[data-qty]");
  const error = card.querySelector("[data-error]");
  card.querySelector("[data-add]").addEventListener("click", () => {
    const text = input.value.trim();
    const qty = /^[0-9]+$/.test(text) ? Number(text) : NaN;
    if (Number.isNaN(qty) || qty < 1 || qty > QTY_MAX) { error.textContent = QTY_MESSAGE; return; }
    error.textContent = "";
    const id = card.dataset.id;
    const existing = cart.find((l) => l.id === id);
    if (existing) { existing.qty += qty; } else { cart.push({id: id, qty: qty}); }
    save();
    render();
  });
});

$("coupon-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const code = $("coupon").value.trim().toUpperCase();
  if (code === "SAVE10") {
    coupon = "SAVE10";
    $("coupon-msg").textContent = "Coupon SAVE10 applied: 10% off";
  } else {
    coupon = null;
    $("coupon-msg").textContent = "__INVALID_COUPON_MESSAGE__";
  }
  save();
  render();
});

$("checkout").addEventListener("click", () => {
  if (!cart.length) { return; }
  const seq = Number(sessionStorage.getItem("orderSeq") || 1001);
  sessionStorage.setItem("orderSeq", String(seq + 1));
  cart = [];
  coupon = null;
  save();
  window.location.href = "__CONFIRM_PATH__?order=QC-" + seq;
});

render();
</script>
</body></html>
"""

CONFIRMATION = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Order confirmed - QuickCart</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>__STYLE__</style></head>
<body>
<header><h1>QuickCart</h1></header>
<main>
<section>
<h2 id="status">Order confirmed</h2>
<p>Order number: <strong id="order"></strong></p>
<p><a href="/">Back to the shop</a></p>
</section>
</main>
<script>
const order = new URLSearchParams(window.location.search).get("order") || "";
if (/^QC-[0-9]{4,}$/.test(order)) {
  document.getElementById("order").textContent = order;
} else {
  document.getElementById("status").textContent = "No order found";
  document.getElementById("order").textContent = "none";
}
</script>
</body></html>
"""


def _product_cards() -> str:
    cards = []
    for pid, name, price in PRODUCTS:
        cards.append(
            f'<article class="product" data-id="{pid}" aria-label="{name}">'
            f'<h3>{name}</h3><p class="price">{price}</p>'
            f'<label for="qty-{pid}">Quantity</label> '
            f'<input id="qty-{pid}" type="text" inputmode="numeric" value="1" data-qty '
            f'aria-label="Quantity for {name}"> '
            f'<button type="button" data-add aria-label="Add {name} to cart">Add to cart</button>'
            f'<p class="error" role="alert" data-error></p></article>'
        )
    return "\n".join(cards)


def build(buggy: bool) -> dict[str, common.Page]:
    qty_max = "11" if buggy else "10"  # DEFECT D1: a quantity of 11 is accepted
    subtotal = (
        # DEFECT D2: lines after the first are counted once, whatever their quantity
        "cart.reduce((sum, l, i) => sum + PRODUCTS[l.id][1] * (i === 0 ? l.qty : 1), 0)"
        if buggy
        else "cart.reduce((sum, l) => sum + PRODUCTS[l.id][1] * l.qty, 0)"
    )
    # DEFECT D4: a subtotal of exactly $50.00 is charged shipping
    free_shipping = "subtotal > 5000" if buggy else "subtotal >= 5000"
    # DEFECT D3: an unknown coupon code gets no message at all
    invalid_message = "" if buggy else "Invalid coupon code"
    # DEFECT D5: checkout sends the browser to a page that does not exist
    confirm_path = "/confirm" if buggy else "/confirmation"

    shop = (
        SHOP.replace("__STYLE__", STYLE)
        .replace("__PRODUCTS__", _product_cards())
        .replace("__QTY_MAX__", qty_max)
        .replace("__SUBTOTAL__", subtotal)
        .replace("__FREE_SHIPPING__", free_shipping)
        .replace("__INVALID_COUPON_MESSAGE__", invalid_message)
        .replace("__CONFIRM_PATH__", confirm_path)
    )
    return {
        "/": common.html(shop),
        "/confirmation": common.html(CONFIRMATION.replace("__STYLE__", STYLE)),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve QuickCart locally for manual checks.")
    parser.add_argument("--buggy", action="store_true", help="serve the version with defects")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    running = common.start(build(args.buggy), port=args.port)
    print(f"QuickCart ({'buggy' if args.buggy else 'clean'}) at {running.url}  (Ctrl+C to stop)")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        running.close()


if __name__ == "__main__":
    main()
