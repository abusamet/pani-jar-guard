# SPDX-License-Identifier: MIT
"""Core audit logic for Pani Jar Guard.

A jar-water business does not really sell water by the jar alone: it lends
returnable jars that sit in customers' homes and offices. This module audits
two plain CSV exports (customers + deliveries) completely offline and answers
four questions a paper khata usually cannot:

1. Who is holding how many of our jars right now?
2. Does the deposit we took actually cover those jars?
3. Who owes money, and who is about to run out of water (refill due)?
4. Do driver counts (full out / empty back / cash) reconcile?

All money figures come from the seller's own CSVs and CLI parameters.
Nothing here invents a price, a deposit, or a jar cost.
"""
from __future__ import annotations

import csv
import io
import statistics
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
CRITICAL_FLAGS = {"DATA_ERROR", "CLOSED_HOLDING_JARS", "UNKNOWN_CUSTOMER", "OVER_RETURN"}


def _num(value, default=0.0):
    try:
        return float(str(value).strip().replace(",", "") or default)
    except (TypeError, ValueError):
        return float(default)


def _int(value, default=0):
    return int(round(_num(value, default)))


def _parse_date(value) -> Optional[date]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def mask_phone(phone: str) -> str:
    digits = "".join(ch for ch in str(phone or "") if ch.isdigit())
    if len(digits) < 7:
        return "***" if digits else ""
    return digits[:3] + "***" + digits[-3:]


@dataclass
class Customer:
    customer_id: str
    name: str
    phone: str = ""
    area: str = ""
    route_day: str = ""
    price_per_jar: float = 0.0
    deposit_paid: float = 0.0
    opening_jars: int = 0
    opening_due: float = 0.0
    status: str = "active"


@dataclass
class Delivery:
    day: Optional[date]
    customer_id: str
    full_delivered: int = 0
    empty_returned: int = 0
    damaged_returned: int = 0
    amount_charged: float = 0.0
    amount_paid: float = 0.0
    driver: str = ""


@dataclass
class CustomerAudit:
    customer_id: str
    name: str
    phone_masked: str
    area: str
    route_day: str
    status: str
    jars_held: int
    jar_asset_value: float
    deposit_paid: float
    deposit_expected: float
    deposit_shortfall: float
    uncovered_jar_value: float
    due: float
    total_delivered: int
    total_returned: int
    damaged_returned: int
    return_ratio: Optional[float]
    last_delivery: Optional[str]
    days_since_delivery: Optional[int]
    avg_interval_days: Optional[float]
    jars_per_day: Optional[float]
    predicted_refill_on: Optional[str]
    route_day_mismatches: int
    charge_mismatches: int
    flags: List[str] = field(default_factory=list)
    verdict: str = "OK"
    message_en: str = ""
    message_bn: str = ""


def read_customers(source) -> List[Customer]:
    rows = _read_rows(source)
    out = []
    for r in rows:
        cid = str(r.get("customer_id") or "").strip()
        if not cid:
            continue
        out.append(Customer(
            customer_id=cid,
            name=str(r.get("name") or cid).strip(),
            phone=str(r.get("phone") or "").strip(),
            area=str(r.get("area") or "").strip(),
            route_day=str(r.get("route_day") or "").strip().lower(),
            price_per_jar=_num(r.get("price_per_jar")),
            deposit_paid=_num(r.get("deposit_paid")),
            opening_jars=_int(r.get("opening_jars")),
            opening_due=_num(r.get("opening_due")),
            status=(str(r.get("status") or "active").strip().lower() or "active"),
        ))
    return out


