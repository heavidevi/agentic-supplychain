# Team Plan — 5 Developers

**Rule #1:** Har dev sirf **apne folder** mein file edit kare. Is se merge conflict almost zero hota hai.
Shared files (`shared/`, `run_all.py`, `requirements.txt`) sirf **Dev4** badalta hai (baaki request karte hain).
Pehle se sab kuch **kaam kar raha hai** (`python run_all.py`) — aap improve/extend karte hain, scratch se nahi.

| Dev | Role | Aapke folders |
|---|---|---|
| Dev1 | MCP & Data | `mcp_servers/`, `data/` |
| Dev2 | Buyer Agent | `services/buyer/` |
| Dev3 | Supplier + Logistics | `services/supplier/`, `services/logistics/` |
| Dev4 | Platform / Gateway / Protocols / QA | `shared/`, `services/gateway/`, `run_all.py`, `scripts/`, `requirements.txt` |
| Dev5 | Frontend + Pitch | `frontend/`, `docs/DEMO_SCRIPT.md` |

---
## Dev1 — MCP & Data Engineer (branch `dev1/mcp-data`)
**Pehle 1 ghanta:** `python run_all.py` chalayein, `mcp_servers/*/main.py` samjhein.
**Kaam**
1. Realistic dummy data: aur items (polyester, dyes), multiple suppliers' stock, price history table.
2. Naye tools: `get_price_history` (Nishat), `get_supplier_list`/`get_past_orders` (Interloop). Tool add karna = dict mein ek line.
3. Seed ko deterministic rakhein (`reset` tool hamesha same data de).
4. (Stretch) official `mcp` SDK / FastMCP se replace — tool function signatures same rakhein.
**Done =** smoke test PASS + `reset` kaam kare + naye tools CONTRACTS.md mein likhe (PR Dev4 ko).

## Dev2 — Buyer Agent (branch `dev2/buyer`)
**Kaam**
1. `services/buyer/main.py` ki negotiation strategy behtar karein (concession curve, walk-away, urgency).
2. Edge cases: supplier reject / budget se mehnga → "walk away" event sahi aaye.
3. (Stretch) **LangGraph port**: `run_order()` ke har step ko node banayein (`check_shortage → discover → negotiate → confirm → book`). `requirements/dev2.txt` mein `langgraph` add karein. Messages/CONTRACTS same rahein.
4. (Stretch) 2nd supplier se parallel quote (Sapphire) — sirf buyer side logic.
**Done =** smoke test PASS, 3 alag budgets (`reset` se pehle DB mein badal ke) par demo chale.

## Dev3 — Supplier + Logistics Agents (branch `dev3/supplier-logistics`)
**Kaam**
1. Supplier: smart counters (volume discount, delivery-time trade-off, profit hide karna). Floor kabhi message mein na aaye!
2. Logistics: loadshedding/port-delay randomness (seeded), SLA penalty calculation, 2 carriers option.
3. (Stretch) **CrewAI wrapper**: supplier ka decision CrewAI agent se, par `handle()` contract same. `requirements/dev3.txt` mein `crewai`.
4. (Stretch) Naya supplier agent (Sapphire) port 8004 — Dev4 se `config.py` mein port.
**Done =** smoke test PASS (leak-check bhi), logistics response mein sab CONTRACTS fields.

## Dev4 — Platform / Gateway / QA (branch `dev4/platform`)
**Kaam**
1. Sab ke PR review + merge order sambhalna (docs/GIT_WORKFLOW.md).
2. `shared/` ko stable rakhna; koi shared change chahiye to Dev4 karta hai.
3. Gateway: event persistence (JSON file), `/api/run` options (budget override), SSE (optional).
4. Docker/`docker-compose.yml` (optional), smoke test ko CI (`.github/workflows`) banana.
5. **Integration**: har 3-4 ghante `main` pull kar ke poora demo 3 baar chalana.
**Done =** `main` par hamesha smoke test PASS.

## Dev5 — Frontend & Pitch (branch `dev5/frontend`)
**Kaam**
1. `frontend/index.html` (no build step) polish: animations, packet pulses, logo, mobile.
2. Visualization add: negotiation chart, savings counter, timeline. Sirf `/api/*` use karein (CONTRACTS.md).
3. (Stretch) Next.js/React alag folder `frontend-next/` mein — purana `frontend/` delete mat karein jab tak naya ready na ho.
4. Slides + `docs/DEMO_SCRIPT.md` + 60-sec demo video backup.
**Done =** Run button → poori story screen par dikhe, backup video ready.

---
## Timeline (24h example)
| Time | Milestone |
|---|---|
| 0–1h | Sab setup, `run_all.py` chala kar dekhein, branches banayein |
| 1–8h | Apne folder ke kaam (Dev1..5) |
| 8h | **Merge #1** (sab PRs → main), smoke test |
| 8–18h | Stretch goals (LangGraph/CrewAI, 2nd supplier) |
| 18h | **Feature freeze + Merge #2** |
| 18–22h | Bug fix, demo rehearsal x3, backup video |
| 22–24h | Slides, submission |
