"""Dimension metadata XML (Account and Entity dimensions).

FORMAT NOT YET VERIFIED. The onestream-xml skill was built from cube view and workspace
exports only; nobody has compared this against a real dimension extract. Before the first
client use: extract one small dimension from a dev app (Application > Tools > Load/Extract >
Extract > Metadata), compare it with this output, and fix the tag/attribute names in the
FORMAT block below. Everything else (which members, parents, weights) is driven by the model.
"""
from __future__ import annotations

from ..model import Dimension, Project
from .common import XML_DECL, esc, fmt_number

# ---- FORMAT block: adjust to match a real extract -----------------------------------
ROOT_TAG = "metadataRoot"
DIMS_TAG = "dimensions"
DIM_OPEN = ('<dimension type="{type}" name="{name}" description="" accessGroup="{access}" '
            'maintenanceGroup="{maint}" inheritedDim="{inherited}">')
MEMBER_OPEN = '<member name="{name}" description="{desc}" displayMemberGroup="Everyone">'
PROPERTY = '<property name="{name}" value="{value}" />'
RELATIONSHIP_OPEN = '<relationship parent="{parent}" child="{child}">'
WEIGHT_PROPERTY = "AggregationWeight"
# --------------------------------------------------------------------------------------


def dimension_xml(dim: Dimension, access="Everyone", maint="Administrators", base_indent=3) -> list:
    i = "    "
    pad = i * base_indent
    out = [pad + DIM_OPEN.format(type=esc(dim.dim_type), name=esc(dim.name), access=esc(access),
                                 maint=esc(maint), inherited=esc(dim.inherited)),
           pad + i + "<properties />",
           pad + i + "<members>"]
    ordered = dim.ordered()
    for m in ordered:
        out.append(pad + i * 2 + MEMBER_OPEN.format(name=esc(m.name), desc=esc(m.description)))
        if m.properties:
            out.append(pad + i * 3 + "<properties>")
            for k, v in m.properties.items():
                out.append(pad + i * 4 + PROPERTY.format(name=esc(k), value=esc(v)))
            out.append(pad + i * 3 + "</properties>")
        else:
            out.append(pad + i * 3 + "<properties />")
        out.append(pad + i * 2 + "</member>")
    out.append(pad + i + "</members>")
    out.append(pad + i + "<relationships>")
    for m in ordered:
        if not m.parent:
            continue
        out.append(pad + i * 2 + RELATIONSHIP_OPEN.format(parent=esc(m.parent), child=esc(m.name)))
        out.append(pad + i * 3 + "<properties>")
        out.append(pad + i * 4 + PROPERTY.format(name=WEIGHT_PROPERTY, value=fmt_number(m.weight)))
        out.append(pad + i * 3 + "</properties>")
        out.append(pad + i * 2 + "</relationship>")
    out.append(pad + i + "</relationships>")
    out.append(pad + "</dimension>")
    return out


def build_metadata_xml(p: Project) -> str:
    version = p.config.get("onestream_version", "")
    lines = [XML_DECL, '<OneStreamXF version="%s">' % esc(version),
             "    <%s>" % ROOT_TAG, "        <%s>" % DIMS_TAG]
    for dim in (p.entities, p.accounts):
        if dim is not None and dim.members:
            lines += dimension_xml(dim)
    lines += ["        </%s>" % DIMS_TAG, "    </%s>" % ROOT_TAG, "</OneStreamXF>", ""]
    return "\n".join(lines)
