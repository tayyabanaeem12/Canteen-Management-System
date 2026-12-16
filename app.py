"""Campus Canteen Billing System - web version (run: python app.py, open http://localhost:5000).

Billing logic and data files are shared with canteen.py (menu.json, sales.csv, sales_summary.txt).
"""
import os
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from flask import Flask, abort, flash, redirect, render_template, request, send_file, url_for
from jinja2 import DictLoader
from rich.console import Console

os.chdir(Path(__file__).resolve().parent)  # data files live next to this script

import canteen  # noqa: E402

app = Flask(__name__)
app.secret_key = "campus-canteen-local"

ICONS = [("biryani", "🍛"), ("rice", "🍛"), ("burger", "🍔"), ("samosa", "🥟"), ("pakora", "🥟"),
         ("roll", "🌯"), ("wrap", "🌯"), ("fries", "🍟"), ("chai", "☕"), ("tea", "☕"), ("coffee", "☕"),
         ("drink", "🥤"), ("juice", "🧃"), ("water", "💧"), ("pizza", "🍕"), ("sandwich", "🥪"),
         ("cake", "🍰"), ("ice", "🍨"), ("noodle", "🍜"), ("soup", "🍲"), ("egg", "🍳")]
FILLS = ["#DDF3C4", "#FFD9C7", "#E6DDFC", "#FFF0B8", "#FFD6E3", "#D7E6FF"]


def icon_for(name):
    low = name.lower()
    return next((icon for key, icon in ICONS if key in low), "🍽️")


def menu_cards(menu):
    return [{"code": code, "name": item["name"], "price": item["price"], "icon": icon_for(item["name"]),
             "fill": FILLS[i % len(FILLS)]} for i, (code, item) in enumerate(menu.items())]


def summarize(rows):
    """Same figures as canteen.render_summary, returned as data for the page."""
    orders = {}
    items = defaultdict(lambda: [0, 0.0])
    for r in rows:
        orders[r["order_id"]] = r["customer"]
        items[r["item"]][0] += int(r["qty"])
        items[r["item"]][1] += float(r["net"])
    gross = sum(float(r["gross"]) for r in rows)
    discount = sum(float(r["discount"]) for r in rows)
    net = gross - discount
    students = sum(1 for c in orders.values() if c == "Student")
    ranked = sorted(items.items(), key=lambda kv: kv[1][0], reverse=True)
    most = ranked[0][1][0] if ranked else 1
    return {
        "orders": len(orders), "students": students, "regular": len(orders) - students,
        "gross": gross, "discount": discount, "net": net, "avg": net / len(orders) if orders else 0,
        "period": f"{rows[0]['date']} to {rows[-1]['date']}" if rows else "",
        "items": [{"name": n, "units": q, "revenue": rev, "pct": q / most * 100} for n, (q, rev) in ranked],
        "best": ranked[0] if ranked else None,
    }


app.add_template_filter(icon_for, "icon")


@app.template_filter("rs")
def rs_filter(amount):
    return canteen.rs(float(amount))


@app.context_processor
def globals_for_templates():
    return {"today": datetime.now().strftime("%a %d %b"), "discount_pct": int(canteen.STUDENT_DISCOUNT * 100),
            "endpoint": request.endpoint}


@app.route("/")
def home():
    menu = canteen.load_menu()
    rows = canteen.load_sales()
    today = datetime.now().strftime("%Y-%m-%d")
    return render_template("home.html", menu=menu, cards=menu_cards(menu)[:3],
                           day=summarize([r for r in rows if r["date"] == today]))


@app.route("/order", methods=["GET", "POST"])
def order():
    menu = canteen.load_menu()
    if request.method == "POST":
        cart = {}
        for code in menu:
            try:
                qty = int(request.form.get(f"qty_{code}", 0) or 0)
            except ValueError:
                qty = 0
            if qty > 0:
                cart[code] = qty
        if not cart:
            flash("Cart is empty. Add at least one item.")
            return redirect(url_for("order"))
        student = request.form.get("student") == "on"
        lines = canteen.price_order(menu, cart, student)
        order_id = canteen.save_order(lines, student)
        return redirect(url_for("saved", order_id=order_id))
    return render_template("order.html", cards=menu_cards(menu), rate=canteen.STUDENT_DISCOUNT)


