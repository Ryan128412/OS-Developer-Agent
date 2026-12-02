"""Read client Excel workbooks into the canonical Project.

Every client lays out their files differently, so sheet names, header rows and column
headers all come from the config (and can be picked in the dashboard). Nothing here is
client-specific.
"""
from __future__ import annotations

import datetime as _dt
import json
import math
import re
from pathlib import Path

import pandas as pd

from .model import (ACCOUNT_TYPES, ERROR, INFO, WARNING, Dimension, Member,
                    Project, SecurityGroup, TBLine)

DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config" / "default.json"


def load_config(path: str | Path | None = None) -> dict:
    with open(path or DEFAULT_CONFIG, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- reading helpers

def load_workbooks(files) -> dict:
    """files: paths or file-like objects (e.g. Streamlit uploads). Returns {sheet name: DataFrame}."""
    sheets: dict = {}
    for f in files:
        label = Path(getattr(f, "name", str(f))).stem
        if hasattr(f, "seek"):
            f.seek(0)
        book = pd.read_excel(f, sheet_name=None, header=0, dtype=object)
        for sname, df in book.items():
            key = sname if sname not in sheets else "%s (%s)" % (sname, label)
            sheets[key] = df
    return sheets


def clean_id(v) -> str:
    """Account/entity codes: 10100.0 -> '10100', NaN -> ''."""
    if v is None or v is pd.NaT:
        return ""
    if isinstance(v, float):
        if math.isnan(v):
            return ""
        if v.is_integer():
            return str(int(v))
    if isinstance(v, (_dt.datetime, _dt.date, pd.Timestamp)):
        return "%dM%d" % (v.year, v.month)
    s = str(v).strip()
    return "" if s.lower() in ("nan", "none", "nat") else s


def to_amount(v):
    """Numbers, '1,234.50', '(500)', '$-12' -> float. Blank -> 0.0. Unparseable -> None."""
    if v is None:
        return 0.0
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return 0.0 if (isinstance(v, float) and math.isnan(v)) else float(v)
    s = str(v).strip().replace(",", "").replace("$", "")
    if s in ("", "-", "nan"):
        return 0.0
    neg = s.startswith("(") and s.endswith(")")
    if neg:
        s = s[1:-1]
    try:
        x = float(s)
    except ValueError:
        return None
    return -x if neg else x


def _norm(s) -> str:
    return re.sub(r"[\s_\-]+", "", str(s)).lower()


def find_sheet(sheets: dict, wanted: str):
    if not wanted:
        return None
    for k in sheets:
        if _norm(k) == _norm(wanted):
            return k
    return None


def find_column(df: pd.DataFrame, wanted: str):
    if not wanted:
        return None
    for c in df.columns:
        if _norm(c) == _norm(wanted):
            return c
    return None


def apply_header_row(df: pd.DataFrame, header_row: int) -> pd.DataFrame:
    """header_row is the 1-based Excel row holding the column headers (row 1 = pandas default)."""
    hr = int(header_row or 1)
    if hr <= 1:
        return df
    if len(df) < hr - 1:
        return df.iloc[0:0]
    headers = [clean_id(c) or "Column%d" % i for i, c in enumerate(df.iloc[hr - 2])]
    out = df.iloc[hr - 1:].copy()
    out.columns = headers
    return out


def split_list(v) -> list:
    return [x.strip() for x in re.split(r"[;,\n]", clean_id(v)) if x.strip()]


def _section(sheets, cfg, required, project, area):
    """Pull one logical table (e.g. the trial balance) out of the workbooks."""
    cfg = cfg or {}
    optional = cfg.get("optional", False)
    sheet = cfg.get("sheet")
    key = find_sheet(sheets, sheet)
    if key is None:
        if optional:
            if sheet:
                project.add(INFO, area, "Optional sheet '%s' not found; skipped" % sheet)
            return None
        project.add(ERROR, area, "Sheet '%s' not found" % sheet,
                    "Sheets available: %s" % ", ".join(sheets))
        return None
    df = apply_header_row(sheets[key], cfg.get("header_row", 1))
    data, missing = {}, []
    for logical, header in (cfg.get("columns") or {}).items():
        col = find_column(df, header)
        if col is None:
            if logical in required:
                missing.append("%s ('%s')" % (logical, header))
            continue
        data[logical] = df[col]
    if missing:
        project.add(ERROR, area, "Required column(s) missing on sheet '%s'" % key,
                    "Missing: %s. Columns found: %s" % (", ".join(missing),
                                                       ", ".join(str(c) for c in df.columns)))
        return None
    out = pd.DataFrame(data)
    out["_row"] = [i + 2 for i in df.index]          # Excel row number
    if out.empty:
        project.add(WARNING, area, "Sheet '%s' has no data rows" % key)
        return out
    keep = out.drop(columns="_row").apply(lambda r: any(clean_id(x) for x in r), axis=1)
    return out[keep]


def _get(row, col):
    return clean_id(row[col]) if col in row else ""


# ---------------------------------------------------------------- build the project

def build_project(sheets: dict, config: dict) -> Project:
    p = Project(config=config)
    S = config["sheets"]
    tb = _section(sheets, S.get("trial_balance"), {"entity", "account", "amount"}, p, "Trial balance")
    am = _section(sheets, S.get("account_mapping"), {"source", "target"}, p, "Account mapping")
    hi = _section(sheets, S.get("hierarchy"), {"member"}, p, "Account hierarchy")
    em = _section(sheets, S.get("entity_mapping"), {"source", "target"}, p, "Entity mapping")
    sec = _section(sheets, S.get("security"), {"group"}, p, "Security")

    _read_tb(p, tb)
    _build_accounts(p, am, hi)
    _build_entities(p, em)
    _read_security(p, sec)
    return p


def _read_tb(p: Project, tb):
    if tb is None:
        return
    default_period = p.config.get("default_period", "")
    for _, r in tb.iterrows():
        amt = to_amount(r["amount"])
        if amt is None:
            p.add(ERROR, "Trial balance", "Amount is not a number (row %d)" % r["_row"], str(r["amount"]))
            continue
        line = TBLine(entity=_get(r, "entity"), account=_get(r, "account"),
                      description=_get(r, "description"),
                      period=_get(r, "period") or default_period, amount=amt, row=int(r["_row"]))
        if not line.account:
            if amt:
                p.add(ERROR, "Trial balance", "Row %d has an amount but no account" % line.row)
            continue
        if not line.entity:
            p.add(ERROR, "Trial balance", "Row %d (account %s) has no entity" % (line.row, line.account))
            continue
        p.tb.append(line)
    if p.tb and not any(l.period for l in p.tb):
        p.add(WARNING, "Trial balance", "No period column/values; tie-outs are by entity only",
              "Set 'Period' in the column picker or a default period in settings.")


def _merge_member(dim: Dimension, p: Project, area: str, name: str, desc: str, parent: str,
                  props: dict, weight: float = 1.0):
    m = dim.members.get(name)
    if m is None:
        dim.members[name] = Member(name, desc, parent, weight, {k: v for k, v in props.items() if v})
        return
    if desc and not m.description:
        m.description = desc
    if parent and not m.parent:
        m.parent = parent
    elif parent and m.parent != parent:
        p.add(WARNING, area, "Member '%s' has more than one parent ('%s' and '%s'); kept '%s'"
              % (name, m.parent, parent, m.parent))
    for k, v in props.items():
        if not v:
            continue
        if k in m.properties and m.properties[k] != v:
            p.add(WARNING, area, "Member '%s' has conflicting %s ('%s' vs '%s'); kept '%s'"
                  % (name, k, m.properties[k], v, m.properties[k]))
        else:
            m.properties.setdefault(k, v)


def _normalize_type(v: str) -> str:
    for t in ACCOUNT_TYPES:
        if _norm(t) == _norm(v):
            return t
    return v


def _build_accounts(p: Project, am, hi):
    cfg = p.config
    dim = Dimension(cfg["account_dimension"], "Account", cfg.get("inherited_account_dim", "RootAccountDim"))
    p.accounts = dim

    if hi is not None:
        for _, r in hi.iterrows():
            name = _get(r, "member")
            if not name:
                continue
            w = to_amount(r["weight"]) if "weight" in r and clean_id(r["weight"]) else 1.0
            if w is None:
                p.add(ERROR, "Account hierarchy", "Weight for '%s' is not a number (row %d)" % (name, r["_row"]))
                w = 1.0
            _merge_member(dim, p, "Account hierarchy", name, _get(r, "description"), _get(r, "parent"),
                          {"AccountType": _normalize_type(_get(r, "account_type"))}, w)

    if am is not None:
        for _, r in am.iterrows():
            src, tgt = _get(r, "source"), _get(r, "target")
            if not src:
                continue
            if not tgt:
                p.add(ERROR, "Account mapping", "Source account '%s' has no OneStream account (row %d)"
                      % (src, r["_row"]))
                continue
            if src in p.account_map and p.account_map[src] != tgt:
                p.add(ERROR, "Account mapping", "Source account '%s' is mapped twice ('%s' and '%s')"
                      % (src, p.account_map[src], tgt))
                continue
            p.account_map[src] = tgt
            _merge_member(dim, p, "Account mapping", tgt, _get(r, "target_description"), _get(r, "parent"),
                          {"AccountType": _normalize_type(_get(r, "account_type"))})

    # Parents that are referenced but never defined become Group members.
    for m in list(dim.members.values()):
        if m.parent and m.parent not in dim.members:
            p.add(WARNING, "Account hierarchy", "Parent '%s' is not defined; created it as a Group at the top"
                  % m.parent)
            dim.members[m.parent] = Member(m.parent, "", "", 1.0, {"AccountType": "Group"})
    kids = dim.children()
    for name in kids:
        dim.members[name].properties.setdefault("AccountType", "Group")


def _build_entities(p: Project, em):
    cfg = p.config
    dim = Dimension(cfg["entity_dimension"], "Entity", cfg.get("inherited_entity_dim", "RootEntityDim"))
    p.entities = dim
    top = cfg.get("top_entity", "Total_Entities")
    currency = cfg.get("default_currency", "USD")

    if em is not None:
        for _, r in em.iterrows():
            src, tgt = _get(r, "source"), _get(r, "target")
            if not src:
                continue
            if not tgt:
                p.add(ERROR, "Entity mapping", "Source entity '%s' has no OneStream entity (row %d)"
                      % (src, r["_row"]))
                continue
            if src in p.entity_map and p.entity_map[src] != tgt:
                p.add(ERROR, "Entity mapping", "Source entity '%s' is mapped twice" % src)
                continue
            p.entity_map[src] = tgt
            _merge_member(dim, p, "Entity mapping", tgt, _get(r, "description"), _get(r, "parent") or top,
                          {"Currency": _get(r, "currency") or currency})
    else:
        # No entity mapping sheet: TB entity codes are used as-is under the top entity.
        for e in sorted({l.entity for l in p.tb}):
            p.entity_map[e] = e
            _merge_member(dim, p, "Entities", e, "", top, {"Currency": currency})
        if p.tb:
            p.add(INFO, "Entities", "No entity mapping sheet; using the %d TB entity code(s) as OneStream entities"
                  % len(p.entity_map))

    for m in list(dim.members.values()):
        if m.parent and m.parent not in dim.members:
            if m.parent != top:
                p.add(WARNING, "Entity mapping", "Parent entity '%s' is not defined; created it at the top" % m.parent)
            dim.members[m.parent] = Member(m.parent, "", "", 1.0, {"Currency": currency})


def _read_security(p: Project, sec):
    if sec is None:
        return
    seen = set()
    for _, r in sec.iterrows():
        g = _get(r, "group")
        if not g:
            continue
        if g in seen:
            p.add(ERROR, "Security", "Group '%s' appears more than once" % g)
            continue
        seen.add(g)
        p.groups.append(SecurityGroup(
            name=g, description=_get(r, "description"),
            users=split_list(r["users"]) if "users" in r else [],
            read_entities=split_list(r["read_entities"]) if "read_entities" in r else [],
            write_entities=split_list(r["write_entities"]) if "write_entities" in r else []))

    # Entity security lives on entity members (one group per property).
    for g in p.groups:
        for prop, ents in (("ReadDataGroup", g.read_entities), ("ReadWriteDataGroup", g.write_entities)):
            for e in ents:
                m = p.entities.members.get(e) if p.entities else None
                if m is None:
                    continue    # reported by validation
                cur = m.properties.get(prop)
                if cur and cur != g.name:
                    p.add(WARNING, "Security", "Entity '%s' %s is claimed by '%s' and '%s'; kept '%s'"
                          % (e, prop, cur, g.name, cur),
                          "OneStream allows one group per entity property; use a parent group that "
                          "contains both.")
                else:
                    m.properties[prop] = g.name
