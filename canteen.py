"""Campus Canteen Billing System: terminal version and shared billing logic."""
import csv
import json
import math
import os
import threading
from collections import defaultdict
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from rich import box
from rich.console import Console, Group
from rich.panel import Panel
from rich.prompt import Confirm, FloatPrompt, IntPrompt, Prompt
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

MENU_FILE = Path("menu.json")
SALES_FILE = Path("sales.csv")
REPORT_FILE = Path("sales_summary.txt")
STUDENT_DISCOUNT = 0.10
FIELDS = ["order_id", "date", "time", "customer", "item", "qty", "unit_price", "gross", "discount", "net"]
DEFAULT_MENU = {
    "1": {"name": "Chicken Biryani", "price": 280},
    "2": {"name": "Chicken Burger", "price": 220},
    "3": {"name": "Samosa", "price": 40},
    "4": {"name": "Chicken Roll", "price": 150},
    "5": {"name": "French Fries", "price": 120},
    "6": {"name": "Chai", "price": 60},
    "7": {"name": "Cold Drink", "price": 80},
}

ORANGE = "#FF5A1F"
LIME = "#C6F33D"
INK = "#1E1430"
LILAC = "#B9A3F5"
YELLOW = "#FFD23F"
PINK = "#FF8AAE"
GREEN = "#3DBE6B"
BLUE = "#5B8DEF"
MINT = "#DDF3C4"
PEACH = "#FFD9C7"
CREAM = "#F5F3F0"
MUTED = "#9A93A6"
MUTED_ON_LIGHT = "#6E6680"
ACCENTS = [ORANGE, LIME, LILAC, YELLOW, PINK, BLUE, GREEN]
SEGMENTS = [ORANGE, YELLOW, GREEN, LILAC, PINK, BLUE]
CARD = box.ROUNDED
WIDTH = 64

# Windows Terminal supports 24-bit colour but does not always advertise it
console = Console(color_system="truecolor") if os.environ.get("WT_SESSION") else Console()


# Keeps simultaneous web requests from reusing an order number or overwriting a menu edit
DATA_LOCK = threading.RLock()


