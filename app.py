"""Campus Canteen Billing System: web version, sharing billing logic and data files with canteen.py."""
import os
from datetime import datetime
from pathlib import Path

from flask import Flask, abort, flash, redirect, render_template, request, send_file, url_for
from rich.console import Console

import canteen

HERE = Path(__file__).resolve().parent
os.chdir(HERE)

app = Flask(__name__, template_folder="templates", static_folder="static")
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
    return render_template("index.html", menu=menu, cards=menu_cards(menu)[:3],
                           day=canteen.summarize([r for r in rows if r["date"] == today]))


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
    if request.method == "POST":
        with canteen.DATA_LOCK:
            return _change_menu()
    return render_template("menu.html", cards=menu_cards(canteen.load_menu()))


def _change_menu():
    menu = canteen.load_menu()
    action = request.form.get("action")
    code = request.form.get("code", "")
    name = request.form.get("name", "").strip()
    try:
        price = float(request.form.get("price", ""))
    except ValueError:
        price = 0
    if canteen.valid_price(price):
        price = canteen.money(price)
        if price == int(price):
            price = int(price)

    if action == "remove" and code in menu:
        flash(f"Removed {menu.pop(code)['name']}.")
    elif action in ("add", "edit"):
        if action == "edit" and code not in menu:
            abort(400)
        if action == "add" and not name:
            flash("Name cannot be empty.")
            return redirect(url_for("manage_menu"))
        if not canteen.valid_price(price):
            flash("Price must be a positive number.")
            return redirect(url_for("manage_menu"))
        if name and canteen.name_taken(menu, name, except_code=code if action == "edit" else None):
            flash(f"An item named {name} already exists.")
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


@app.route("/summary")
def summary():
    rows = canteen.load_sales()
    if rows:
        with canteen.REPORT_FILE.open("w", encoding="utf-8") as f:
            canteen.render_summary(Console(file=f, width=canteen.WIDTH, color_system=None), rows)
    return render_template("summary.html", s=canteen.summarize(rows), has_rows=bool(rows))


@app.route("/download/<kind>")
def download(kind):
    path = {"csv": canteen.SALES_FILE, "report": canteen.REPORT_FILE}.get(kind)
    if path is None or not path.exists():
        abort(404)
    return send_file(path.resolve(), as_attachment=True)


if __name__ == "__main__":
    print("Campus Canteen running at http://localhost:5000")
    app.run(host="127.0.0.1", port=5000)