@app.route("/order/<int:order_id>")
def saved(order_id):
    rows = [r for r in canteen.load_sales() if int(r["order_id"]) == order_id]
    if not rows:
        abort(404)
    gross = sum(float(r["gross"]) for r in rows)
    discount = sum(float(r["discount"]) for r in rows)
    return render_template("saved.html", order_id=order_id, rows=rows, gross=gross, discount=discount,
                           student=rows[0]["customer"] == "Student")


@app.route("/menu", methods=["GET", "POST"])
def manage_menu():
    menu = canteen.load_menu()
    if request.method == "POST":
        action = request.form.get("action")
        code = request.form.get("code", "")
        name = request.form.get("name", "").strip()
        try:
            price = float(request.form.get("price", ""))
        except ValueError:
            price = 0
        if price == int(price):
            price = int(price)
        if action == "remove" and code in menu:
            removed = menu.pop(code)["name"]
            flash(f"Removed {removed}.")
        elif action in ("add", "edit"):
            if action == "edit" and code not in menu:
                abort(400)
            if action == "add" and not name:
                flash("Name cannot be empty.")
                return redirect(url_for("manage_menu"))
            if price <= 0:
                flash("Price must be positive.")
                return redirect(url_for("manage_menu"))
            if action == "add":
                code = str(max((int(c) for c in menu), default=0) + 1)
                menu[code] = {"name": name, "price": price}
                flash(f"Added {name}.")
            else:
                menu[code] = {"name": name or menu[code]["name"], "price": price}
                flash("Menu updated.")
        canteen.save_menu(menu)
        return redirect(url_for("manage_menu"))
    return render_template("menu.html", cards=menu_cards(menu))


@app.route("/summary")
def summary():
    rows = canteen.load_sales()
    if rows:
        with canteen.REPORT_FILE.open("w", encoding="utf-8") as f:
            canteen.render_summary(Console(file=f, width=canteen.WIDTH, color_system=None), rows)
    return render_template("summary.html", s=summarize(rows), has_rows=bool(rows))


@app.route("/download/<kind>")
def download(kind):
    path = {"csv": canteen.SALES_FILE, "report": canteen.REPORT_FILE}.get(kind)
    if path is None or not path.exists():
        abort(404)
    return send_file(path.resolve(), as_attachment=True)


