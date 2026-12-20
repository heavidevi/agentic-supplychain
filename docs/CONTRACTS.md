# Contracts (FROZEN) — change sirf PR + sab ki approval se

## Ports
gateway 8000 · buyer 8001 · supplier 8002 · logistics 8003 · interloop_mcp 8101 · nishat_mcp 8102 (`shared/config.py`)

## A2A transport
`POST {agent}/a2a` body: JSON-RPC 2.0 `message/send`, payload `params.message.parts[0].data = {...}` (neeche ke dicts).
Reply: `result.parts[0].data = {...}`. Agent Card: `GET /.well-known/agent.json`.
Python: `from shared.a2a import send, fetch_card`.

## A2A messages (field `type` hamesha hota hai)
| From → To | type | Fields |
|---|---|---|
| gateway → buyer | `start_order` | — |
| buyer → supplier | `rfq` | `qty_kg`, `product` |
| supplier → buyer | `quote` | `session`, `price`, `qty_kg`, `round`=0 |
| buyer → supplier | `offer` | `session`, `price`, `round`, `message` |
| supplier → buyer | `counter` | `session`, `price`, `round`, `message` |
| supplier → buyer | `accept` | `session`, `price`, `round` |
| buyer → supplier | `confirm` | `session`, `price` |
| supplier → buyer | `confirmed` | `po_id`, `price`, `qty_kg` |
| buyer → logistics | `book` | `qty_kg`, `origin`, `destination` |
| logistics → buyer | `booked` | `tracking_id`, `legs[]`, `eta_days`, `carrier`, `sla_penalty_pct`, `note` |
| any | `reject` | `reason` |

## MCP tools (`shared.mcp.call_tool(server, tool, args, caller=)`)
- `interloop_mcp`: `get_inventory`, `get_order`, `get_budget` (SECRET), `reset`
- `nishat_mcp`: `get_stock`, `get_pricing` (SECRET), `reserve_stock(kg)`, `reset`
- Rule: MCP result values event bus par **nahi** bhejte (call_tool khud sirf tool ka naam emit karta hai).

## Event bus (`shared.events.emit(kind, source, target, text, data)`)
`kind` = `info | a2a | mcp | result | error`. `source/target` ∈ `buyer supplier logistics interloop_mcp nishat_mcp gateway`.
`data.step` (optional) = `shortage | discovery`. Final `result` event `data`: `status, po_id, qty_kg, agreed_price, list_price,
total_PKR, savings_vs_list_PKR, tracking_id, eta_days, legs, note`.
Dashboard sirf in events/fields par depend karta hai — naya field add karna theek, purana rename/delete mat karo.

## Gateway HTTP (Dev5 yeh use karta hai)
`POST /api/run` · `GET /api/events?since=N` · `GET /api/status` · `GET /api/private` · `GET /api/audit`
