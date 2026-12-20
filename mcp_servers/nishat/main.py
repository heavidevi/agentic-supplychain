"""Nishat Mills PRIVATE MCP server (port 8102). Owner: Dev1.
Secret: cost floor + minimum margin. Only the Supplier agent should call this."""
import sqlite3

from shared.config import DATA_DIR
from shared.mcp import create_mcp_app

DB = DATA_DIR / "nishat_db.sqlite"
COTTON = "combed_cotton_yarn_kg"


def _c():
    return sqlite3.connect(DB)


def seed():
    DATA_DIR.mkdir(exist_ok=True)
    with _c() as c:
        c.executescript("""
        DROP TABLE IF EXISTS stock; DROP TABLE IF EXISTS pricing; DROP TABLE IF EXISTS price_history;
        CREATE TABLE stock(item TEXT, stock_kg REAL, list_price REAL);
        CREATE TABLE pricing(list_price REAL, cost_floor REAL, min_margin_pct REAL);
        CREATE TABLE price_history(month TEXT, price REAL);
        INSERT INTO stock VALUES('combed_cotton_yarn_kg', 20000, 6.50);
        INSERT INTO stock VALUES('polyester_yarn_kg', 12000, 3.20);
        INSERT INTO stock VALUES('reactive_dye_kg', 1500, 11.00);
        INSERT INTO pricing VALUES(6.50, 4.60, 5);
        INSERT INTO price_history VALUES
          ('2025-12',5.90),('2026-01',5.95),('2026-02',6.05),('2026-03',6.00),
          ('2026-04',6.10),('2026-05',6.20),('2026-06',6.25),('2026-07',6.30),
          ('2026-08',6.35),('2026-09',6.40),('2026-10',6.45),('2026-11',6.50);
        """)
    return {"ok": True}


def get_stock():
    with _c() as c:
        return {"stock_kg": c.execute("SELECT stock_kg FROM stock WHERE item=?", (COTTON,)).fetchone()[0]}


def get_pricing():  # SECRET (floor)
    with _c() as c:
        lp, floor, m = c.execute("SELECT list_price, cost_floor, min_margin_pct FROM pricing").fetchone()
    return {"list_price": lp, "cost_floor": floor, "min_price": round(floor * (1 + m / 100), 2)}


def reserve_stock(kg: float):
    with _c() as c:
        left = c.execute("SELECT stock_kg FROM stock WHERE item=?", (COTTON,)).fetchone()[0]
        if kg > left:
            raise ValueError(f"insufficient stock: {left} kg left")
        c.execute("UPDATE stock SET stock_kg = stock_kg - ? WHERE item=?", (kg, COTTON))
    return get_stock()


# ---- NEW tools (public info only: no cost floor / margin) ----
def get_items():
    with _c() as c:
        rows = c.execute("SELECT item, stock_kg, list_price FROM stock ORDER BY item").fetchall()
    return {"items": [{"item": i, "stock_kg": s, "list_price": p} for i, s, p in rows]}


def get_price_history():
    with _c() as c:
        rows = c.execute("SELECT month, price FROM price_history ORDER BY month").fetchall()
    return {"history": [{"month": m, "price": p} for m, p in rows]}


def _needs_seed():
    if not DB.exists():
        return True
    with _c() as c:  # old DB without new tables -> re-seed
        return c.execute("SELECT 1 FROM sqlite_master WHERE name='price_history'").fetchone() is None


if _needs_seed():
    seed()

app = create_mcp_app("nishat-mcp", {
    "get_stock": (get_stock, "Nishat yarn stock (kg)"),
    "get_pricing": (get_pricing, "PRIVATE: list price, cost floor, min price"),
    "reserve_stock": (reserve_stock, "Reserve kg for a confirmed PO"),
    "get_items": (get_items, "Nishat catalog: all items with stock and list price"),
    "get_price_history": (get_price_history, "Nishat yarn list price per month (12 months)"),
    "reset": (seed, "Reset demo data"),
})