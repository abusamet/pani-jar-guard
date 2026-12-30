# SPDX-License-Identifier: MIT
import json

from pani_jar_guard.cli import main
from pani_jar_guard.core import mask_phone, render_csv, render_text, audit, read_customers, read_deliveries
import io
from datetime import date


def test_mask_phone():
    assert mask_phone("01711000001") == "017***001"
    assert mask_phone("") == ""


def test_cli_text_and_strict(tmp_path, capsys):
    c = tmp_path / "customers.csv"; d = tmp_path / "deliveries.csv"
    c.write_text("customer_id,name,phone,area,route_day,price_per_jar,deposit_paid,opening_jars,opening_due,status\n"
                 "C1,Shop,01711000001,Mirpur,saturday,60,0,0,0,closed\n")
    d.write_text("date,customer_id,full_delivered,empty_returned,damaged_returned,amount_charged,amount_paid,driver\n"
                 "2026-12-05,C1,1,0,0,60,60,A\n")
    rc = main(["audit", str(c), str(d), "--as-of", "2026-12-30", "--jar-cost", "450",
               "--deposit-per-jar", "300", "--strict"])
    out = capsys.readouterr().out
    assert rc == 2  # closed customer still holding a jar
    assert "CLOSED_HOLDING_JARS" in out


def test_cli_json(tmp_path, capsys):
    c = tmp_path / "customers.csv"; d = tmp_path / "deliveries.csv"
    c.write_text("customer_id,name,phone,area,route_day,price_per_jar,deposit_paid,opening_jars,opening_due,status\n"
                 "C1,Shop,01711000001,Mirpur,saturday,60,300,0,0,active\n")
    d.write_text("date,customer_id,full_delivered,empty_returned,damaged_returned,amount_charged,amount_paid,driver\n"
                 "2026-12-05,C1,1,1,0,60,60,A\n")
    rc = main(["audit", str(c), str(d), "--as-of", "2026-12-06", "--format", "json"])
    data = json.loads(capsys.readouterr().out)
    assert rc == 0 and data["totals"]["customers"] == 1


def test_render_bn_and_csv():
    report = audit(read_customers(io.StringIO(
        "customer_id,name,phone,area,route_day,price_per_jar,deposit_paid,opening_jars,opening_due,status\n"
        "C1,Shop,01711000001,Mirpur,saturday,60,0,1,100,active\n")),
        read_deliveries(io.StringIO(
            "date,customer_id,full_delivered,empty_returned,damaged_returned,amount_charged,amount_paid,driver\n")),
        as_of=date(2026, 12, 30), jar_cost=450, deposit_per_jar=300)
    assert "পানি জার গার্ড" in render_text(report, lang="bn")
    assert "customer_id" in render_csv(report).splitlines()[0]
