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
        DROP TABLE IF EXISTS past_orders; DROP TABLE IF EXISTS suppliers;
        CREATE TABLE inventory(item TEXT, stock_kg REAL);
        CREATE TABLE orders(product TEXT, qty_pairs INTEGER, yarn_per_pair_kg REAL, destination TEXT, deadline_days INTEGER);
        CREATE TABLE config(key TEXT, value REAL);
        CREATE TABLE past_orders(product TEXT, qty_pairs INTEGER, destination TEXT, delivered_on TEXT, on_time INTEGER);
        CREATE TABLE suppliers(name TEXT, country TEXT, item TEXT, lead_time_days INTEGER, reliability_pct REAL);
        INSERT INTO inventory VALUES('combed_cotton_yarn_kg', 4000);
        INSERT INTO orders VALUES('Socks (rush order)', 50000, 0.10, 'Hamburg, DE', 21);
        INSERT INTO config VALUES('max_price_usd_per_kg', 5.80);
        INSERT INTO past_orders VALUES
          ('Socks (basic)', 30000, 'Hamburg, DE', '2026-02-14', 1),
          ('Socks (sports)', 45000, 'Rotterdam, NL', '2026-05-03', 1),
          ('Socks (kids)', 20000, 'London, UK', '2026-07-21', 0),
          ('Socks (basic)', 60000, 'Hamburg, DE', '2026-10-09', 1);
        INSERT INTO suppliers VALUES
          ('Nishat Mills', 'Pakistan', 'combed_cotton_yarn_kg', 10, 94.0),
          ('Gul Ahmed Textile', 'Pakistan', 'combed_cotton_yarn_kg', 14, 88.0),
          ('Arvind Spinning', 'India', 'combed_cotton_yarn_kg', 18, 85.0);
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


# ---- NEW tools (no budget / price info here) ----
def get_past_orders():
    with _c() as c:
        rows = c.execute("SELECT product, qty_pairs, destination, delivered_on, on_time "
                         "FROM past_orders ORDER BY delivered_on").fetchall()
    return {"past_orders": [{"product": p, "qty_pairs": q, "destination": d,
                             "delivered_on": dt, "on_time": bool(o)} for p, q, d, dt, o in rows]}


def get_suppliers():
    with _c() as c:
        rows = c.execute("SELECT name, country, item, lead_time_days, reliability_pct "
                         "FROM suppliers ORDER BY reliability_pct DESC").fetchall()
    return {"suppliers": [{"name": n, "country": co, "item": i, "lead_time_days": lt,
                           "reliability_pct": r} for n, co, i, lt, r in rows]}


def _needs_seed():
    if not DB.exists():
        return True
    with _c() as c:  # old DB without new tables -> re-seed
        return c.execute("SELECT 1 FROM sqlite_master WHERE name='suppliers'").fetchone() is None


if _needs_seed():
    seed()

app = create_mcp_app("interloop-mcp", {
    "get_inventory": (get_inventory, "Interloop yarn stock (kg)"),
    "get_order": (get_order, "Incoming rush order"),
    "get_budget": (get_budget, "PRIVATE: max price Interloop will pay per kg"),
    "get_past_orders": (get_past_orders, "Interloop past delivered orders"),
    "get_suppliers": (get_suppliers, "Interloop approved yarn suppliers"),
    "reset": (seed, "Reset demo data"),
})