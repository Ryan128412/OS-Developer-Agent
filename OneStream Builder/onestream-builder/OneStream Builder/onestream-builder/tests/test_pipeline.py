import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "samples"))

import make_sample  # noqa: E402
from osbuilder import load_config, run  # noqa: E402
from osbuilder.xml_validator.validate_onestream_xml import validate_bytes  # noqa: E402


def _errors(res):
    return [i for i in res.project.issues if i.level == "ERROR"]


def _expected(res, entity, account):
    df = res.tables["expected"]
    row = df[(df["entity"] == entity) & (df["account"] == account)]
    return float(row["expected"].sum())


def test_sample_runs_clean_from_excel(tmp_path):
    path = make_sample.write(tmp_path / "sample.xlsx")
    res = run([path], load_config())
    assert not _errors(res), _errors(res)
    for name in ("metadata.xml", "cube_views.xml", "dashboards.xml", "security.xml",
                 "validation_report.xlsx", "LOAD_ORDER.txt"):
        assert name in res.files
    assert res.zip_bytes()[:2] == b"PK"


def test_generated_xml_passes_skill_validator():
    res = run(config=load_config(), sheets=make_sample.sheets())
    for name in ("cube_views.xml", "dashboards.xml"):
        rep = validate_bytes(res.files[name].encode("utf-8"), name)
        assert not rep.errors, (name, rep.errors)
        assert not rep.warnings, (name, rep.warnings)
    for name in ("metadata.xml", "security.xml"):
        ET.fromstring(res.files[name].encode("utf-8"))


def test_cube_views_planned_from_hierarchy():
    res = run(config=load_config(), sheets=make_sample.sheets())
    names = {r["name"]: r for r in res.reports}
    assert set(names) == {"TB_TotalAssets", "TB_TotalLiabilitiesEquity", "TB_NetIncome", "TB_Validation"}
    assert names["TB_TotalAssets"]["view"] == "YTD"
    assert names["TB_NetIncome"]["view"] == "Periodic"
    assert "|!Param_TB_Entity!|" in res.files["cube_views.xml"]


def test_expected_values_tie_out():
    res = run(config=load_config(), sheets=make_sample.sheets())
    assert _expected(res, "US_Ops", "TotalAssets") == 800
    assert _expected(res, "US_Ops", "TotalLiabilitiesEquity") == 600
    assert _expected(res, "US_Ops", "NetIncome") == 200
    assert _expected(res, "CA_Ops", "OpEx") == 100
    assert (res.tables["tieout"]["status"] == "OK").all()


def test_unmapped_account_is_an_error():
    sheets = make_sample.sheets()
    sheets["AccountMapping"] = sheets["AccountMapping"][sheets["AccountMapping"]["Source Account"] != "60200"]
    res = run(config=load_config(), sheets=sheets)
    msgs = [i.message for i in _errors(res)]
    assert any("60200" in m and "not mapped" in m for m in msgs), msgs
    assert (res.tables["tieout"]["status"] == "UNMAPPED AMOUNTS").any()


def test_out_of_balance_tb_is_an_error():
    sheets = make_sample.sheets()
    sheets["TrialBalance"].loc[0, "Amount"] = 999
    res = run(config=load_config(), sheets=sheets)
    assert any("out of balance" in i.message for i in _errors(res))


def test_security_sets_entity_groups():
    res = run(config=load_config(), sheets=make_sample.sheets())
    us = res.project.entities.members["US_Ops"]
    assert us.properties["ReadDataGroup"] == "US_Finance"
    assert us.properties["ReadWriteDataGroup"] == "US_Finance"
    assert len(res.tables["security"]) == 2


def test_custom_column_names_and_header_row():
    cfg = load_config()
    sheets = make_sample.sheets()
    tb = sheets["TrialBalance"].rename(columns={"Entity": "Company", "Amount": "Ending Balance"})
    # Two title rows above the header, like many client exports.
    title = [["Client TB export"] + [None] * 4, [None] * 5]
    import pandas as pd
    raw = pd.DataFrame(title + [list(tb.columns)] + tb.values.tolist())
    sheets["TB Export"] = pd.DataFrame(raw.values[1:], columns=raw.values[0])
    del sheets["TrialBalance"]
    cfg["sheets"]["trial_balance"].update(sheet="TB Export", header_row=3)
    cfg["sheets"]["trial_balance"]["columns"].update(entity="Company", amount="Ending Balance")
    res = run(config=cfg, sheets=sheets)
    assert not _errors(res), _errors(res)
    assert len(res.project.tb) == 16