def money(amount):
    """Round to paisa, halves up, without floating-point error."""
    return float(Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def valid_price(price):
    return math.isfinite(price) and price > 0


def name_taken(menu, name, except_code=None):
    return any(code != except_code and item["name"].strip().lower() == name.strip().lower()
               for code, item in menu.items())


def rs(amount):
    return f"Rs {amount:,.2f}"


def rs_short(amount):
    return f"Rs {amount:,.0f}"


def chip(text, fg=INK, bg=CREAM, bold=True):
    return Text.assemble(("▐", bg), (text, f"{'bold ' if bold else ''}{fg} on {bg}"), ("▌", bg))


def say(text, fg=INK, bg=YELLOW):
    console.print(chip(text, fg, bg))


def card(lines, accent, width, height=None):
    return Panel(Group(*lines), box=CARD, border_style=accent, width=width, height=height, padding=(0, 1))


def grid(cells, cols, gap=2):
    table = Table.grid(padding=(0, gap))
    for _ in range(cols):
        table.add_column()
    for i in range(0, len(cells), cols):
        row = cells[i:i + cols]
        table.add_row(*row, *[""] * (cols - len(row)))
    return table


def seg_bar(parts, width):
    """Horizontal bar split into coloured segments proportional to each value."""
    total = sum(value for value, _ in parts)
    if total <= 0:
        return Text("░" * width, style=MUTED)
    raw = [value / total * width for value, _ in parts]
    cells = [int(r) for r in raw]
    leftover = width - sum(cells)
    for i in sorted(range(len(raw)), key=lambda i: raw[i] - cells[i], reverse=True)[:leftover]:
        cells[i] += 1
    bar = Text()
    for (_, color), n in zip(parts, cells):
        bar.append("█" * n, style=color)
    return bar


def load_menu():
    if MENU_FILE.exists():
        return json.loads(MENU_FILE.read_text(encoding="utf-8"))
    save_menu(DEFAULT_MENU)
    return dict(DEFAULT_MENU)


def save_menu(menu):
    MENU_FILE.write_text(json.dumps(menu, indent=2), encoding="utf-8")


def menu_view(menu):
    header = Text.assemble(("Today's menu  ", f"bold {CREAM}"), chip(f"{len(menu)} items", INK, LIME))
    if not menu:
        return Group(header, Text("Menu is empty. Add items from Manage menu.", style=MUTED))
    cards = []
    for i, (code, item) in enumerate(menu.items()):
        accent = ACCENTS[i % len(ACCENTS)]
        cards.append(card([
            Text.assemble(chip(code, INK, accent), "  ", (rs(item["price"]), f"bold {accent}")),
            Text(item["name"], style=f"bold {CREAM}", no_wrap=True, overflow="ellipsis"),
        ], accent, width=20))
    return Group(Text(), header, grid(cards, 3))


def price_order(menu, cart, student):
    rate = STUDENT_DISCOUNT if student else 0
    lines = []
    for code, qty in cart.items():
        name, price = menu[code]["name"], menu[code]["price"]
        gross = money(Decimal(str(price)) * qty)
        discount = money(Decimal(str(gross)) * Decimal(str(rate)))
        lines.append((name, qty, price, gross, discount))
    return lines


def bill_panel(lines, student):
    gross = sum(line[3] for line in lines)
    discount = sum(line[4] for line in lines)
    net = gross - discount
    inner = WIDTH - 2 - 4
    colors = [SEGMENTS[i % len(SEGMENTS)] for i in range(len(lines))]

    head = Table.grid(expand=True)
    head.add_column()
    head.add_column(justify="right")
    tag = chip(f"Student, {STUDENT_DISCOUNT:.0%} off", INK, LILAC) if student else chip("Regular customer", INK, PEACH)
    head.add_row(Text("Your order", style="bold"), tag)

    total = Text.assemble((rs(net), "bold"), (f"   of {rs(gross)} before discount", MUTED_ON_LIGHT))

    items = Table.grid(expand=True, padding=(0, 1))
    items.add_column(width=1)
    items.add_column(ratio=1)
    items.add_column(justify="right", style=MUTED_ON_LIGHT)
    items.add_column(justify="right")
    for (name, qty, price, amount, _), color in zip(lines, colors):
        items.add_row(Text("●", style=color), Text(name, style="bold"), f"{qty} x {rs(price)}", rs(amount))

    totals = Table.grid(expand=True)
    totals.add_column()
    totals.add_column(justify="right")
    totals.add_row("Subtotal", rs(gross))
    label = f"Student discount ({STUDENT_DISCOUNT:.0%})" if student else "Discount"
    totals.add_row(label, Text(f"- {rs(discount)}", style=ORANGE))
    totals.add_row(Text("Total payable", style="bold"), chip(rs(net), INK, LIME))

    body = Group(head, Text(), total, seg_bar([(l[3], c) for l, c in zip(lines, colors)], inner),
                 Text(), items, Rule(style="#D9D4DE"), totals)
    return Panel(body, box=CARD, style=f"{INK} on {CREAM}", border_style=f"{CREAM} on {CREAM}",
                 width=WIDTH, padding=(1, 2))


def cart_line(menu, cart):
    lines = price_order(menu, cart, False)
    text = Text("In cart  ", style=f"bold {CREAM}")
    for name, qty, *_ in lines:
        text.append_text(chip(f"{name} x{qty}", INK, PEACH, bold=False))
        text.append(" ")
    text.append("= ", style=MUTED)
    text.append_text(chip(rs(sum(l[3] for l in lines)), INK, LIME))
    return text


def take_order(menu):
    cart = {}
    console.print(menu_view(menu))
    while True:
        if cart:
            console.print(cart_line(menu, cart))
        code = Prompt.ask(
            f"[bold {LIME}]>[/] Item ID, [bold {LIME}]done[/] to bill, [bold {ORANGE}]cancel[/] to abort",
            choices=[*menu, "done", "cancel"],
            show_choices=False,
        )
        if code == "cancel":
            return None
        if code == "done":
            if cart:
                return cart
            say("Cart is empty.")
            continue
        qty = IntPrompt.ask(f"[bold {LIME}]>[/] Quantity for [bold]{menu[code]['name']}[/] (0 removes)")
        if qty < 0:
            say("Quantity cannot be negative.", CREAM, ORANGE)
        elif qty == 0:
            cart.pop(code, None)
        else:
            cart[code] = qty


def next_order_id():
    rows = load_sales()
    return max((int(r["order_id"]) for r in rows), default=0) + 1


def load_sales():
    if not SALES_FILE.exists():
        return []
    with SALES_FILE.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def save_order(lines, student):
    with DATA_LOCK:
        return _save_order(lines, student)


def _save_order(lines, student):
    order_id = next_order_id()
    now = datetime.now()
    is_new = not SALES_FILE.exists()
    with SALES_FILE.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if is_new:
            writer.writerow(FIELDS)
        for name, qty, price, gross, discount in lines:
            writer.writerow([
                order_id, now.strftime("%Y-%m-%d"), now.strftime("%H:%M:%S"),
                "Student" if student else "Regular", name, qty, price,
                f"{gross:.2f}", f"{discount:.2f}", f"{gross - discount:.2f}",
            ])
    return order_id


def saved_panel(order_id, lines, student):
    gross = sum(line[3] for line in lines)
    discount = sum(line[4] for line in lines)
    tick = Text("✓ ", style=f"bold {GREEN}")
    checks = [
        Text.assemble(tick, f"{len(lines)} line(s) written to {SALES_FILE}"),
        Text.assemble(tick, f"Student discount applied: {rs(discount)}" if student else "Regular customer, no discount"),
        Text.assemble(tick, "Total charged: ", (rs(gross - discount), "bold")),
    ]
    card = Panel(Group(*checks), box=CARD, style=f"{INK} on {CREAM}", border_style=f"{CREAM} on {CREAM}", padding=(0, 1))
    body = Group(Text(f"Order #{order_id}", style="bold"), Text("Saved to today's sales"), Text(), card)
    return Panel(body, box=CARD, style=f"{INK} on {LIME}", border_style=f"{LIME} on {LIME}",
                 width=WIDTH, padding=(1, 2))


def new_order(menu):
    cart = take_order(menu)
    if cart is None:
        say("Order cancelled.")
        return
    student = Confirm.ask(f"[bold {LIME}]>[/] Is the customer a student?", default=False)
    lines = price_order(menu, cart, student)
    console.print(bill_panel(lines, student))
    if Confirm.ask(f"[bold {LIME}]>[/] Confirm and save this order?", default=True):
        order_id = save_order(lines, student)
        console.print(saved_panel(order_id, lines, student))
    else:
        say("Order discarded.")


def summarize(rows):
    orders = {}
    items = defaultdict(lambda: [0, 0.0])
    for r in rows:
        orders[r["order_id"]] = r["customer"]
        items[r["item"]][0] += int(r["qty"])
        items[r["item"]][1] += float(r["net"])
    gross = money(sum(float(r["gross"]) for r in rows))
    discount = money(sum(float(r["discount"]) for r in rows))
    net = money(gross - discount)
    students = sum(1 for c in orders.values() if c == "Student")
    # ties keep the order in which items were first sold
    ranked = sorted(items.items(), key=lambda kv: kv[1][0], reverse=True)
    most = ranked[0][1][0] if ranked else 1
    return {
        "orders": len(orders), "students": students, "regular": len(orders) - students,
        "gross": gross, "discount": discount, "net": net,
        "avg": money(net / len(orders)) if orders else 0,
        "period": f"{rows[0]['date']} to {rows[-1]['date']}" if rows else "",
        "items": [{"name": n, "units": q, "revenue": money(rev), "pct": q / most * 100} for n, (q, rev) in ranked],
        "best": ranked[0] if ranked else None,
    }


def render_summary(out, rows):
    s = summarize(rows)
    gross, discount, net = s["gross"], s["discount"], s["net"]
    students, regular, period = s["students"], s["regular"], s["period"]
    n_orders = s["orders"]
    # plain-text report: no colour, so no pill shapes
    pill = (lambda text, fg=INK, bg=CREAM: Text(f"[{text}]")) if out.color_system is None else chip

    out.print()
    out.print(Text.assemble(("Sales summary  ", f"bold {CREAM}"), pill(period, INK, LILAC)))

    stats = [
        ("Orders", str(n_orders), ORANGE),
        ("Revenue", rs_short(net), LIME),
        ("Avg order", rs_short(s["avg"]), LILAC),
        ("Discounts", rs_short(discount), YELLOW),
    ]
    out.print(grid([card([Text(label, style=MUTED), Text(value, style=f"bold {accent}")], accent, width=14)
                    for label, value, accent in stats], 4))

    totals = Table.grid(padding=(0, 2))
    for _ in range(3):
        totals.add_column()
    totals.add_row(
        Text.assemble(("Gross ", MUTED), rs(gross)),
        Text.assemble(("Discounts ", MUTED), rs(discount)),
        Text.assemble(("Net ", MUTED), (rs(net), f"bold {LIME}")),
    )
    out.print(totals)

    out.print()
    out.print(Text("Customers", style=f"bold {CREAM}"))
    split = round(students / n_orders * 40)
    out.print(Text.assemble(("█" * split, LILAC), ("▒" * (40 - split), ORANGE)))
    out.print(Text.assemble(("█ ", LILAC), f"Student {students}    ", ("▒ ", ORANGE), f"Regular {regular}"))

    out.print()
    out.print(Text("Item-wise sales", style=f"bold {CREAM}"))
    ranked = [(it["name"], (it["units"], it["revenue"])) for it in s["items"]]
    most = ranked[0][1][0]
    breakdown = Table(box=None, show_header=True, header_style=MUTED, padding=(0, 1))
    breakdown.add_column("Item", no_wrap=True, max_width=16, overflow="ellipsis")
    breakdown.add_column("", width=20)
    breakdown.add_column("Units", justify="right")
    breakdown.add_column("Revenue", justify="right")
    for i, (name, (qty, revenue)) in enumerate(ranked):
        filled = max(1, round(qty / most * 20))
        bar = Text("█" * filled, style=SEGMENTS[i % len(SEGMENTS)])
        bar.append("░" * (20 - filled), style="#3A3046")
        breakdown.add_row(name, bar, str(qty), rs(revenue))
    out.print(breakdown)

    top, (top_units, _) = s["best"]
    out.print()
    out.print(Text.assemble(pill("★ Best seller", INK, YELLOW), " ", (top, "bold"), (f"  {top_units} units", MUTED)))


def show_summary():
    rows = load_sales()
    if not rows:
        say("No sales recorded yet.")
        return
    render_summary(console, rows)
    with REPORT_FILE.open("w", encoding="utf-8") as f:
        render_summary(Console(file=f, width=WIDTH, color_system=None), rows)
    console.print(Text(f"Summary of {SALES_FILE} written to {REPORT_FILE}", style=MUTED))


def ask_price(default=None):
    while True:
        prompt = f"[bold {LIME}]>[/] Price (Rs)"
        price = FloatPrompt.ask(prompt, default=default) if default else FloatPrompt.ask(prompt)
        if valid_price(price):
            price = money(price)
            return int(price) if price == int(price) else price
        say("Price must be a positive number.", CREAM, ORANGE)


def manage_menu(menu):
    actions = Text.assemble(
        chip("a", INK, LIME), " add    ", chip("e", INK, LILAC), " edit    ",
        chip("r", INK, ORANGE), " remove    ", chip("b", INK, CREAM), " back",
    )
    while True:
        console.print(menu_view(menu))
        console.print(actions)
        choice = Prompt.ask(f"[bold {LIME}]>[/] Action", choices=["a", "e", "r", "b"], show_choices=False)
        if choice == "b":
            return
        if choice == "a":
            name = Prompt.ask(f"[bold {LIME}]>[/] Item name").strip()
            if not name:
                say("Name cannot be empty.", CREAM, ORANGE)
                continue
            if name_taken(menu, name):
                say("An item with that name already exists.", CREAM, ORANGE)
                continue
            code = str(max((int(c) for c in menu), default=0) + 1)
            menu[code] = {"name": name, "price": ask_price()}
        else:
            if not menu:
                say("Menu is empty.")
                continue
            code = Prompt.ask(f"[bold {LIME}]>[/] Item ID", choices=list(menu), show_choices=False)
            if choice == "e":
                name = Prompt.ask(f"[bold {LIME}]>[/] Item name", default=menu[code]["name"]).strip()
                if name and name_taken(menu, name, except_code=code):
                    say("An item with that name already exists.", CREAM, ORANGE)
                    continue
                menu[code] = {"name": name or menu[code]["name"], "price": ask_price(menu[code]["price"])}
            elif Confirm.ask(f"[bold {LIME}]>[/] Remove {menu[code]['name']}?", default=False):
                del menu[code]
        save_menu(menu)
        say("Menu updated.", INK, LIME)


def hero(menu):
    top = Table.grid(expand=True)
    top.add_column()
    top.add_column(justify="right")
    top.add_row(chip("● campus canteen", CREAM, INK), chip(datetime.now().strftime("%a %d %b"), INK, CREAM))
    body = Group(
        top,
        Text(),
        Text("Your lunch, billed.", style="bold"),
        Text("Pick items, apply the discount, keep the day's sales."),
        Text(),
        Text.assemble(chip(f"Students save {STUDENT_DISCOUNT:.0%}", INK, LIME), " ",
                      chip(f"{len(menu)} items today", INK, YELLOW)),
    )
    return Panel(body, box=CARD, style=f"{INK} on {ORANGE}", border_style=f"{ORANGE} on {ORANGE}",
                 width=WIDTH, padding=(1, 2))


def home_tiles():
    primary = Table.grid(expand=True)
    primary.add_column()
    primary.add_column(justify="right")
    primary.add_row(Text.assemble(chip("1", LIME, INK), "  ", ("New order", "bold"), ("   build a cart and bill it", f"{INK}")),
                    Text("→", style="bold"))
    button = Panel(primary, box=CARD, style=f"{INK} on {LIME}", border_style=f"{LIME} on {LIME}",
                   width=WIDTH, padding=(0, 2))
    options = [
        ("2", "View menu", "Items and prices", LILAC),
        ("3", "Manage menu", "Add, edit or remove", YELLOW),
        ("4", "Sales summary", "Revenue and top item", PINK),
        ("5", "Exit", "Close the till", MUTED),
    ]
    cards = [card([Text.assemble(chip(key, INK, accent), "  ", (title, f"bold {CREAM}")), Text(sub, style=MUTED)],
                  accent, width=31) for key, title, sub, accent in options]
    return Group(Text(), button, grid(cards, 2))


def main():
    menu = load_menu()
    while True:
        console.print()
        console.print(hero(menu))
        console.print(home_tiles())
        choice = Prompt.ask(f"[bold {LIME}]>[/] Choose", choices=["1", "2", "3", "4", "5"], show_choices=False)
        if choice == "1":
            if menu:
                new_order(menu)
            else:
                say("Menu is empty. Add items first.")
        elif choice == "2":
            console.print(menu_view(menu))
        elif choice == "3":
            manage_menu(menu)
        elif choice == "4":
            show_summary()
        else:
            console.print(chip("See you at lunch.", INK, LIME))
            return


if __name__ == "__main__":
    main()
