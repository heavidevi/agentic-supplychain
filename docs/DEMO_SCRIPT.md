# Demo Script (3 min) — Owner: Dev5

1. **Problem (30s):** "Europe se 50,000 socks ka rush order. Interloop ke paas yarn 20% kam. Aaj ye email/phone par din lagate hain."
2. **Architecture slide (30s):** "Har company ka apna AI agent. **MCP** = agent apne private data se. **A2A** = agents aapas mein, Agent Card se ek doosre ko dhoondte hain. Koi central server company data nahi dekhta."
3. **Live demo (90s):** Dashboard → *Run Scenario*.
   - Left: Interloop ka secret budget (sirf judge dekh raha hai).
   - Middle: negotiation chart — bid ↑, ask ↓, 3 rounds mein deal.
   - Right: PO, TCS tracking, savings.
   - Bottom-left: **Privacy audit ✅** — Nishat ka floor price kisi ko nahi mila.
4. **Close (30s):** "Aaj 3 agents; kal 100 suppliers. Protocols standard hain — LangGraph, CrewAI kuch bhi plug ho sakta hai."

## Judge Q&A
- *LLM kahan hai?* Decision logic deterministic (reliable demo); LLM optional (`LLM_API_KEY`) message likhne mein. Agents framework-agnostic: LangGraph/CrewAI wrapper `handle()` contract par.
- *Real MCP/A2A?* A2A: Agent Card + JSON-RPC `message/send`. MCP: JSON-RPC `tools/list`/`tools/call`; official SDK swap sirf Dev1 ka kaam.
- *Privacy proof?* `/api/audit` event log scan karta hai secret numbers ke liye.
- *Scale?* Naya supplier = naya agent + port; buyer Agent Card se discover karta hai.

## Backup plan
Wifi/laptop fail → 60-sec recorded video. Demo se pehle `python scripts/smoke_test.py`.
