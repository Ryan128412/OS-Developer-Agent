"""Cube views, built by text substitution on the onestream-xml skill's verified template.

The template (templates/cube_view_item.xml) loaded and round-tripped unchanged in
OneStream 9.3.1. We never parse and re-serialize it (that would drop CDATA and reorder
things); we only replace placeholders and POV names.
"""
from __future__ import annotations

import re

from ..model import Project
from .common import esc, load_template, safe_name

BALANCE_TYPES = {"Asset", "Liability", "Equity", "Balance", "BalanceRecurring"}


def entity_param(p: Project) -> str:
    return "Param_%s_Entity" % safe_name(p.config.get("dashboard", {}).get("screen", "TB"))


def plan_reports(p: Project) -> list:
    """Reports from config, or one per top account node plus a validation cube view."""
    cfg = p.config
    cols = cfg.get("report_columns", "T#|WFYear|.Months")
    reports = [dict(r) for r in cfg.get("reports") or []]
    if not reports and p.accounts is not None:
        kids = p.accounts.children()
        for top in p.accounts.top_nodes():
            if top not in kids:
                continue            # a lone base account at the top is not a report
            reports.append({
                "name": "TB_%s" % safe_name(top),
                "description": p.accounts.members[top].description or top,
                "rows": "A#%s.TreeDescendantsInclusive" % top,
                "columns": cols,
                "view": _view_for(p, top),
            })
    if p.accounts is not None and p.accounts.top_nodes():
        tops = [t for t in p.accounts.top_nodes()]
        reports.append({
            "name": "TB_Validation",
            "description": "TB tie-out: compare with the Expected sheet of the validation report",
            "rows": ", ".join("A#%s.TreeDescendantsInclusive" % t for t in tops),
            "columns": cfg.get("validation_columns", "T#|WFTime|"),
            "view": cfg.get("tb_amount_view", "YTD"),
        })
    for r in reports:
        r.setdefault("description", r["name"])
        r.setdefault("columns", cols)
        r.setdefault("view", "Periodic")
        r.setdefault("scenario", cfg.get("scenario", "Actual"))
        r["name"] = safe_name(r["name"])
    return reports


def _view_for(p: Project, top: str) -> str:
    """YTD for balance sheet hierarchies, Periodic for income statement ones."""
    types = [p.accounts.members[n].properties.get("AccountType", "")
             for n in p.accounts.base_members()
             if any(a == top for a, _ in p.accounts.ancestors(n))]
    bal = sum(1 for t in types if t in BALANCE_TYPES)
    return "YTD" if types and bal >= len(types) / 2 else "Periodic"


def set_pov(xml: str, dim: str, value: str) -> str:
    pat = re.compile(r"(<%s>\s*)(<name\s*/>|<name>[^<]*</name>)" % dim)
    new = "<name>%s</name>" % esc(value) if value else "<name />"
    xml, n = pat.subn(lambda m: m.group(1) + new, xml, count=1)
    if n != 1:
        raise ValueError("POV dimension <%s> not found in cube view template" % dim)
    return xml


def build_cube_views_xml(p: Project, reports: list) -> str:
    cfg = p.config
    tpl = load_template("cube_view_item.xml")
    start = tpl.index("<cubeViewItem ")
    line_start = tpl.rindex("\n", 0, start) + 1
    end = tpl.index("</cubeViewItem>") + len("</cubeViewItem>")
    head, item, tail = tpl[:line_start], tpl[line_start:end], tpl[end:]

    head = (head.replace("__ONESTREAM_VERSION__", esc(cfg.get("onestream_version", "")))
                .replace("__GROUP_NAME__", esc(cfg.get("cube_view_group", "TB_Reports"))))
    param = "|!%s!|" % entity_param(p)
    blocks = []
    for r in reports:
        x = (item.replace("__CUBEVIEW_NAME__", esc(r["name"]))
                 .replace("__CUBEVIEW_DESCRIPTION__", esc(r["description"]))
                 .replace("__CUBE__", esc(cfg.get("cube", "")))
                 .replace("__COLUMN_NAME__", "Time")
                 .replace("__COLUMN_MEMBER_FILTER__", esc(r["columns"]))
                 .replace("__ROW_NAME__", "Accounts")
                 .replace("__ROW_MEMBER_FILTER__", esc(r["rows"])))
        x = set_pov(x, "entity", param)
        x = set_pov(x, "consolidation", cfg.get("consolidation", "Top"))
        x = set_pov(x, "scenario", r["scenario"])
        x = set_pov(x, "time", cfg.get("pov_time", "|WFTime|"))
        x = set_pov(x, "view", r["view"])
        blocks.append(x)
    return head + "\n".join(blocks) + tail
