# SPDX-License-Identifier: MIT
import io
import json
from datetime import date

from pani_jar_guard.cli import main
from pani_jar_guard.core import audit, has_critical, mask_phone, read_customers, read_deliveries, render_csv, render_text

CUSTOMERS = """customer_id,name,phone,area,route_day,price_per_jar,deposit_paid,opening_jars,opening_due,status
C001,Rahim Uddin,01711000001,Mirpur,saturday,60,300,1,0,active
C002,Office ABC,01711000002,Uttara,monday,55,0,2,500,active
C003,Nusrat Jahan,01711000003,Mirpur,saturday,60,600,0,0,closed
"""
DELIVERIES = """date,customer_id,full_delivered,empty_returned,damaged_returned,amount_charged,amount_paid,driver
2026-12-05,C001,2,1,0,120,120,Driver A
2026-12-12,C001,2,2,0,120,60,Driver A
2026-12-19,C001,2,1,1,120,120,Driver A
2026-12-07,C002,4,1,0,220,0,Driver B
2026-12-14,C002,4,2,0,220,220,Driver B
2026-12-06,C003,1,0,0,60,60,Driver A
"""


def run(deliveries=DELIVERIES, customers=CUSTOMERS, **kw):
    kw.setdefault("as_of", date(2026, 12, 30))
    kw.setdefault("jar_cost", 450)
    kw.setdefault("deposit_per_jar", 300)
    return audit(read_customers(io.StringIO(customers)),
                 read_deliveries(io.StringIO(deliveries)), **kw)


def by_id(report, cid):
    return next(c for c in report["customers"] if c["customer_id"] == cid)


def test_jars_held_includes_opening():
    # C001: opening 1 + delivered 6 - returned 4 = 3
    assert by_id(run(), "C001")["jars_held"] == 3


def test_due_includes_opening_and_unpaid():
    # C002: opening 500 + 220 unpaid = 720
    assert by_id(run(), "C002")["due"] == 720
    assert "DUE" in by_id(run(), "C002")["flags"]


def test_deposit_shortfall_and_uncovered():
    c2 = by_id(run(), "C002")  # holds 2+8-3=7 jars, no deposit
    assert c2["jars_held"] == 7
    assert c2["deposit_expected"] == 2100
    assert c2["deposit_shortfall"] == 2100
    assert c2["uncovered_jar_value"] == 7 * 450
    assert "DEPOSIT_SHORT" in c2["flags"]
    assert "MANY_JARS_HELD" in c2["flags"]


def test_closed_holding_jars_is_critical():
    r = run()
    assert "CLOSED_HOLDING_JARS" in by_id(r, "C003")["flags"]
    assert has_critical(r)


def test_refill_prediction_from_interval():
    c1 = by_id(run(), "C001")  # weekly on Saturdays, last 19 Dec
    assert c1["avg_interval_days"] == 7
    assert c1["predicted_refill_on"] == "2026-12-26"
    assert "REFILL_OVERDUE" in c1["flags"]


def test_damaged_flag():
    assert "DAMAGED_JARS" in by_id(run(), "C001")["flags"]


def test_over_return_flag():
    d = DELIVERIES + "2026-12-20,C003,0,5,0,0,0,Driver A\n"
    assert "OVER_RETURN" in by_id(run(d), "C003")["flags"]


def test_unknown_customer_counted():
    d = DELIVERIES + "2026-12-20,C999,1,0,0,60,60,Driver A\n"
    r = run(d)
    assert r["totals"]["unknown_customer_rows"] == 1
    assert r["unknown_customers"] == ["C999"]
    assert has_critical(r)


def test_duplicate_delivery_detected():
    d = DELIVERIES + "2026-12-05,C001,2,1,0,120,120,Driver A\n"
    r = run(d)
    assert r["totals"]["duplicate_delivery_groups"] == 1


def test_driver_reconciliation():
    r = run()
    row = next(d for d in r["drivers"] if d["driver"] == "Driver B" and d["date"] == "2026-12-07")
    assert row["full_out"] == 4 and row["empty_back"] == 1
    assert row["net_jars_out"] == 3 and row["cash_gap"] == 220


def test_route_day_mismatch():
    # 2026-12-06 is a Sunday; C001 route_day is Saturday.
    d = DELIVERIES + "2026-12-06,C001,1,1,0,60,60,Driver A\n"
    assert by_id(run(d), "C001")["route_day_mismatches"] == 1


def test_charge_mismatch():
    d = DELIVERIES.replace("2026-12-05,C001,2,1,0,120,120", "2026-12-05,C001,2,1,0,999,120")
    assert by_id(run(d), "C001")["charge_mismatches"] == 1


def test_stale_and_never_delivered():
    cust = CUSTOMERS + "C004,New Shop,01711000004,Badda,wednesday,50,0,0,0,active\n"
    r = run(customers=cust)
    assert "NEVER_DELIVERED" in by_id(r, "C004")["flags"]
    r2 = run(customers=cust, stale_days=14)
    assert "STALE_NO_DELIVERY" in by_id(r2, "C002")["flags"]
