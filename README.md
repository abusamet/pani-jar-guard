<div align="center">
  <img src="assets/banner.svg" alt="Pani Jar Guard" width="100%">
</div>

# Pani Jar Guard

**Every jar counted. Every deposit covered.** Offline audit for Bangladesh
jar-water delivery businesses: who holds your jars, whether deposits cover
them, who owes money, who is about to run out of water, and whether driver
counts reconcile — from two plain CSVs, in English or Bangla.

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![CI](https://github.com/abusamet/pani-jar-guard/actions/workflows/ci.yml/badge.svg)](https://github.com/abusamet/pani-jar-guard/actions/workflows/ci.yml)
[![Version](https://img.shields.io/badge/version-0.1.0-blue.svg)](CHANGELOG.md)
[![Python](https://img.shields.io/badge/python-3.9%2B-blue.svg)](pyproject.toml)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

## Why This Exists

A jar-water business does not just sell water — it **lends jars** that live
in customers' homes and offices. Most of the company's assets sit in other
people's kitchens, tracked on paper. So empties disappear, deposits taken
(or never taken) get disputed, closed customers keep jars, monthly dues are
guessed, and nobody knows who needs a refill until they call angry.

Paid SaaS ERPs exist for this, but a small supplier running a khata or a
spreadsheet needs a first step that costs nothing and works offline.
Pani Jar Guard is that step: export two CSVs, run one command, get the
truth about your jars.

## Key Features

- **Jars held per customer** — opening jars + delivered − returned, with
  over-return and data-error detection.
- **Deposit coverage** — expected deposit vs paid, shortfall, and the
  uncovered jar value at *your* replacement cost.
- **Dues** — opening due + charged − paid, per customer and in total.
- **Refill-due prediction** — average delivery interval per customer
  predicts the next refill date; overdue refills are flagged for today's
  route.
- **Driver reconciliation** — full out / empty back / net jars / cash gap
  per driver per day.
- **Area summary** — jars held, dues, refill-overdue, deposit shortfall
  by area for route planning.
- **Khata error detection** — duplicate delivery rows, unknown customers,
  charge-vs-price mismatches, route-day mismatches, damaged jars,
  closed/paused customers still holding jars, stale customers.
- **EN/BN reports** with ready-to-send message drafts, plus JSON and CSV
  output and a `--strict` exit code for automation.
- **Privacy by default** — phone numbers masked, zero network calls,
  Python standard library only.

## Architecture

<div align="center">
  <img src="assets/architecture.svg" alt="Architecture" width="100%">
</div>

`customers.csv` + `deliveries.csv` → audit engine (`pani_jar_guard/core.py`)
→ per-customer verdicts, driver reconciliation, area summary → text (EN/BN),
JSON, or CSV. The CLI (`pani_jar_guard/cli.py`) is a thin wrapper; the core
is importable for your own scripts and AI agents.

## Quick Start

No installation needed — clone and run (Python 3.9+):

```bash
git clone https://github.com/abusamet/pani-jar-guard.git
cd pani-jar-guard
python -m pani_jar_guard audit examples/customers.csv examples/deliveries.csv \
  --as-of 2026-12-30 --jar-cost 450 --deposit-per-jar 300
```

Verified output on the bundled fictional sample data (abridged):

```text
Pani Jar Guard — audit as of 2026-12-30
============================================================
Customers 4 (active 2) | jars with customers 18
Jar asset value Tk 8,100 | deposits held Tk 1,100 | deposit shortfall Tk 4,600 | uncovered Tk 7,150
Total due Tk 1,000 (2 customers) | refill overdue 2 | damaged jars 1
UNKNOWN_CUSTOMER rows: 1 (C999)

Per customer:
- C001 Rahim Uddin [Mirpur] jars=3 due=60 deposit_short=600 last=2026-12-19 refill=2026-12-26 verdict=DEPOSIT_SHORT flags=DEPOSIT_SHORT,DUE,REFILL_OVERDUE,DAMAGED_JARS
- C002 Office ABC [Uttara] jars=9 due=940 deposit_short=2,700 last=2026-12-21 refill=2026-12-28 verdict=DEPOSIT_SHORT flags=DEPOSIT_SHORT,DUE,MANY_JARS_HELD,REFILL_OVERDUE
- C003 Nusrat Jahan [Mirpur] jars=1 due=0 deposit_short=0 last=2026-12-06 refill=- verdict=CLOSED_HOLDING_JARS flags=CLOSED_HOLDING_JARS,ROUTE_DAY_MISMATCH
```

Use **your own** `--jar-cost` (replacement cost per jar) and
`--deposit-per-jar` (deposit you expect to hold). The sample values above
are illustrative, not market prices.

Bangla report, JSON, CSV, and strict mode for scripts:

```bash
python -m pani_jar_guard audit examples/customers.csv examples/deliveries.csv \
  --as-of 2026-12-30 --jar-cost 450 --deposit-per-jar 300 --lang bn
python -m pani_jar_guard audit examples/customers.csv examples/deliveries.csv \
  --as-of 2026-12-30 --jar-cost 450 --deposit-per-jar 300 --format json
python -m pani_jar_guard audit examples/customers.csv examples/deliveries.csv \
  --as-of 2026-12-30 --jar-cost 450 --deposit-per-jar 300 --format csv
# --strict exits 2 when critical flags or unknown-customer rows exist
```

### Your CSV format

`customers.csv`:
`customer_id,name,phone,area,route_day,price_per_jar,deposit_paid,opening_jars,opening_due,status`
(status: `active`, `paused`, or `closed`)

`deliveries.csv`:
`date,customer_id,full_delivered,empty_returned,damaged_returned,amount_charged,amount_paid,driver`
(one row per delivery stop; `damaged_returned` is a subset of `empty_returned`)

## Agentic Prompts & Automation

- [`prompts/system_agent.md`](prompts/system_agent.md) — system prompt for
  an AI operations assistant that turns audit output into a morning call
  list and customer message drafts, without inventing figures.
- [`prompts/automation_workflow.md`](prompts/automation_workflow.md) —
  nightly audit workflow: CSV export → audit JSON → agent drafts → human
  approval. Nothing is sent automatically.

## Honest Limitations

- This is an **auditor, not a POS/ERP**: no live tracking, QR scanning,
  billing, or messaging. It tells you what your records say.
- Refill prediction needs at least two past deliveries per customer and
  assumes a steady cadence.
- Results are only as good as the khata: unrecorded deliveries or returns
  will show up as wrong jar balances — which is itself a useful signal.
- Not published on PyPI; run from a clone as shown above.

## Roadmap

- Prepaid package balance (jars remaining) tracking.
- Dispenser/hand-pump asset tracking alongside jars.
- Route load sheet: tomorrow's full jars to load per area.
- Optional spreadsheet template with data validation.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Tests: `python -m pytest tests -q`
(17 tests). Sample data must stay obviously fictional.

## License

MIT — see [LICENSE](LICENSE). Copyright (c) 2026 Abu Samet Ibna Haque.
