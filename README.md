# Equiva — Proof Before Procurement

**Kaya AI Grand Challenge 2026 · Track 03 (Vertical Agents) · Student division**

> Status: **work in progress** (hackathon build, deadline 6 Dec 2026). This README will be completed before
> submission with measured results, the model disclosure, and full limitations.

Equiva is a suite of specialist agents, exposed over **MCP**, for engineering-aware equipment substitution. When a
specified chilled-water pump is late, Equiva extracts the specification with page citations. It discovers candidate
pumps, then proves with deterministic physics whether each one works in the actual system across several operating
scenarios. It tests whether a permitted modification makes a near-miss viable, and asks suppliers targeted
clarification questions, reverifying when they reply. Finally it levels the bids, forecasts when the equipment can
really be in service, and gates the purchase order behind engineer, manager and procurement approvals.

*Matching equipment specifications does not imply engineering compatibility.
An earlier delivery does not imply earlier commissioning.*

## Quick start
```bash
py -3.12 -m venv .venv                # macOS/Linux: python3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env                # optional: GEMINI_API_KEY + GEMINI_MODEL; without them, labelled FIXTURE mode
.venv\Scripts\python scripts\make_demo_docs.py
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m uvicorn equiva.api.main:app --port 8000      # http://127.0.0.1:8000
.venv\Scripts\python scripts\mcp_demo_client.py                      # list MCP tools
```

## MCP
`python -m equiva.mcp_server` (stdio) or `python -m equiva.mcp_server --http --port 8765`. `.mcp.json` registers it
for Claude Code. Equiva is MCP-compatible; it is **not** connected to Kaya's Amber.

## Data and honesty
All demo manufacturers, products, vendors, prices, e-mails, datasheets and the nameplate image are **synthetic**
(see `data/demo/README.md`). Supplier e-mail is simulated by default. The role switcher in the UI is for the demo
and is **not authentication**. All outputs are engineering screening results that require responsible engineering
review.

## Team
Mahak (IIT Hyderabad) · Udit (affiliation TBD). Track 03 — Vertical Agents, Student division.
