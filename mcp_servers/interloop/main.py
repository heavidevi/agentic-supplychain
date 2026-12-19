"""Interloop PRIVATE MCP server (port 8101). Owner: Dev1.
Secret: budget ceiling. Only the Buyer agent should call this."""
import sqlite3

from shared.config import DATA_DIR
from shared.mcp import create_mcp_app

DB = DATA_DIR / "interloop_db.sqlite"


def _c():
    return sqlite3.connect(DB)


def seed():
    DATA_DIR.mkdir(exist_ok=True)
    with _c() as c:
        c.executescript("""
        DROP TABLE IF EXISTS inventory; DROP TABLE IF EXISTS orders; DROP TABLE IF EXISTS config;
        CREATE TABLE inventory(item TEXT, stock_kg REAL);
        CREATE TABLE orders(product TEXT, qty_pairs INTEGER, yarn_per_pair_kg REAL, destination TEXT, deadline_days INTEGER);
        CREATE TABLE config(key TEXT, value REAL);
        INSERT INTO inventory VALUES('combed_cotton_yarn_kg', 4000);
        INSERT INTO orders VALUES('Socks (rush order)', 50000, 0.10, 'Hamburg, DE', 21);
        INSERT INTO config VALUES('max_price_usd_per_kg', 5.80);
        """)
    return {"ok": True}


def get_inventory():
    with _c() as c:
        return {r[0]: r[1] for r in c.execute("SELECT item, stock_kg FROM inventory")}


def get_order():
    with _c() as c:
        r = c.execute("SELECT product, qty_pairs, yarn_per_pair_kg, destination, deadline_days FROM orders").fetchone()
    return dict(zip(["product", "qty_pairs", "yarn_per_pair_kg", "destination", "deadline_days"], r))


def get_budget():  # SECRET
    with _c() as c:
        return {"max_price_usd_per_kg": c.execute("SELECT value FROM config WHERE key='max_price_usd_per_kg'").fetchone()[0]}


if not DB.exists():
    seed()

app = create_mcp_app("interloop-mcp", {
    "get_inventory": (get_inventory, "Interloop yarn stock (kg)"),
    "get_order": (get_order, "Incoming rush order"),
    "get_budget": (get_budget, "PRIVATE: max price Interloop will pay per kg"),
    "reset": (seed, "Reset demo data"),
})
