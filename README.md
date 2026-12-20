# 🧵 Agentic Supply Chain — A2A + MCP Hackathon Monorepo

Saude Baazi is a simulated agent-to-agent yarn marketplace. The broker checks Nishat's private stock, discovers seller agents, plans lots, negotiates offers, and books TCS Logistics. The live dashboard visualizes the buyer/seller flow, prices, accepted or rejected lots, and a queue summary for multiple submitted orders. The original Interloop buyer scenario remains available at `/index.html`.

## 1. Quick start (2 minute)

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python run_all.py
# browser: http://127.0.0.1:8000  ->  Saude Baazi homepage
# original Interloop dashboard: http://127.0.0.1:8000/index.html
```
Koi API key nahi chahiye. Optional LLM text ke liye `.env.example` dekhein.
Test: `python scripts/smoke_test.py` (PASS aana chahiye). **Har merge se pehle chalayein.**

## 2. Architecture

```
                 Interloop trust boundary                          Nishat trust boundary
            ┌──────────────────────────────┐                ┌──────────────────────────────┐
  Dashboard │ Interloop MCP :8101 (budget) │                │ Nishat MCP :8102 (cost floor)│
  :8000     │        ▲ MCP                 │                │        ▲ MCP                 │
     ▲      │   Buyer Agent :8001 ─────────┼──── A2A ───────┼─► Supplier Agent :8002       │
     │events│        │ A2A                 │                └──────────────────────────────┘
     │      └────────┼─────────────────────┘
     │               ▼
     └────────  TCS Logistics Agent :8003
```

Saude Baazi adds a broker at `:8004`. It reads Nishat stock over MCP, discovers/negotiates with simulated seller agents mounted at `/sellers/{id}`, and books each confirmed lot with the existing Logistics agent. The Gateway at `:8000` queues market orders and serves the live star-map dashboard.
| Port | Service | Folder | Owner |
|---|---|---|---|
| 8000 | Gateway + event bus + dashboard | `services/gateway`, `frontend/` | Dev4 / Dev5 |
| 8001 | Buyer agent (Interloop) | `services/buyer` | Dev2 |
| 8002 | Supplier agent (Nishat) | `services/supplier` | Dev3 |
| 8003 | Logistics agent (TCS) | `services/logistics` | Dev3 |
| 8004 | Saude Baazi broker + simulated seller agents | `services/market` | Dev3 |
| 8101 / 8102 | Private MCP servers | `mcp_servers/` | Dev1 |

Gateway APIs for the marketplace: `POST /api/market/run` submits an order, `GET /api/market/orders` lists order summaries, `GET /api/events?since=N` streams run events, and `GET /api/status` reports service health.

- **MCP** = agent ↔ apna private system (SQLite). Secret values event bus par kabhi nahi jate.
- **A2A** = agent ↔ agent. Discovery `GET /.well-known/agent.json`, messages `POST /a2a` (JSON-RPC `message/send`).
- Negotiation **rule-based** hai (demo kabhi fail nahi hoga). LLM sirf optional flavour text.
- Message formats: [`docs/CONTRACTS.md`](docs/CONTRACTS.md)

## 3. Docs (sab parhein)
| File | Kya hai |
|---|---|
| [`docs/TEAM.md`](docs/TEAM.md) | **5 devs ka kaam**, har ek ke files, done-checklist, stretch goals |
| [`docs/GIT_WORKFLOW.md`](docs/GIT_WORKFLOW.md) | Branches, merge order, **conflict se kaise bachna** |
| [`docs/CONTRACTS.md`](docs/CONTRACTS.md) | Ports, A2A messages, event schema (freeze — change sirf PR se) |
| [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) | 3-minute pitch script + judge Q&A |

## 4. Folder map
```
shared/          a2a.py mcp.py events.py llm.py config.py     (Dev4 — sab use karte hain)
mcp_servers/     interloop/ nishat/                           (Dev1)
services/        buyer/ supplier/ logistics/ gateway/         (Dev2, Dev3, Dev3, Dev4)
frontend/        saude-baazi.html (homepage), index.html (classic dashboard) (Dev5)
docs/ scripts/ run_all.py requirements/ .github/CODEOWNERS
```

## 5. Troubleshooting
- Port busy → purani `run_all.py` band karein / `config.py` mein port badlein.
- Dashboard par service dot laal → woh service start nahi hui; `run_all.py` ke terminal errors dekhein. Market broker ke liye port 8004 bhi check karein.
- Blank map or no live events → hard refresh the browser, verify `/api/status`, then confirm `market` and `gateway` are healthy.
- New order appears pending forever → inspect the market/broker terminal for errors and check that seller, Nishat MCP (8102), and logistics (8003) services are reachable. Refresh `/api/market/orders` to check the gateway queue summary. Queue state is in memory and restarts with the gateway.
- A lot shows rejected → the seller declined or the negotiated price/capacity did not work; the broker marks that route red and retries eligible remaining capacity at another seller. Red means rejected/moved on, green means accepted/completed, amber means pending.
- Old Interloop page → open `http://127.0.0.1:8000/index.html`; the root `/` intentionally serves Saude Baazi.
- Data reset → delete the relevant `data/*.sqlite` file or use the applicable scenario's reset flow.