def read_deliveries(source) -> List[Delivery]:
    rows = _read_rows(source)
    out = []
    for r in rows:
        cid = str(r.get("customer_id") or "").strip()
        if not cid:
            continue
        out.append(Delivery(
            day=_parse_date(r.get("date")),
            customer_id=cid,
            full_delivered=_int(r.get("full_delivered")),
            empty_returned=_int(r.get("empty_returned")),
            damaged_returned=_int(r.get("damaged_returned")),
            amount_charged=_num(r.get("amount_charged")),
            amount_paid=_num(r.get("amount_paid")),
            driver=str(r.get("driver") or "").strip(),
        ))
    return out


def _read_rows(source) -> List[dict]:
    if hasattr(source, "read"):
        text = source.read()
        if isinstance(text, bytes):
            text = text.decode("utf-8-sig")
        return list(csv.DictReader(io.StringIO(text)))
    path = Path(source)
    with path.open(newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def _messages(a: "CustomerAudit") -> None:
    bits_en, bits_bn = [], []
    if a.jars_held > 0:
        bits_en.append(f"{a.jars_held} jar(s) are with you")
        bits_bn.append(f"আপনার কাছে {a.jars_held}টি জার আছে")
    if a.due > 0:
        bits_en.append(f"due Tk {a.due:,.0f}")
        bits_bn.append(f"বকেয়া {a.due:,.0f} টাকা")
    if a.deposit_shortfall > 0:
        bits_en.append(f"deposit short by Tk {a.deposit_shortfall:,.0f}")
        bits_bn.append(f"জামানত {a.deposit_shortfall:,.0f} টাকা কম আছে")
    if "REFILL_OVERDUE" in a.flags:
        bits_en.append("your refill looks due — shall we deliver?")
        bits_bn.append("আপনার পানি শেষ হওয়ার সময় হয়েছে — ডেলিভারি পাঠাবো?")
    a.message_en = ("Assalamu alaikum " + a.name + ", " + "; ".join(bits_en) + ".") if bits_en else ""
    a.message_bn = ("আসসালামু আলাইকুম " + a.name + ", " + "; ".join(bits_bn) + "।") if bits_bn else ""


def audit(customers: Sequence[Customer], deliveries: Sequence[Delivery],
          as_of: Optional[date] = None, jar_cost: float = 0.0,
          deposit_per_jar: float = 0.0, stale_days: int = 21,
          held_warn_jars: int = 4) -> dict:
    """Run the full audit and return a JSON-serialisable report dict."""
    as_of = as_of or date.today()
    by_id = {c.customer_id: c for c in customers}
    per_customer: Dict[str, List[Delivery]] = defaultdict(list)
    unknown: List[Delivery] = []
    for d in deliveries:
        if d.customer_id in by_id:
            per_customer[d.customer_id].append(d)
        else:
            unknown.append(d)

    audits: List[CustomerAudit] = []
    for c in customers:
        rows = sorted(per_customer.get(c.customer_id, []),
                      key=lambda d: d.day or date.min)
        delivered = sum(d.full_delivered for d in rows)
        returned = sum(d.empty_returned for d in rows)
        damaged = sum(d.damaged_returned for d in rows)
        jars_held = c.opening_jars + delivered - returned
        due = round(c.opening_due + sum(d.amount_charged - d.amount_paid for d in rows), 2)
        asset_value = round(max(jars_held, 0) * jar_cost, 2)
        deposit_expected = round(max(jars_held, 0) * deposit_per_jar, 2)
        deposit_shortfall = round(max(deposit_expected - c.deposit_paid, 0.0), 2)
        uncovered = round(max(asset_value - c.deposit_paid, 0.0), 2)

        delivery_days = sorted({d.day for d in rows if d.day and d.full_delivered > 0})
        last = delivery_days[-1] if delivery_days else None
        days_since = (as_of - last).days if last else None
        intervals = [(b - a).days for a, b in zip(delivery_days, delivery_days[1:]) if (b - a).days > 0]
        avg_interval = round(statistics.mean(intervals), 2) if intervals else None
        jars_per_day = None
        if delivery_days and delivered > 0:
            span = max((delivery_days[-1] - delivery_days[0]).days, 1)
            jars_per_day = round(delivered / span, 3) if len(delivery_days) > 1 else None
        predicted = None
        if last and avg_interval:
            predicted = last + timedelta(days=max(round(avg_interval), 1))

        route_mismatch = 0
        if c.route_day in WEEKDAYS:
            route_mismatch = sum(1 for d in rows if d.day and WEEKDAYS[d.day.weekday()] != c.route_day)
        charge_mismatch = 0
        if c.price_per_jar > 0:
            charge_mismatch = sum(
                1 for d in rows
                if d.full_delivered > 0 and abs(d.amount_charged - d.full_delivered * c.price_per_jar) > 0.5)

        flags: List[str] = []
        if jars_held < 0:
            flags.append("OVER_RETURN")
        if damaged > returned:
            flags.append("DATA_ERROR")
        if c.status == "closed" and jars_held > 0:
            flags.append("CLOSED_HOLDING_JARS")
        if c.status == "closed" and due > 0:
            flags.append("CLOSED_WITH_DUE")
        if deposit_shortfall > 0:
            flags.append("DEPOSIT_SHORT")
        if due > 0:
            flags.append("DUE")
        if due < 0:
            flags.append("OVERPAID")
        if jars_held >= held_warn_jars and uncovered > 0:
            flags.append("MANY_JARS_HELD")
        if c.status == "active" and predicted and as_of >= predicted:
            flags.append("REFILL_OVERDUE")
        if c.status == "active" and days_since is not None and days_since >= stale_days:
            flags.append("STALE_NO_DELIVERY")
        if c.status == "active" and last is None:
            flags.append("NEVER_DELIVERED")
        if c.status == "paused" and jars_held > 0:
            flags.append("PAUSED_HOLDING_JARS")
        if damaged > 0:
            flags.append("DAMAGED_JARS")
        if route_mismatch:
            flags.append("ROUTE_DAY_MISMATCH")
        if charge_mismatch:
            flags.append("CHARGE_MISMATCH")

        priority = ["OVER_RETURN", "DATA_ERROR", "CLOSED_HOLDING_JARS", "DEPOSIT_SHORT",
                    "DUE", "REFILL_OVERDUE", "STALE_NO_DELIVERY", "MANY_JARS_HELD"]
        verdict = next((f for f in priority if f in flags), "OK" if not flags else flags[0])

        a = CustomerAudit(
            customer_id=c.customer_id, name=c.name, phone_masked=mask_phone(c.phone),
            area=c.area, route_day=c.route_day, status=c.status,
            jars_held=jars_held, jar_asset_value=asset_value,
            deposit_paid=round(c.deposit_paid, 2), deposit_expected=deposit_expected,
            deposit_shortfall=deposit_shortfall, uncovered_jar_value=uncovered,
            due=due, total_delivered=delivered, total_returned=returned,
            damaged_returned=damaged,
            return_ratio=round(returned / delivered, 3) if delivered else None,
            last_delivery=last.isoformat() if last else None,
            days_since_delivery=days_since, avg_interval_days=avg_interval,
            jars_per_day=jars_per_day,
            predicted_refill_on=predicted.isoformat() if predicted else None,
            route_day_mismatches=route_mismatch, charge_mismatches=charge_mismatch,
            flags=flags, verdict=verdict)
        _messages(a)
        audits.append(a)

    # Duplicate delivery rows (same customer, day, driver, counts) — a classic
    # double-entry in the khata that inflates jars held and dues.
    seen: Dict[tuple, int] = defaultdict(int)
    for d in deliveries:
        seen[(d.customer_id, d.day.isoformat() if d.day else "", d.driver,
              d.full_delivered, d.empty_returned, d.amount_charged)] += 1
    duplicates = [{"customer_id": k[0], "date": k[1], "driver": k[2], "count": v}
                  for k, v in sorted(seen.items()) if v > 1]

    # Driver reconciliation: full out vs empty back vs cash per driver-day.
    driver_days: Dict[tuple, dict] = {}
    for d in deliveries:
        key = (d.driver or "(no driver)", d.day.isoformat() if d.day else "(no date)")
        row = driver_days.setdefault(key, {"driver": key[0], "date": key[1],
                                           "full_out": 0, "empty_back": 0,
                                           "charged": 0.0, "cash_collected": 0.0, "stops": 0})
        row["full_out"] += d.full_delivered
        row["empty_back"] += d.empty_returned
        row["charged"] = round(row["charged"] + d.amount_charged, 2)
        row["cash_collected"] = round(row["cash_collected"] + d.amount_paid, 2)
        row["stops"] += 1
    driver_rows = []
    for row in sorted(driver_days.values(), key=lambda r: (r["date"], r["driver"])):
        row = dict(row)
        row["net_jars_out"] = row["full_out"] - row["empty_back"]
        row["cash_gap"] = round(row["charged"] - row["cash_collected"], 2)
        driver_rows.append(row)

    # Route summary by area.
    routes: Dict[str, dict] = {}
    for a in audits:
        key = a.area or "(no area)"
        row = routes.setdefault(key, {"area": key, "customers": 0, "jars_held": 0,
                                      "due": 0.0, "refill_overdue": 0, "deposit_shortfall": 0.0})
        row["customers"] += 1
        row["jars_held"] += max(a.jars_held, 0)
        row["due"] = round(row["due"] + max(a.due, 0.0), 2)
        row["deposit_shortfall"] = round(row["deposit_shortfall"] + a.deposit_shortfall, 2)
        if "REFILL_OVERDUE" in a.flags:
            row["refill_overdue"] += 1

    totals = {
        "customers": len(audits),
        "active_customers": sum(1 for a in audits if a.status == "active"),
        "jars_with_customers": sum(max(a.jars_held, 0) for a in audits),
        "jar_asset_value": round(sum(a.jar_asset_value for a in audits), 2),
        "deposits_held": round(sum(a.deposit_paid for a in audits), 2),
        "deposit_shortfall": round(sum(a.deposit_shortfall for a in audits), 2),
        "uncovered_jar_value": round(sum(a.uncovered_jar_value for a in audits), 2),
        "total_due": round(sum(max(a.due, 0.0) for a in audits), 2),
        "customers_with_due": sum(1 for a in audits if a.due > 0),
        "refill_overdue": sum(1 for a in audits if "REFILL_OVERDUE" in a.flags),
        "stale_customers": sum(1 for a in audits if "STALE_NO_DELIVERY" in a.flags),
        "damaged_jars": sum(a.damaged_returned for a in audits),
        "unknown_customer_rows": len(unknown),
        "duplicate_delivery_groups": len(duplicates),
        "critical_customers": sum(1 for a in audits if CRITICAL_FLAGS & set(a.flags)),
    }
    return {
        "as_of": as_of.isoformat(), "jar_cost": jar_cost,
        "deposit_per_jar": deposit_per_jar, "totals": totals,
        "customers": [asdict(a) for a in audits],
        "drivers": driver_rows,
        "routes": sorted(routes.values(), key=lambda r: r["area"]),
        "duplicates": duplicates,
        "unknown_customers": sorted({d.customer_id for d in unknown}),
    }


def has_critical(report: dict) -> bool:
    return bool(report["totals"]["critical_customers"] or report["totals"]["unknown_customer_rows"])


def render_text(report: dict, lang: str = "en") -> str:
    t = report["totals"]
    bn = lang == "bn"
    lines = []
    lines.append(("পানি জার গার্ড — অডিট " if bn else "Pani Jar Guard — audit as of ") + report["as_of"])
    lines.append("=" * 60)
    if bn:
        lines.append(f"গ্রাহক {t['customers']} (সক্রিয় {t['active_customers']}) | গ্রাহকের কাছে জার {t['jars_with_customers']}টি")
        lines.append(f"জারের মূল্য {t['jar_asset_value']:,.0f} টাকা | জামানত জমা {t['deposits_held']:,.0f} | জামানত ঘাটতি {t['deposit_shortfall']:,.0f} | অনাবৃত মূল্য {t['uncovered_jar_value']:,.0f}")
        lines.append(f"মোট বকেয়া {t['total_due']:,.0f} টাকা ({t['customers_with_due']} জন) | রিফিল বকেয়া {t['refill_overdue']} জন | ক্ষতিগ্রস্ত জার {t['damaged_jars']}টি")
    else:
        lines.append(f"Customers {t['customers']} (active {t['active_customers']}) | jars with customers {t['jars_with_customers']}")
        lines.append(f"Jar asset value Tk {t['jar_asset_value']:,.0f} | deposits held Tk {t['deposits_held']:,.0f} | deposit shortfall Tk {t['deposit_shortfall']:,.0f} | uncovered Tk {t['uncovered_jar_value']:,.0f}")
        lines.append(f"Total due Tk {t['total_due']:,.0f} ({t['customers_with_due']} customers) | refill overdue {t['refill_overdue']} | damaged jars {t['damaged_jars']}")
    if t["unknown_customer_rows"]:
        lines.append(f"UNKNOWN_CUSTOMER rows: {t['unknown_customer_rows']} ({', '.join(report['unknown_customers'])})")
    if report["duplicates"]:
        lines.append(f"Duplicate delivery groups: {len(report['duplicates'])}")
    lines.append("")
    lines.append("গ্রাহকভিত্তিক:" if bn else "Per customer:")
    for a in report["customers"]:
        flags = ",".join(a["flags"]) if a["flags"] else "-"
        lines.append(
            f"- {a['customer_id']} {a['name']} [{a['area'] or '-'}] jars={a['jars_held']} "
            f"due={a['due']:,.0f} deposit_short={a['deposit_shortfall']:,.0f} "
            f"last={a['last_delivery'] or '-'} refill={a['predicted_refill_on'] or '-'} "
            f"verdict={a['verdict']} flags={flags}")
        msg = a["message_bn"] if bn else a["message_en"]
        if msg and a["verdict"] != "OK":
            lines.append(f"    draft: {msg}")
    lines.append("")
    lines.append("ড্রাইভার মিল:" if bn else "Driver reconciliation (full out / empty back / cash):")
    for d in report["drivers"]:
        lines.append(f"- {d['date']} {d['driver']}: stops={d['stops']} full_out={d['full_out']} "
                     f"empty_back={d['empty_back']} net_out={d['net_jars_out']} "
                     f"charged={d['charged']:,.0f} cash={d['cash_collected']:,.0f} gap={d['cash_gap']:,.0f}")
    lines.append("")
    lines.append("এলাকাভিত্তিক:" if bn else "By area:")
    for r in report["routes"]:
        lines.append(f"- {r['area']}: customers={r['customers']} jars_held={r['jars_held']} "
                     f"due={r['due']:,.0f} refill_overdue={r['refill_overdue']} deposit_short={r['deposit_shortfall']:,.0f}")
    return "\n".join(lines)


def render_csv(report: dict) -> str:
    buf = io.StringIO()
    fields = ["customer_id", "name", "phone_masked", "area", "route_day", "status",
              "jars_held", "jar_asset_value", "deposit_paid", "deposit_shortfall",
              "uncovered_jar_value", "due", "last_delivery", "predicted_refill_on",
              "verdict", "flags"]
    writer = csv.DictWriter(buf, fieldnames=fields)
    writer.writeheader()
    for a in report["customers"]:
        row = {k: a.get(k, "") for k in fields}
        row["flags"] = ";".join(a["flags"])
        writer.writerow(row)
    return buf.getvalue()
