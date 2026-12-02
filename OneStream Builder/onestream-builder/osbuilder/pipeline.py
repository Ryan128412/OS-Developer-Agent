"""One call from Excel files to every output: run(files, config) -> RunResult."""
from __future__ import annotations

import io
import json
import zipfile
from dataclasses import dataclass, field

import pandas as pd

from .generators import (build_cube_views_xml, build_dashboards_xml, build_metadata_xml,
                         build_security_xml, plan_reports, security_matrix)
from .ingest import build_project, load_workbooks
from .model import ERROR, Project
from .validation import validate_project, validate_xml_outputs

LOAD_ORDER = """OneStream load order (Application > Tools > Load/Extract > Load), DEV app first:

1. metadata.xml       Entity and Account dimensions (format not yet verified; see README)
2. security.xml       Groups (format not yet verified). Or set up by hand from the
                      Security_Matrix sheet in validation_report.xlsx
3. Load the trial balance through your normal workflow / import
4. cube_views.xml     Report cube views + TB_Validation
5. dashboards.xml     Reporting screen (not yet round-trip tested)

After loading, open TB_Validation and compare it with the Expected sheet in
validation_report.xlsx. Re-extract each object and compare with the generated file
(compare_roundtrip.py in the onestream-xml skill) to catch anything OneStream changed.
"""


@dataclass
class RunResult:
    project: Project
    reports: list = field(default_factory=list)
    files: dict = field(default_factory=dict)       # filename -> str/bytes
    tables: dict = field(default_factory=dict)      # name -> DataFrame

    @property
    def issues(self) -> pd.DataFrame:
        return pd.DataFrame([vars(i) for i in self.project.issues],
                            columns=["level", "area", "message", "detail"])

    @property
    def error_count(self) -> int:
        return self.project.error_count

    def zip_bytes(self) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for name, content in self.files.items():
                z.writestr(name, content)
        return buf.getvalue()


def run(files=None, config: dict = None, sheets: dict = None) -> RunResult:
    """files: Excel paths/uploads, or pass already-loaded sheets."""
    if sheets is None:
        sheets = load_workbooks(files or [])
    p = build_project(sheets, config)
    tables = validate_project(p)
    res = RunResult(project=p, tables=tables)

    if p.accounts is not None and p.accounts.members:
        res.reports = plan_reports(p)
        res.files["metadata.xml"] = build_metadata_xml(p)
        res.files["cube_views.xml"] = build_cube_views_xml(p, res.reports)
        res.files["dashboards.xml"] = build_dashboards_xml(p, res.reports)
    if p.groups:
        res.files["security.xml"] = build_security_xml(p)
    validate_xml_outputs(p, res.files)

    res.tables["security"] = security_matrix(p)
    res.files["validation_report.xlsx"] = _report_xlsx(res)
    res.files["config_used.json"] = json.dumps(config, indent=2)
    res.files["LOAD_ORDER.txt"] = LOAD_ORDER
    return res


def _report_xlsx(res: RunResult) -> bytes:
    buf = io.BytesIO()
    issues = res.issues
    order = {ERROR: 0, "WARNING": 1, "INFO": 2}
    issues = issues.sort_values("level", key=lambda s: s.map(order), kind="stable")
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        summary = pd.DataFrame({
            "item": ["Errors", "Warnings", "TB lines", "Accounts", "Entities", "Cube views", "Security groups"],
            "value": [res.error_count, int((issues["level"] == "WARNING").sum()), len(res.project.tb),
                      len(res.project.accounts.members) if res.project.accounts else 0,
                      len(res.project.entities.members) if res.project.entities else 0,
                      len(res.reports), len(res.project.groups)]})
        summary.to_excel(xw, sheet_name="Summary", index=False)
        issues.to_excel(xw, sheet_name="Issues", index=False)
        for name, sheet in (("tieout", "TieOut"), ("mapped", "Mapped_TB"), ("expected", "Expected"),
                            ("security", "Security_Matrix")):
            df = res.tables.get(name)
            if df is not None and not df.empty:
                df.to_excel(xw, sheet_name=sheet, index=False)
    return buf.getvalue()