## 6. Saude Baazi visualization: use and customization

### Read the live view
- The marketplace map is a **broker-centered star**: seller agents connect to the broker; own stock and logistics are shown as separate service nodes. External-portal sellers sit in the dashed portal area until outreach joins them.
- Blue arrows/labels show buyer-to-seller requests and bids (`BUY`, quantity and price). Amber shows seller quotes/counters (`SELL` and price). Green means an accepted/confirmed lot; red means rejected and the broker moves that lot to eligible seller capacity when available. Lot cards show each negotiation's current price, round, and final status.
- The order monitor is the run ledger. It shows every submitted order as **pending**, **completed** (including a partial fill), or **rejected**, with requested, secured and remaining kilograms. The Run button accepts additional submissions while a run is in progress; the Gateway queues them and processes sequentially because the demo broker and simulated seller inventory are mutable shared state.
- The event feed is capped to the latest 70 events to keep the page responsive. Order summaries remain listed for the current gateway process.

### Change appearance or display behavior
- Edit `frontend/saude-baazi.html`; no frontend build is required. CSS tokens near the top (`--bg`, `--panel`, `--line`, `--tx`, `--mu`, `--pur`, `--grn`, `--org`, `--red`) control the palette.
- Responsive breakpoints are in the `@media(max-width:1000px)` and `@media(max-width:600px)` rules. The 3D hero orbit and its reduced-motion support are in `.hero-art`, `.orb`, `.sat`, and `@media(prefers-reduced-motion:reduce)`.
- The map's `viewBox`, broker/seller coordinates (`POS` and `registry()`), seller layout, and SVG marker definitions tune the star-map geometry and arrows. Keep the node IDs aligned with service/event `source` and `target` values. At 1000×500, the broker is centered at `[430, 250]`, sellers fan around it, and external sellers are in the right-hand portal region.
- The map legend and flow colors are in `.map-legend` and SVG markers (`arrow-buy`, `arrow-sell`, `arrow-rejected`). Keep the order-card status colors synchronized with `.order-row.pending`, `.completed`, `.rejected`, and `.status-pill`.
- Live event-to-visual mapping is in `render()`; the run-list presentation is in `renderOrderSummary()`. Backend queue state and public summary fields are in `services/gateway/main.py` (`MARKET_ORDERS`, `MARKET_QUEUE`, `GET /api/market/orders`). Do not expose the private order request payload in the summary endpoint.
- Quantity and max price can be entered in the dashboard. This demo currently labels simulated prices in PKR/kg; the chosen ceiling is sent to the broker and is not private from that broker.

All marketplace suppliers and portals are simulated demo data; the dashboard does not call real supplier or portal APIs.