BASE = r"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Campus Canteen</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,600;12..96,800&family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
:root{--ink:#1E1430;--orange:#FF5A1F;--lime:#C6F33D;--lilac:#B9A3F5;--yellow:#FFD23F;--pink:#FF8AAE;
--mint:#DDF3C4;--peach:#FFD9C7;--bg:#F4F1EC;--card:#fff;--muted:#7A7287;--line:#ECE8F1;--green:#3DBE6B}
*{box-sizing:border-box;margin:0}
body{font-family:Inter,system-ui,sans-serif;background:var(--bg);color:var(--ink);padding-bottom:120px}
h1,h2,h3,.display{font-family:"Bricolage Grotesque",Inter,sans-serif;letter-spacing:-.02em}
a{color:inherit;text-decoration:none}
.wrap{max-width:1100px;margin:0 auto;padding:24px}
.top{display:flex;align-items:center;justify-content:space-between;margin-bottom:24px}
.logo{display:flex;align-items:center;gap:10px;font-family:"Bricolage Grotesque",Inter,system-ui,sans-serif;font-weight:800;font-size:22px}
.logo i{width:38px;height:38px;border-radius:50%;background:var(--ink);color:var(--lime);display:grid;place-items:center;font-style:normal;font-size:18px}
.chip{display:inline-flex;align-items:center;gap:6px;padding:6px 14px;border-radius:999px;font-size:13px;font-weight:600;background:#fff;border:1.5px solid var(--ink)}
.chip.lime{background:var(--lime)}.chip.yellow{background:var(--yellow)}.chip.lilac{background:var(--lilac)}.chip.dark{background:var(--ink);color:#fff}
.tilt{transform:rotate(-4deg)}.tilt2{transform:rotate(3deg)}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;border:0;border-radius:999px;padding:15px 26px;font:600 15px Inter,sans-serif;cursor:pointer;transition:transform .12s,opacity .12s}
.btn:hover{transform:translateY(-1px)}.btn:active{transform:scale(.98)}
.btn.dark{background:var(--ink);color:#fff}.btn.orange{background:var(--orange);color:#fff}.btn.lime{background:var(--lime);color:var(--ink)}
.btn.ghost{background:transparent;border:1.5px solid var(--ink);color:var(--ink)}.btn.block{width:100%}
.btn:disabled{opacity:.35;cursor:not-allowed;transform:none}
.card{background:var(--card);border-radius:28px;padding:24px}
.grid{display:grid;gap:16px}
.muted{color:var(--muted)}
.section-title{font-size:30px;margin:36px 0 16px;display:flex;align-items:center;gap:12px}
.flash{background:var(--ink);color:#fff;border-radius:18px;padding:14px 18px;margin-bottom:18px;display:flex;gap:10px;align-items:center}
.flash b{color:var(--lime)}
/* bottom nav */
.nav{position:fixed;left:50%;bottom:20px;transform:translateX(-50%);background:var(--ink);border-radius:999px;padding:8px;display:flex;gap:6px;box-shadow:0 12px 30px rgba(30,20,48,.25);z-index:10}
.nav a{display:flex;align-items:center;gap:8px;color:#fff;padding:12px 18px;border-radius:999px;font-weight:600;font-size:14px}
.nav a svg{width:20px;height:20px}
.nav a.on{background:var(--lime);color:var(--ink)}
.nav a.cta{background:var(--orange)}
.nav a span{display:none}.nav a.on span{display:inline}
/* plates */
.plate{border-radius:50%;display:grid;place-items:center;box-shadow:inset 0 0 0 8px rgba(255,255,255,.55)}
.food{width:64px;height:64px;font-size:32px;flex:none}
/* stats */
.stat{border-radius:26px;padding:20px 22px}
.stat small{font-weight:600;font-size:13px;opacity:.75}
.stat b{display:block;font-family:"Bricolage Grotesque",Inter,system-ui,sans-serif;font-size:32px;margin-top:6px}
.bar{height:12px;border-radius:999px;background:var(--line);overflow:hidden;display:flex}
.bar span{display:block;height:100%}
input[type=text],input[type=number]{width:100%;border:1.5px solid var(--line);border-radius:14px;padding:12px 14px;font:500 15px Inter,sans-serif;background:#FAF9F7;color:var(--ink)}
input:focus{outline:none;border-color:var(--ink);background:#fff}
@media (max-width:820px){.two{grid-template-columns:1fr!important}.nav a{padding:12px 14px}.hero h1{font-size:44px!important}}
</style></head><body>
<div class="wrap">
  <header class="top">
    <a href="{{ url_for('home') }}" class="logo"><i>✦</i>canteen</a>
    <span class="chip">{{ today }}</span>
  </header>
  {% with msgs = get_flashed_messages() %}{% for m in msgs %}<div class="flash"><b>●</b>{{ m }}</div>{% endfor %}{% endwith %}
  {% block body %}{% endblock %}
</div>
<nav class="nav">
  <a href="{{ url_for('home') }}" class="{{ 'on' if endpoint=='home' }}"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z"/></svg><span>Home</span></a>
  <a href="{{ url_for('order') }}" class="{{ 'on' if endpoint in ('order','saved') else 'cta' }}"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 5v14M5 12h14"/></svg><span>New order</span></a>
  <a href="{{ url_for('manage_menu') }}" class="{{ 'on' if endpoint=='manage_menu' }}"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 6h16M4 12h16M4 18h10"/></svg><span>Menu</span></a>
  <a href="{{ url_for('summary') }}" class="{{ 'on' if endpoint=='summary' }}"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 20V10M12 20V4M19 20v-7"/></svg><span>Summary</span></a>
</nav>
{% block script %}{% endblock %}
</body></html>"""

HOME = r"""{% extends "base.html" %}{% block body %}
<style>
.hero{background:var(--orange);border-radius:36px;padding:48px;display:grid;grid-template-columns:1.1fr .9fr;gap:24px;overflow:hidden;position:relative}
.hero h1{font-size:72px;line-height:.95;font-weight:800;margin:18px 0 16px}
.hero p{font-size:17px;max-width:420px;line-height:1.5;color:#2b1d3f}
.hero .actions{display:flex;gap:12px;margin-top:28px;flex-wrap:wrap}
.stage{position:relative;min-height:320px}
.big{position:absolute;width:280px;height:280px;right:10px;top:0;background:#FFE9DF;font-size:120px;box-shadow:0 0 0 18px rgba(255,255,255,.25)}
.small1{position:absolute;width:120px;height:120px;left:0;bottom:10px;background:var(--mint);font-size:54px}
.small2{position:absolute;width:104px;height:104px;right:0;bottom:-10px;background:var(--lilac);font-size:46px}
.stage .chip{position:absolute}
.tiles{grid-template-columns:repeat(3,1fr)}
.tile{border-radius:28px;padding:24px;min-height:170px;display:flex;flex-direction:column;justify-content:space-between;border:1.5px solid transparent;transition:transform .15s}
.tile:hover{transform:translateY(-3px);border-color:var(--ink)}
.tile .ico{width:44px;height:44px;border-radius:14px;background:rgba(255,255,255,.7);display:grid;place-items:center;font-size:22px}
.tile h3{font-size:24px;margin-top:20px}
</style>
<section class="hero two">
  <div>
    <span class="chip yellow tilt">Students save {{ discount_pct }}%</span>
    <h1>Your lunch,<br>billed.</h1>
    <p>Pick items, apply the student discount and keep every sale in one place. {{ menu|length }} items on today's menu.</p>
    <div class="actions">
      <a class="btn dark" href="{{ url_for('order') }}">Start an order →</a>
      <a class="btn ghost" href="{{ url_for('manage_menu') }}">Manage menu</a>
    </div>
  </div>
  <div class="stage">
    <div class="plate big">{{ cards[0].icon if cards else '🍽️' }}</div>
    {% if cards|length > 1 %}<div class="plate small1">{{ cards[1].icon }}</div>{% endif %}
    {% if cards|length > 2 %}<div class="plate small2">{{ cards[2].icon }}</div>{% endif %}
    <span class="chip lime tilt2" style="left:30px;top:40px">{% if day.best %}{{ day.best[0] }} is selling fast{% else %}Fresh menu today{% endif %}</span>
    <span class="chip tilt" style="right:120px;bottom:70px">Rs, not guesses</span>
  </div>
</section>

<h2 class="section-title">Today <span class="chip lilac">{{ today }}</span></h2>
<div class="grid" style="grid-template-columns:repeat(3,1fr)">
  <div class="stat" style="background:var(--peach)"><small>Orders today</small><b>{{ day.orders }}</b></div>
  <div class="stat" style="background:var(--lime)"><small>Revenue today</small><b>{{ day.net|rs }}</b></div>
  <div class="stat" style="background:#E6DDFC"><small>Best seller</small><b>{{ day.best[0] if day.best else '—' }}</b></div>
</div>

<h2 class="section-title">What do you need?</h2>
<div class="grid tiles two">
  <a class="tile" href="{{ url_for('order') }}" style="background:var(--mint)"><div class="ico">🧾</div><div><h3>New order</h3><p class="muted">Build a cart, apply discount, bill it</p></div></a>
  <a class="tile" href="{{ url_for('manage_menu') }}" style="background:#E6DDFC"><div class="ico">✏️</div><div><h3>Manage menu</h3><p class="muted">Add, edit or remove items</p></div></a>
  <a class="tile" href="{{ url_for('summary') }}" style="background:#FFF0B8"><div class="ico">📊</div><div><h3>Sales summary</h3><p class="muted">Revenue, discounts, best seller</p></div></a>
</div>
{% endblock %}"""

ORDER = r"""{% extends "base.html" %}{% block body %}
<style>
.layout{display:grid;grid-template-columns:1fr 380px;gap:24px;align-items:start}
.items{grid-template-columns:repeat(auto-fill,minmax(220px,1fr))}
.item{background:#fff;border-radius:26px;padding:18px;display:flex;flex-direction:column;gap:14px;border:2px solid transparent;transition:border-color .15s,transform .15s}
.item.picked{border-color:var(--ink)}
.item .row{display:flex;align-items:center;gap:14px}
.item h3{font-size:19px}.item .price{font-weight:600;color:var(--muted);font-size:14px;margin-top:2px}
.stepper{display:flex;align-items:center;justify-content:space-between;background:var(--bg);border-radius:999px;padding:5px}
.stepper button{width:38px;height:38px;border-radius:50%;border:0;background:#fff;font-size:20px;font-weight:600;cursor:pointer;color:var(--ink)}
.stepper button.plus{background:var(--ink);color:#fff}
.stepper output{font-weight:700;font-size:16px}
.bill{position:sticky;top:20px}
.bill h2{font-size:26px}
.lines{margin:18px 0;display:flex;flex-direction:column;gap:12px;min-height:40px}
.line{display:flex;align-items:center;gap:10px;font-size:15px}
.line .dot{width:10px;height:10px;border-radius:50%;flex:none}
.line .q{color:var(--muted);margin-left:auto;font-size:13px}
.line b{min-width:86px;text-align:right}
.empty{color:var(--muted);font-size:14px;text-align:center;padding:16px;border:1.5px dashed var(--line);border-radius:18px}
.toggle{display:flex;align-items:center;justify-content:space-between;background:var(--mint);border-radius:20px;padding:14px 16px;margin:16px 0;cursor:pointer}
.toggle small{display:block;color:var(--muted);font-size:12px;margin-top:2px}
.switch{position:relative;width:50px;height:30px;flex:none}
.switch input{display:none}
.switch i{position:absolute;inset:0;background:#cfcad6;border-radius:999px;transition:.2s}
.switch i:after{content:"";position:absolute;width:24px;height:24px;left:3px;top:3px;background:#fff;border-radius:50%;transition:.2s}
.switch input:checked+i{background:var(--green)}.switch input:checked+i:after{left:23px}
.tot{display:flex;justify-content:space-between;font-size:15px;padding:5px 0}
.tot.big{font-size:18px;font-weight:700;padding-top:12px;border-top:1.5px solid var(--line);margin-top:8px}
.tot.big span:last-child{background:var(--lime);padding:2px 12px;border-radius:999px}
.disc{color:var(--orange)}
</style>
<form method="post" id="orderForm" class="layout two">
  <div>
    <h1 class="display" style="font-size:44px">Build the order</h1>
    <p class="muted" style="margin:6px 0 22px">Tap + to add items. Totals update as you go.</p>
    {% if not cards %}<div class="card empty">Menu is empty. <a href="{{ url_for('manage_menu') }}"><b>Add items first.</b></a></div>{% endif %}
    <div class="grid items">
      {% for c in cards %}
      <div class="item" data-code="{{ c.code }}" data-name="{{ c.name }}" data-price="{{ c.price }}">
        <div class="row"><div class="plate food" style="background:{{ c.fill }}">{{ c.icon }}</div>
          <div><h3>{{ c.name }}</h3><div class="price">{{ c.price|rs }}</div></div></div>
        <div class="stepper"><button type="button" class="minus" aria-label="Remove one">−</button>
          <output>0</output><button type="button" class="plus" aria-label="Add one">+</button></div>
        <input type="hidden" name="qty_{{ c.code }}" value="0">
      </div>
      {% endfor %}
    </div>
  </div>
  <aside class="card bill">
    <div style="display:flex;justify-content:space-between;align-items:center"><h2>Your order</h2><span class="chip" id="custChip">Regular</span></div>
    <div class="bar" id="segbar" style="margin-top:16px"></div>
    <div class="lines" id="lines"><div class="empty">Nothing in the cart yet</div></div>
    <label class="toggle"><div><b>Student customer</b><small>{{ discount_pct }}% off the whole bill</small></div>
      <span class="switch"><input type="checkbox" name="student" id="student"><i></i></span></label>
    <div class="tot"><span>Subtotal</span><span id="sub">Rs 0.00</span></div>
    <div class="tot"><span id="discLabel">Discount</span><span class="disc" id="disc">- Rs 0.00</span></div>
    <div class="tot big"><span>Total payable</span><span id="total">Rs 0.00</span></div>
    <button class="btn orange block" id="placeBtn" style="margin-top:18px" disabled>Place order</button>
  </aside>
</form>
{% endblock %}
{% block script %}<script>
const RATE = {{ rate }}, COLORS = ["#FF5A1F","#FFD23F","#3DBE6B","#B9A3F5","#FF8AAE","#5B8DEF"];
const fmt = n => "Rs " + n.toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2});
const items = [...document.querySelectorAll(".item")], student = document.getElementById("student");
function render(){
  const picked = items.map(el => ({el, name:el.dataset.name, price:+el.dataset.price, qty:+el.querySelector("input").value})).filter(x => x.qty > 0);
  const rate = student.checked ? RATE : 0;
  let gross = 0, disc = 0;
  picked.forEach(p => { p.amount = p.price * p.qty; gross += p.amount; disc += Math.round(p.amount * rate * 100) / 100; });
  document.getElementById("lines").innerHTML = picked.length ? picked.map((p,i) =>
    `<div class="line"><span class="dot" style="background:${COLORS[i%6]}"></span>${p.name}<span class="q">${p.qty} × ${fmt(p.price)}</span><b>${fmt(p.amount)}</b></div>`).join("")
    : '<div class="empty">Nothing in the cart yet</div>';
  document.getElementById("segbar").innerHTML = picked.map((p,i) => `<span style="width:${p.amount/gross*100}%;background:${COLORS[i%6]}"></span>`).join("");
  document.getElementById("sub").textContent = fmt(gross);
  document.getElementById("disc").textContent = "- " + fmt(disc);
  document.getElementById("discLabel").textContent = student.checked ? "Student discount ({{ discount_pct }}%)" : "Discount";
  document.getElementById("total").textContent = fmt(gross - disc);
  const chip = document.getElementById("custChip");
  chip.textContent = student.checked ? "Student" : "Regular"; chip.className = "chip " + (student.checked ? "lilac" : "");
  document.getElementById("placeBtn").disabled = !picked.length;
  items.forEach(el => el.classList.toggle("picked", +el.querySelector("input").value > 0));
}
items.forEach(el => {
  const input = el.querySelector("input"), out = el.querySelector("output");
  const set = v => { input.value = Math.max(0, v); out.textContent = input.value; render(); };
  el.querySelector(".plus").onclick = () => set(+input.value + 1);
  el.querySelector(".minus").onclick = () => set(+input.value - 1);
});
student.onchange = render;
</script>{% endblock %}"""

SAVED = r"""{% extends "base.html" %}{% block body %}
<style>
.done{background:var(--lime);border-radius:36px;padding:48px;display:grid;grid-template-columns:1fr 1fr;gap:32px;align-items:center}
.done h1{font-size:76px;line-height:.95}
.ring{width:110px;height:110px;border-radius:50%;background:var(--ink);color:var(--lime);display:grid;place-items:center;font-size:52px;margin-bottom:24px}
.check{display:flex;gap:12px;align-items:center;padding:10px 0;font-size:15px}
.check i{width:24px;height:24px;border-radius:50%;border:2px solid var(--green);color:var(--green);display:grid;place-items:center;font-style:normal;font-size:13px;font-weight:700;flex:none}
.receipt .r{display:flex;justify-content:space-between;padding:8px 0;font-size:15px;border-bottom:1px dashed var(--line)}
</style>
<section class="done two">
  <div>
    <div class="ring">✓</div>
    <span class="chip dark">Order #{{ order_id }}</span>
    <h1 class="display" style="margin:16px 0 10px">Order saved.</h1>
    <p style="font-size:17px">Added to today's sales in sales.csv.</p>
    <div style="display:flex;gap:12px;margin-top:26px;flex-wrap:wrap">
      <a class="btn dark" href="{{ url_for('order') }}">New order →</a><a class="btn ghost" href="{{ url_for('home') }}">Home</a></div>
  </div>
  <div class="card">
    <div class="check"><i>✓</i>{{ rows|length }} line(s) written to sales.csv</div>
    <div class="check"><i>✓</i>{% if student %}Student discount applied: {{ discount|rs }}{% else %}Regular customer, no discount{% endif %}</div>
    <div class="check"><i>✓</i>Total charged: <b>{{ (gross - discount)|rs }}</b></div>
    <div class="receipt" style="margin-top:14px">
      {% for r in rows %}<div class="r"><span>{{ r.item }} <span class="muted">× {{ r.qty }}</span></span><span>{{ r.net|rs }}</span></div>{% endfor %}
    </div>
  </div>
</section>
{% endblock %}"""

MENU = r"""{% extends "base.html" %}{% block body %}
<style>
.layout{display:grid;grid-template-columns:340px 1fr;gap:24px;align-items:start}
.add{background:var(--ink);color:#fff;position:sticky;top:20px}
.add label{display:block;font-size:13px;font-weight:600;margin:16px 0 6px;color:#cfc8dc}
.add input{background:#2C2140;border-color:#3A2E50;color:#fff}.add input:focus{background:#352950;border-color:var(--lime)}
.items{grid-template-columns:repeat(auto-fill,minmax(260px,1fr))}
.mi{background:#fff;border-radius:26px;padding:18px}
.mi .head{display:flex;align-items:center;gap:12px;margin-bottom:14px}
.mi .id{margin-left:auto}
.mi .fields{display:grid;grid-template-columns:1fr 110px;gap:8px}
.mi .acts{display:flex;gap:8px;margin-top:10px}
.mi .acts .btn{padding:10px 18px;font-size:14px}
.rm{background:#FFE7DF;color:#C2410C}
</style>
<div class="layout two">
  <form method="post" class="card add">
    <span class="chip lime">New item</span>
    <h2 style="font-size:30px;margin-top:14px">Add to the menu</h2>
    <input type="hidden" name="action" value="add">
    <label for="n">Item name</label><input id="n" type="text" name="name" placeholder="e.g. Pakora" required>
    <label for="p">Price (Rs)</label><input id="p" type="number" name="price" min="0.01" step="0.01" placeholder="50" required>
    <button class="btn lime block" style="margin-top:20px">Add item</button>
  </form>
  <div>
    <h1 class="display" style="font-size:44px">Today's menu <span class="chip" style="vertical-align:middle">{{ cards|length }} items</span></h1>
    <p class="muted" style="margin:6px 0 22px">Edit a name or price and save, or remove an item.</p>
    {% if not cards %}<div class="card muted">Menu is empty. Add your first item.</div>{% endif %}
    <div class="grid items">
      {% for c in cards %}
      <form method="post" class="mi">
        <div class="head"><div class="plate food" style="background:{{ c.fill }};width:52px;height:52px;font-size:26px">{{ c.icon }}</div>
          <b>{{ c.name }}</b><span class="chip id">#{{ c.code }}</span></div>
        <input type="hidden" name="code" value="{{ c.code }}">
        <div class="fields"><input type="text" name="name" value="{{ c.name }}" aria-label="Name">
          <input type="number" name="price" value="{{ c.price }}" min="0.01" step="0.01" aria-label="Price"></div>
        <div class="acts"><button class="btn dark" name="action" value="edit">Save</button>
          <button class="btn rm" name="action" value="remove" formnovalidate onclick="return confirm('Remove {{ c.name }}?')">Remove</button></div>
      </form>
      {% endfor %}
    </div>
  </div>
</div>
{% endblock %}"""

SUMMARY = r"""{% extends "base.html" %}{% block body %}
<style>
.stats{grid-template-columns:repeat(4,1fr)}
.split .bar{height:18px}
.legend{display:flex;gap:20px;margin-top:12px;font-size:14px}.legend i{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px}
.it{display:grid;grid-template-columns:160px 1fr 60px 110px;gap:16px;align-items:center;padding:12px 0;border-bottom:1px solid var(--line);font-size:15px}
.it:last-child{border:0}
.it .bar{height:12px}
.r{text-align:right}
.best{background:var(--yellow);border-radius:28px;padding:24px;display:flex;align-items:center;gap:18px}
.best .plate{width:70px;height:70px;background:#fff;font-size:34px}
</style>
<div style="display:flex;justify-content:space-between;align-items:end;flex-wrap:wrap;gap:12px">
  <div><h1 class="display" style="font-size:44px">Sales summary</h1>
    {% if has_rows %}<span class="chip lilac" style="margin-top:8px">{{ s.period }}</span>{% endif %}</div>
  {% if has_rows %}<div style="display:flex;gap:10px">
    <a class="btn ghost" href="{{ url_for('download', kind='csv') }}">↓ sales.csv</a>
    <a class="btn dark" href="{{ url_for('download', kind='report') }}">↓ sales_summary.txt</a></div>{% endif %}
</div>
{% if not has_rows %}
<div class="card" style="margin-top:24px;text-align:center;padding:48px"><div style="font-size:48px">🧾</div>
  <h2 style="margin:10px 0">No sales recorded yet</h2><p class="muted">Place an order and it shows up here.</p>
  <a class="btn orange" style="margin-top:18px" href="{{ url_for('order') }}">Start an order</a></div>
{% else %}
<div class="grid stats two" style="margin-top:24px">
  <div class="stat" style="background:var(--peach)"><small>Total orders</small><b>{{ s.orders }}</b></div>
  <div class="stat" style="background:var(--lime)"><small>Net revenue</small><b>{{ s.net|rs }}</b></div>
  <div class="stat" style="background:#E6DDFC"><small>Average order</small><b>{{ s.avg|rs }}</b></div>
  <div class="stat" style="background:#FFF0B8"><small>Discounts given</small><b>{{ s.discount|rs }}</b></div>
</div>
<div class="grid two" style="grid-template-columns:1fr 1fr;margin-top:16px">
  <div class="card split"><h3 style="font-size:22px;margin-bottom:14px">Customers</h3>
    <div class="bar"><span style="width:{{ s.students / s.orders * 100 }}%;background:var(--lilac)"></span><span style="width:{{ s.regular / s.orders * 100 }}%;background:var(--orange)"></span></div>
    <div class="legend"><span><i style="background:var(--lilac)"></i>Student {{ s.students }}</span><span><i style="background:var(--orange)"></i>Regular {{ s.regular }}</span></div>
    <p class="muted" style="margin-top:16px;font-size:14px">Gross {{ s.gross|rs }} · Discounts {{ s.discount|rs }} · Net <b style="color:var(--ink)">{{ s.net|rs }}</b></p></div>
  <div class="best"><div class="plate">{{ s.best[0]|icon }}</div>
    <div><span class="chip dark">★ Best seller</span><h2 style="font-size:34px;margin-top:8px">{{ s.best[0] }}</h2><p>{{ s.best[1][0] }} units sold</p></div></div>
</div>
<div class="card" style="margin-top:16px"><h3 style="font-size:22px;margin-bottom:6px">Item-wise sales</h3>
  <div class="it muted" style="font-size:13px;font-weight:600"><span>Item</span><span></span><span class="r">Units</span><span class="r">Revenue</span></div>
  {% set colors = ['#FF5A1F','#FFD23F','#3DBE6B','#B9A3F5','#FF8AAE','#5B8DEF'] %}
  {% for it in s['items'] %}<div class="it"><b>{{ it.name }}</b><div class="bar"><span style="width:{{ it.pct }}%;background:{{ colors[loop.index0 % 6] }}"></span></div>
    <span class="r">{{ it.units }}</span><span class="r">{{ it.revenue|rs }}</span></div>{% endfor %}
</div>
<p class="muted" style="margin-top:14px;font-size:13px">Summary also saved to sales_summary.txt.</p>
{% endif %}
{% endblock %}"""

app.jinja_loader = DictLoader({"base.html": BASE, "home.html": HOME, "order.html": ORDER, "saved.html": SAVED,
                               "menu.html": MENU, "summary.html": SUMMARY})

if __name__ == "__main__":
    print("Campus Canteen running at http://localhost:5000")
    app.run(host="127.0.0.1", port=5000, debug=False)
