"""Data validation: checks on the client's data before any XML is trusted, plus tie-outs.

Produces issues on the Project and DataFrames for the validation report:
  tieout    - source TB total vs mapped total per entity/period (catches dropped rows)
  mapped    - TB rolled to OneStream entity/account (natural sign), what should load
  expected  - expected OneStream values per member incl. parents, to compare with the
              generated validation cube view after the data is loaded
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

import pandas as pd

from .model import ACCOUNT_TYPES, ERROR, INFO, WARNING, Dimension, Project
from .xml_validator.validate_onestream_xml import validate_bytes

# Characters that break member filters like A#Name.Base or are rejected by OneStream.
BAD_NAME_CHARS = re.compile(r"[.,#:;|!\[\]{}()&'\"\\/^*=+<>~`]")


def validate_project(p: Project) -> dict:
    tol = float(p.config.get("tolerance", 0.01))
    _check_dimension(p, p.accounts, "Account dimension", accounts=True)
    _check_dimension(p, p.entities, "Entity dimension", accounts=False)
    _check_tb_balance(p, tol)
    mapped, tieout = _map_tb(p, tol)
    expected = _expected_values(p, mapped)
    _check_security(p)
    return {"mapped": mapped, "tieout": tieout, "expected": expected}


def _check_dimension(p: Project, dim: Dimension, area: str, accounts: bool):
    if dim is None or not dim.members:
        if accounts:
            p.add(ERROR, area, "No accounts were built; check the account mapping sheet")
        return
    for name in dim.find_cycles():
        p.add(ERROR, area, "'%s' is part of a parent/child loop" % name)
    for name in dim.members:
        if BAD_NAME_CHARS.search(name) or name != name.strip():
            p.add(WARNING, area, "Member name '%s' has characters that can break member filters" % name)
        if len(name) > 100:
            p.add(WARNING, area, "Member name '%s...' is longer than 100 characters" % name[:30])
    if accounts:
        base = set(dim.base_members())
        for m in dim.members.values():
            t = m.properties.get("AccountType", "")
            if not t:
                p.add(ERROR, area, "Account '%s' has no Account Type" % m.name)
            elif t not in ACCOUNT_TYPES:
                p.add(ERROR, area, "Account '%s' has unknown Account Type '%s'" % (m.name, t),
                      "Valid: %s" % ", ".join(sorted(ACCOUNT_TYPES)))
            elif t == "Group" and m.name in base:
                p.add(WARNING, area, "Base account '%s' is type Group, so it can't hold data" % m.name)
    p.add(INFO, area, "%d members (%d base), top node(s): %s"
          % (len(dim.members), len(dim.base_members()), ", ".join(dim.top_nodes())))


def _check_tb_balance(p: Project, tol: float):
    if not p.tb:
        p.add(ERROR, "Trial balance", "No trial balance lines were read")
        return
    df = pd.DataFrame([{"entity": l.entity, "period": l.period, "amount": l.amount} for l in p.tb])
    sums = df.groupby(["entity", "period"], dropna=False)["amount"].sum()
    level = ERROR if p.config.get("require_balanced_tb", True) else WARNING
    for (ent, per), total in sums.items():
        if abs(total) > tol:
            p.add(level, "Trial balance", "TB for entity '%s' period '%s' is out of balance by %s"
                  % (ent, per or "(none)", "{:,.2f}".format(total)))
    p.add(INFO, "Trial balance", "%d lines, %d entity/period combinations" % (len(df), len(sums)))


def _sign(p: Project, account: str) -> float:
    if p.config.get("tb_sign_convention", "debit_positive") != "debit_positive":
        return 1.0
    m = p.accounts.members.get(account) if p.accounts else None
    t = m.properties.get("AccountType", "") if m else ""
    return -1.0 if t in set(p.config.get("flip_sign_account_types", [])) else 1.0


def _map_tb(p: Project, tol: float):
    rows, unmapped_acct, unmapped_ent = [], {}, {}
    for l in p.tb:
        tgt_a = p.account_map.get(l.account)
        tgt_e = p.entity_map.get(l.entity)
        if tgt_a is None:
            unmapped_acct.setdefault(l.account, [l.description, 0.0, 0])
            unmapped_acct[l.account][1] += l.amount
            unmapped_acct[l.account][2] += 1
        if tgt_e is None:
            unmapped_ent[l.entity] = unmapped_ent.get(l.entity, 0.0) + l.amount
        rows.append({"source_entity": l.entity, "source_account": l.account, "period": l.period,
                     "source_amount": l.amount, "entity": tgt_e, "account": tgt_a})
    for acct, (desc, amt, n) in sorted(unmapped_acct.items()):
        p.add(ERROR, "Account mapping", "TB account '%s' %s is not mapped" % (acct, ("(%s) " % desc) if desc else ""),
              "%d line(s), total %s" % (n, "{:,.2f}".format(amt)))
    for ent, amt in sorted(unmapped_ent.items()):
        p.add(ERROR, "Entity mapping", "TB entity '%s' is not mapped" % ent, "total %s" % "{:,.2f}".format(amt))
    used = set(p.account_map[a] for a in {l.account for l in p.tb} if a in p.account_map)
    unused = sorted(set(p.account_map.values()) - used)
    if unused:
        p.add(INFO, "Account mapping", "%d mapped OneStream account(s) have no TB data" % len(unused),
              ", ".join(unused[:30]) + (" ..." if len(unused) > 30 else ""))

    df = pd.DataFrame(rows, columns=["source_entity", "source_account", "period", "source_amount",
                                     "entity", "account"])
    if df.empty:
        return df.assign(amount=[]), pd.DataFrame()
    ok = df["entity"].notna() & df["account"].notna()
    df["mapped_amount"] = df["source_amount"].where(ok, 0.0)
    tie = df.groupby(["source_entity", "period"], dropna=False).agg(
        source_total=("source_amount", "sum"), mapped_total=("mapped_amount", "sum")).reset_index()
    tie["unmapped"] = tie["source_total"] - tie["mapped_total"]
    tie["status"] = ["OK" if abs(u) <= tol else "UNMAPPED AMOUNTS" for u in tie["unmapped"]]

    m = df[ok].copy()
    m["amount"] = [a * _sign(p, acct) for a, acct in zip(m["source_amount"], m["account"])]
    mapped = m.groupby(["entity", "account", "period"], dropna=False)["amount"].sum().reset_index()
    return mapped, tie


def _expected_values(p: Project, mapped: pd.DataFrame) -> pd.DataFrame:
    """Base values plus a simple weighted roll-up to every parent.

    OneStream also applies account-type sign logic when aggregating (e.g. Expense under a
    Revenue parent). Use parent Weight = -1 in the hierarchy where that applies, and confirm
    parent totals against the app the first time.
    """
    if mapped.empty or p.accounts is None:
        return pd.DataFrame(columns=["entity", "period", "account", "level", "expected"])
    out = []
    for r in mapped.itertuples(index=False):
        out.append((r.entity, r.period, r.account, "Base", r.amount))
        for anc, w in p.accounts.ancestors(r.account):
            out.append((r.entity, r.period, anc, "Parent", r.amount * w))
    df = pd.DataFrame(out, columns=["entity", "period", "account", "level", "expected"])
    df = df.groupby(["entity", "period", "account", "level"], dropna=False)["expected"].sum().reset_index()
    tops = set(p.accounts.top_nodes())
    df["is_top_node"] = df["account"].isin(tops)
    return df.sort_values(["entity", "period", "is_top_node", "account"], ascending=[True, True, False, True])


def _check_security(p: Project):
    if not p.groups:
        return
    ents = set(p.entities.members) if p.entities else set()
    for g in p.groups:
        if not g.users:
            p.add(WARNING, "Security", "Group '%s' has no users" % g.name)
        for e in g.read_entities + g.write_entities:
            if e not in ents:
                p.add(ERROR, "Security", "Group '%s' refers to entity '%s', which is not in the entity dimension"
                      % (g.name, e))
        if BAD_NAME_CHARS.search(g.name):
            p.add(WARNING, "Security", "Group name '%s' has special characters" % g.name)


# ---------------------------------------------------------------- XML checks

def validate_xml_outputs(p: Project, files: dict) -> None:
    """Run the skill's validator on cube views/dashboards; structural checks on the rest."""
    for fname, content in files.items():
        if not fname.endswith(".xml"):
            continue
        data = content.encode("utf-8") if isinstance(content, str) else content
        area = "XML " + fname
        if fname.startswith(("cube_views", "dashboards")):
            rep = validate_bytes(data, fname)
            for e in rep.errors:
                p.add(ERROR, area, e)
            for w in rep.warnings:
                p.add(WARNING, area, w)
            continue
        try:
            root = ET.fromstring(data)
        except ET.ParseError as e:
            p.add(ERROR, area, "Not well-formed XML: %s" % e)
            continue
        if fname.startswith("metadata"):
            for dim in root.iter("dimension"):
                names = {m.get("name") for m in dim.iter("member")}
                for rel in dim.iter("relationship"):
                    for side in ("parent", "child"):
                        if rel.get(side) not in names:
                            p.add(ERROR, area, "Relationship %s '%s' is not a member of %s"
                                  % (side, rel.get(side), dim.get("name")))
        p.add(INFO, area, "Well-formed. Format not yet round-trip verified against a OneStream extract.")
