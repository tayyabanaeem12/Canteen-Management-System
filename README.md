# Campus Canteen Billing System

> One billing engine, two front ends: a terminal till for the counter and a web app on localhost. Manage the menu, take orders, apply the student discount and keep a sales summary that actually adds up.

ICT Semester Project (CE-100L), topic **T04: Campus Canteen Billing System**. 24 automated test cases (logic, terminal, web and browser) all pass; see the lab report.

## Why is it needed

A campus canteen usually bills on paper or from memory. Totals get miscounted, the student discount is applied inconsistently, and at the end of the day nobody can say what sold or how much was earned.

This project puts the whole flow in one place: a menu that can be edited, orders that are priced the same way every time, a fixed 10% student discount, and every sale written to a CSV file so the day can be summarized afterwards.

## Who It's For

- **Canteen staff** who need a quick till that prices orders correctly.
- **Students learning Python** who want to see one set of business logic driving two different interfaces.
- **Anyone who has been charged Rs 20 extra** because someone did the maths in their head.

## Brief vs Implementation

| T04 scope | Where it is done |
| --- | --- |
| Manage a small menu | Add, edit and remove items (`menu.json`), terminal option 3 or the web **Menu** page |
| Accept orders | Cart of item IDs and quantities, terminal option 1 or the web **New order** page |
| Calculate totals and discounts | `price_order()` computes gross, the 10% student discount and the net payable |
| Save a sales summary | Every order line goes to `sales.csv`; the summary is written to `sales_summary.txt` |

## Two Ways to Run It

### `canteen.py` is the terminal version

`canteen.py` is a **console program**. It runs inside the terminal (PowerShell, Windows Terminal, the VS Code terminal) and is driven entirely by typing numbers and answers at prompts. It does not open a browser and does not start a server.

The colours, cards and pill-shaped labels are drawn with the [Rich](https://github.com/Textualize/rich) library, which styles plain terminal text. Everything is still keyboard input and printed output:

```
> Choose: 1                      pick an option from the home screen
> Item ID, done to bill, cancel to abort: 3
> Quantity for Samosa (0 removes): 2
> Item ID, done to bill, cancel to abort: done
> Is the customer a student? [y/n] (n): y
> Confirm and save this order? [y/n] (y): y
```

### `app.py` is the web version

`app.py` is a small **Flask** web server. Running it starts a site on `http://localhost:5000` that you use in the browser: tap + and − on menu cards, flip a student toggle, and see the bill update live.

Both versions import the same functions and read and write the same files, so an order placed in one shows up in the other's summary.

## Architecture

```
            ┌──────────────────────┐        ┌──────────────────────────┐
            │      canteen.py      │        │          app.py          │
            │  terminal UI (Rich)  │        │  Flask web UI (HTML/CSS) │
            │  prompts + printing  │        │  localhost:5000          │
            └──────────┬───────────┘        └────────────┬─────────────┘
                       │                                 │ import canteen
                       ▼                                 ▼
            ┌──────────────────────────────────────────────────────────┐
            │                 shared billing logic (canteen.py)        │
            │  load_menu / save_menu   price_order   save_order        │
            │  load_sales              render_summary                  │
            └──────────┬───────────────────┬───────────────────┬──────┘
                       ▼                   ▼                   ▼
                  menu.json            sales.csv        sales_summary.txt
                (current menu)     (one row per line)   (plain-text report)
```

## Screenshots

**Terminal version** (`python canteen.py`)

![Terminal home screen](docs/screenshots/terminal.png)

**Web version** (`python app.py`)

| Home | New order |
| --- | --- |
| ![Home](docs/screenshots/home.png) | ![New order](docs/screenshots/order.png) |

| Order saved | Sales summary |
| --- | --- |
| ![Order saved](docs/screenshots/saved.png) | ![Sales summary](docs/screenshots/summary.png) |

![Manage menu](docs/screenshots/menu.png)

## Key Design Decisions

**One pricing function, one summary function.** Both interfaces call `price_order()` to bill and `summarize()` to build the sales summary, so the numbers can't drift apart. The web page also shows a live total in JavaScript, but that is only a preview: the browser sends quantities, and the server looks up prices and recalculates the bill with `price_order()` before saving.

**Discount per line, rounded to paisa.** The 10% discount is computed on each line with Python's `Decimal` and rounded half up to 2 decimals. Plain `round()` on floats sometimes rounds a half-paisa down (10% of Rs 1.25 came out as Rs 0.12, not 0.13). Each line's rounded discount is stored in `sales.csv`, so the file adds up exactly to the bill.

**CSV as the ledger.** Each item in an order is one row in `sales.csv` with its order ID, date, time, customer type, gross, discount and net. The summary is always rebuilt from this file, so there is a single source of truth.

**Order IDs from the ledger, under a lock.** The next order ID is the highest ID in `sales.csv` plus one, so no separate counter file can get out of sync. The web server handles requests in parallel, so finding the next ID and writing the order happen inside a lock; without it, 20 simultaneous orders produced only 14 distinct IDs.

**Validation at the edge.** Quantities can't be negative, an empty cart can't be billed, item names can't be empty or duplicate an existing item, and prices must be finite numbers above zero (rounded to paisa). Item names are rendered as text in the browser, never as HTML.

## Data Files

| File | What it holds | Created |
| --- | --- | --- |
| `menu.json` | Current menu: item ID, name, price | On first run, from a default 7-item menu |
| `sales.csv` | Every order line ever saved | When the first order is saved |
| `sales_summary.txt` | Totals, student vs regular split, item-wise sales, best seller | Terminal option 4, or opening the web **Summary** page |

## Stack

| Component | Technology |
| --- | --- |
| Language | Python 3 |
| Terminal UI | Rich |
| Web server | Flask |
| Web UI | HTML templates (`templates/`), CSS (`static/style.css`), vanilla JavaScript |
| Storage | JSON (menu), CSV (sales), TXT (report) |

## Prerequisites

- Python 3.9 or newer
- pip

## Setup

```bash
git clone https://github.com/tayyabanaeem12/Canteen-Management-System.git
cd Canteen-Management-System
pip install -r requirements.txt
```

## Running

**Terminal version**

```bash
python canteen.py
```

Use Windows Terminal or the VS Code terminal for full colour. Type the number of an option and press Enter.

**Web version**

```bash
python app.py
```

Then open **http://localhost:5000**. Stop the server with `Ctrl + C`.

## Using It

1. **New order:** add items (terminal: item ID then quantity; web: the + button), mark the customer as a student if needed, review the bill, confirm.
2. **View / manage menu:** add an item with a name and price, edit an existing one, or remove it.
3. **Sales summary:** total orders, student vs regular orders, gross sales, discounts given, net revenue, average order value, units and revenue per item, and the best seller.

## Project Structure

```
Canteen-Management-System/
├── canteen.py            # terminal app + shared billing logic
├── app.py                # Flask web app (imports canteen.py)
├── templates/            # HTML pages: base, index, order, saved, menu, summary
├── static/
│   └── style.css         # stylesheet of the web app
├── menu.json             # current menu
├── requirements.txt      # rich, flask
├── docs/
│   └── screenshots/      # images used in this README
└── .gitignore            # keeps sales.csv and sales_summary.txt out of the repo
```

`sales.csv` and `sales_summary.txt` are generated when the app is used, so they are not committed.
