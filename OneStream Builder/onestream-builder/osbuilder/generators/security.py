"""Security: groups and user membership, plus a human-readable security matrix.

Entity data access (ReadDataGroup / ReadWriteDataGroup) is written onto the entity members
in the metadata file, which is where OneStream keeps it.

FORMAT NOT YET VERIFIED. Extract security from a dev app (Application > Tools > Load/Extract >
Extract > Security), compare with this output and fix the FORMAT block. Users in OneStream also
need authentication settings this tool doesn't know, so the default is groups only: existing
users are added to groups by name. Until the format is verified, the security matrix sheet in
the validation report is the reliable deliverable for setting security up by hand.
"""
from __future__ import annotations

import pandas as pd

from ..model import Project
from .common import XML_DECL, esc

# ---- FORMAT block: adjust to match a real extract -----------------------------------
ROOT_TAG = "securityRoot"
GROUP_OPEN = '<group name="{name}" description="{desc}">'
USER_REF = '<user name="{name}" />'
# --------------------------------------------------------------------------------------


def build_security_xml(p: Project) -> str:
    i = "    "
    lines = [XML_DECL, '<OneStreamXF version="%s">' % esc(p.config.get("onestream_version", "")),
             i + "<%s>" % ROOT_TAG, i * 2 + "<groups>"]
    for g in p.groups:
        lines.append(i * 3 + GROUP_OPEN.format(name=esc(g.name), desc=esc(g.description)))
        if g.users:
            lines.append(i * 4 + "<users>")
            lines += [i * 5 + USER_REF.format(name=esc(u)) for u in g.users]
            lines.append(i * 4 + "</users>")
        else:
            lines.append(i * 4 + "<users />")
        lines.append(i * 4 + "<childGroups />")
        lines.append(i * 3 + "</group>")
    lines += [i * 2 + "</groups>", i + "</%s>" % ROOT_TAG, "</OneStreamXF>", ""]
    return "\n".join(lines)


def security_matrix(p: Project) -> pd.DataFrame:
    rows = []
    for g in p.groups:
        ents = sorted(set(g.read_entities) | set(g.write_entities)) or [""]
        for e in ents:
            access = "Read/Write" if e in g.write_entities else ("Read" if e else "")
            rows.append({"group": g.name, "description": g.description, "entity": e, "access": access,
                         "users": "; ".join(g.users)})
    return pd.DataFrame(rows, columns=["group", "description", "entity", "access", "users"])
