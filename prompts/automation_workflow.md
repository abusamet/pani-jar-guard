# Automation Workflow — Nightly Jar Audit

Goal: know every morning who holds your jars, who owes, and who needs water.

1. Export or update `customers.csv` and `deliveries.csv` from your khata /
   spreadsheet. Keep one row per delivery stop; record full delivered,
   empty returned, damaged returned, charged, paid, and driver.
2. Run the audit (exit code 2 with `--strict` means critical rows exist):

   ```bash
   python -m pani_jar_guard audit customers.csv deliveries.csv \
     --jar-cost 450 --deposit-per-jar 300 --strict --format json > audit.json
   ```

   Use YOUR real jar replacement cost and deposit per jar — the numbers
   above are the sample values from the examples.
3. Feed `audit.json` to an AI agent with `prompts/system_agent.md` to draft
   the morning call list and customer messages. A human approves every
   message before it is sent.
4. Weekly: review `DEPOSIT_SHORT` and `MANY_JARS_HELD` customers and collect
   empties or top up deposits on the next route day.
5. Monthly: compare jars with customers against physical stock. A gap means
   unrecorded deliveries, lost jars, or khata errors — investigate before
   writing anything off.

Safety: this workflow sends nothing by itself. No auto-messaging, no
auto-billing. Drafts only, owner approves.
