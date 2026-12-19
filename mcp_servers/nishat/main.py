"""Nishat Mills PRIVATE MCP server (port 8102). Owner: Dev1.
Secret: cost floor + minimum margin. Only the Supplier agent should call this."""
import sqlite3

from shared.config import DATA_DIR
from shared.mcp import create_mcp_app

DB = DATA_DIR / "nishat_db.sqlite"


def _c():
    return sqlite3.connect(DB)


def seed():
    DATA_DIR.mkdir(exist_ok=True)
    with _c() as c:
        c.executescript("""
        DROP TABLE IF EXISTS stock; DROP TABLE IF EXISTS pricing;
        CREATE TABLE stock(item TEXT, stock_kg REAL);
        CREATE TABLE pricing(list_price REAL, cost_floor REAL, min_margin_pct REAL);
        INSERT INTO stock VALUES('combed_cotton_yarn_kg', 20000);
        INSERT INTO pricing VALUES(6.50, 4.60, 5);
        """)
    return {"ok": True}


def get_stock():
    with _c() as c:
        return {"stock_kg": c.execute("SELECT stock_kg FROM stock").fetchone()[0]}


def get_pricing():  # SECRET (floor)
    with _c() as c:
        lp, floor, m = c.execute("SELECT list_price, cost_floor, min_margin_pct FROM pricing").fetchone()
    return {"list_price": lp, "cost_floor": floor, "min_price": round(floor * (1 + m / 100), 2)}


def reserve_stock(kg: float):
    with _c() as c:
        c.execute("UPDATE stock SET stock_kg = stock_kg - ?", (kg,))
    return get_stock()


if not DB.exists():
    seed()

app = create_mcp_app("nishat-mcp", {
    "get_stock": (get_stock, "Nishat yarn stock (kg)"),
    "get_pricing": (get_pricing, "PRIVATE: list price, cost floor, min price"),
    "reserve_stock": (reserve_stock, "Reserve kg for a confirmed PO"),
    "reset": (seed, "Reset demo data"),
})
