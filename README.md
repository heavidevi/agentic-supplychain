# 🧵 Agentic Supply Chain — A2A + MCP Hackathon Monorepo

Interloop (buyer) ko 50,000 socks ka rush order milta hai, yarn 20% kam hai. **Buyer Agent** apne **private MCP** se
data check karta hai, **A2A Agent Card** se Nishat ka **Supplier Agent** dhoondta hai, price negotiate karta hai
(dono ke secrets private rehte hain), phir **TCS Logistics Agent** se container book karta hai. Dashboard sab live dikhata hai.

## 1. Quick start (2 minute)

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python run_all.py
# browser: http://127.0.0.1:8000  ->  "Run Scenario" dabayein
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
| Port | Service | Folder | Owner |
|---|---|---|---|
| 8000 | Gateway + event bus + dashboard | `services/gateway`, `frontend/` | Dev4 / Dev5 |
| 8001 | Buyer agent (Interloop) | `services/buyer` | Dev2 |
| 8002 | Supplier agent (Nishat) | `services/supplier` | Dev3 |
| 8003 | Logistics agent (TCS) | `services/logistics` | Dev3 |
| 8101 / 8102 | Private MCP servers | `mcp_servers/` | Dev1 |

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
frontend/        index.html (zero-build dashboard)            (Dev5)
docs/ scripts/ run_all.py requirements/ .github/CODEOWNERS
```

## 5. Troubleshooting
- Port busy → purani `run_all.py` band karein / `config.py` mein port badlein.
- Dashboard par dot laal → woh service start nahi hui; terminal error dekhein.
- Data reset → `data/*.sqlite` delete karein ya "Run Scenario" (auto reset).
