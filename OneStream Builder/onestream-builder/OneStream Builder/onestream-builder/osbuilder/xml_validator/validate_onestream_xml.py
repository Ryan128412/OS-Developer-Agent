#!/usr/bin/env python3
"""Validate OneStream XF XML exports (cube views and application workspaces).

Copied from the onestream-xml Claude skill (scripts/validate_onestream_xml.py).
Only change: validate() is split so validate_bytes() can check in-memory output.
Keep the two copies in sync when the skill learns something new.

Usage:
    python validate_onestream_xml.py FILE.xml [FILE2.xml ...] [--quiet]

Exit code: 0 = no errors (warnings allowed), 1 = errors found, 2 = bad usage.
"""
import re
import sys
import xml.etree.ElementTree as ET

POV_DIMS = ["entity", "parent", "consolidation", "scenario", "time", "view",
            "account", "flow", "origin", "ic", "ud1", "ud2", "ud3", "ud4",
            "ud5", "ud6", "ud7", "ud8"]

DIM_TYPES = {"Entity", "Parent", "Consolidation", "Scenario", "Time", "View",
             "Account", "Flow", "Origin", "IC", "UD1", "UD2", "UD3", "UD4",
             "UD5", "UD6", "UD7", "UD8"}

# Child order of <cubeView> as written by OneStream 9.3 exports.
CUBEVIEW_ORDER = (
    ["pageCaption", "canModifyData", "canCalculate", "canTranslate",
     "canConsolidate", "canModifySuppression", "includeCellAttachmentStatus",
     "useDetailedLogging", "headerFormat", "cellFormat",
     "allowSparseRowSuppression", "maxNumUnsuppressedRowsPerCubeViewPage",
     "maxNumSecondsToProcessCubeView", "formula", "reportTaskType",
     "reportBRName", "reportPaperKind", "reportIsLandscape",
     "reportMarginLeft", "reportMarginTop", "reportMarginRight",
     "reportMarginBottom", "reportAutoFitNumPagesWide", "reportScaleFactor",
     "reportAutoFitToPageWidth", "excelExportDisplayGridlines", "reportTitle"]
    + ["reportHeader%sLabel%d" % (p, i) for p in ("Left", "Center", "Right") for i in range(1, 5)]
    + ["reportFooter"]
    + ["reportFooter%sLabel%d" % (p, i) for p in ("Left", "Center", "Right") for i in range(1, 5)]
    + ["rowSharingType", "cubeViewNameForSharingAllRows",
       "cubeViewNameForSharingAllRows2", "colSharingType",
       "cubeViewNameForSharingAllCols", "cubeViewNameForSharingAllCols2",
       "cube", "povMembers", "useDefaultColumnHeaders", "columnHeaders",
       "useDefaultRowHeaders", "rowHeaders", "reportColumnIndexForRowHeaders"]
    + ["reportColumnHeader%dHeight" % i for i in range(1, 7)]
    + [x for i in range(1, 7) for x in ("rowHeader%dWidth" % i,
                                        "excelRowHeader%dWidth" % i,
                                        "reportRowHeader%dWidth" % i)]
    + ["culture", "headerTextTypes", "linkedCubeViewNames",
       "linkedDashboardNames", "includeDefaultNavLinkBoundParameterNames",
       "boundParameterNames", "columns", "rows"]
)

COLUMN_ORDER = ["width", "reportWidth", "canModifyData", "colHeaderFormat",
                "cellFormat", "cellType", "listParameter", "linkedCubeViewNames",
                "linkedDashboardNames", "memberExpansions", "suppressZeroCols",
                "suppressNoDataCols", "suppressInvalidCols",
                "useSuppressionSettingsOnParentCols", "zeroSuppressionThreshold",
                "useToDetermineRowSuppression", "allowSparseRowSuppression",
                "rowOverrides"]

ROW_ORDER = ["reportRowHeight", "canModifyData", "rowHeaderFormat", "cellFormat",
             "cellType", "listParameter", "enableNavigationLink",
             "linkedNavigationItem", "linkedCubeViewNames", "linkedDashboardNames",
             "memberExpansions", "suppressZeroRows", "suppressNoDataRows",
             "suppressInvalidRows", "insertSuppressedMemberType",
             "useSuppressionSettingsOnParentRows", "zeroSuppressionThreshold",
             "colOverrides"]

OVERRIDE_ORDER = ["rowsOrCols", "memberFilter", "cellFormat", "cellType", "listParameter"]

KNOWN_SHARING_TYPES = {"NotUsed", "AllRowsOrColumns"}

BOOL_FIELDS = {"canModifyData", "canCalculate", "canTranslate", "canConsolidate",
               "canModifySuppression", "includeCellAttachmentStatus",
               "useDetailedLogging", "reportIsLandscape", "reportAutoFitToPageWidth",
               "excelExportDisplayGridlines", "useDefaultColumnHeaders",
               "useDefaultRowHeaders", "includeDefaultNavLinkBoundParameterNames",
               "suppressZeroCols", "suppressNoDataCols", "suppressInvalidCols",
               "useSuppressionSettingsOnParentCols", "useToDetermineRowSuppression",
               "suppressZeroRows", "suppressNoDataRows", "suppressInvalidRows",
               "useSuppressionSettingsOnParentRows", "enableNavigationLink",
               "ShowTitle", "ShowHeader", "ShowToggleSizeButton"}

MU_SECTIONS = ["fileResources", "stringResources", "parameters", "adapters",
               "components", "dashboardGroups", "workspaceAssemblies",
               "cubeViewGroups", "dataManagementGroups"]

KNOWN_LAYOUTS = {"Grid", "HorizontalStackPanel", "Uniform", "Tabs"}
KNOWN_COMPONENT_TYPES = {"Button", "ComboBox", "CubeView", "EmbeddedDashboard"}
KNOWN_PARAM_TYPES = {"DelimitedList", "MemberList"}

PLACEHOLDER_RE = re.compile(r"__[A-Z][A-Z0-9_]*__")
PARAM_RE = re.compile(r"\|!!?([A-Za-z0-9_]+)!!?\|")


class Report:
    def __init__(self, path):
        self.path = path
        self.errors = []
        self.warnings = []
        self.info = []

    def error(self, where, msg):
        self.errors.append("%s: %s" % (where, msg))

    def warn(self, where, msg):
        self.warnings.append("%s: %s" % (where, msg))

    def note(self, msg):
        self.info.append(msg)


def tags(el):
    return [c.tag for c in el]


def text(el, child):
    c = el.find(child)
    return (c.text or "").strip() if c is not None else None


def check_order(rep, where, el, expected):
    actual = tags(el)
    missing = [t for t in expected if t not in actual]
    extra = [t for t in actual if t not in expected]
    if missing:
        rep.error(where, "missing element(s): %s" % ", ".join(missing))
    if extra:
        rep.warn(where, "element(s) not seen in reference exports: %s" % ", ".join(extra))
    common_actual = [t for t in actual if t in expected]
    common_expected = [t for t in expected if t in actual]
    if not missing and common_actual != common_expected:
        for a, e in zip(common_actual, common_expected):
            if a != e:
                rep.warn(where, "element order differs from exports (found <%s> where <%s> expected)" % (a, e))
                break


def check_bools(rep, where, el):
    for c in el:
        if c.tag in BOOL_FIELDS and len(c) == 0:
            v = (c.text or "").strip()
            if v not in ("true", "false"):
                rep.error(where, "<%s> must be 'true' or 'false', found %r" % (c.tag, v))


def check_raw_text(rep, raw):
    for m in PLACEHOLDER_RE.finditer(raw):
        line = raw.count("\n", 0, m.start()) + 1
        rep.error("line %d" % line, "unreplaced template placeholder %s" % m.group(0))
    # Unbalanced parameter delimiters, e.g. |!Param_Time| or |Param_Time!|
    for i, line in enumerate(raw.splitlines(), 1):
        if "<![CDATA[" in line:
            continue
        stripped = PARAM_RE.sub("", line)
        if re.search(r"\|![A-Za-z0-9_]+\||\|[A-Za-z0-9_]+!\|", stripped):
            rep.error("line %d" % i, "malformed parameter reference: %s" % line.strip()[:120])


def validate_cube_views(rep, root):
    names = {}
    shared_refs = []
    for grp in root.iter("cubeViewGroup"):
        gname = grp.get("name", "?")
        for attr in ("name", "workspace", "maintenanceUnit", "accessGroup", "maintenanceGroup"):
            if grp.get(attr) is None:
                rep.warn("cubeViewGroup %s" % gname, "missing attribute %s" % attr)
        items = grp.find("cubeViewItems")
        if items is None:
            rep.error("cubeViewGroup %s" % gname, "missing <cubeViewItems>")
            continue
        for item in items.findall("cubeViewItem"):
            name = item.get("name", "")
            where = "cubeView %s" % name
            if not name:
                rep.error("cubeViewGroup %s" % gname, "cubeViewItem without a name")
            if name in names:
                rep.error(where, "duplicate cube view name (also in group %s)" % names[name])
            names[name] = gname
            for attr in ("description", "isVisibleInProfiles", "isShortcut", "shortcutCubeViewName", "isDynamic"):
                if item.get(attr) is None:
                    rep.error(where, "missing attribute %s" % attr)
            cv = item.find("cubeView")
            if cv is None:
                rep.error(where, "missing <cubeView>")
                continue
            check_order(rep, where, cv, CUBEVIEW_ORDER)
            check_bools(rep, where, cv)

            # POV
            pov = cv.find("povMembers")
            if pov is not None:
                check_order(rep, where + " povMembers", pov, POV_DIMS)
                for d in pov:
                    for sub in ("name", "memberFilter", "topLevelFilterForNextLevelExp"):
                        if d.find(sub) is None:
                            rep.error(where, "povMembers/%s missing <%s>" % (d.tag, sub))
                    n = text(d, "name") or ""
                    if "#" in n and not n.startswith("XFBR(") and "|!" not in n:
                        rep.warn(where, "povMembers/%s name %r contains '#'; POV names are usually plain member names" % (d.tag, n))

            # Report formula consistency
            task = text(cv, "reportTaskType")
            formula = (cv.findtext("formula") or "").strip()
            if task == "ExecuteCVExtenderFormula" and not formula:
                rep.warn(where, "reportTaskType is ExecuteCVExtenderFormula but <formula> is empty")
            if task == "NoTask" and formula:
                rep.warn(where, "<formula> has code but reportTaskType is NoTask (code never runs)")

            # Sharing (NotUsed = "(Not Used)" in the UI; AllRowsOrColumns = template)
            shared = {}
            for side, type_tag, name_tag in (("rows", "rowSharingType", "cubeViewNameForSharingAllRows"),
                                             ("columns", "colSharingType", "cubeViewNameForSharingAllCols")):
                st = text(cv, type_tag)
                v = text(cv, name_tag)
                shared[side] = st == "AllRowsOrColumns"
                if st not in KNOWN_SHARING_TYPES:
                    rep.warn(where, "%s %r not seen in exports (expected NotUsed or AllRowsOrColumns)" % (type_tag, st))
                if st == "AllRowsOrColumns" and not v:
                    rep.error(where, "%s is AllRowsOrColumns but %s is empty" % (type_tag, name_tag))
                if st == "NotUsed" and v:
                    rep.warn(where, "%s is NotUsed but %s is set to %r (it will be ignored)" % (type_tag, name_tag, v))
                if v and "|!" not in v:
                    shared_refs.append((where, name_tag, v))

            def has_expansions(coll, child):
                c = cv.find(coll)
                return c is not None and any(e.find("memberExpansions/memberExpansion") is not None
                                             for e in c.findall(child))

            rows_defined = has_expansions("rows", "row")
            cols_defined = has_expansions("columns", "column")
            if not shared["rows"] and not shared["columns"] and not rows_defined and not cols_defined:
                rep.error(where, "sharing is NotUsed for rows and columns but no row or column has member "
                                 "expansions (the cube view will be blank)")
            elif not shared["rows"] and not rows_defined and cols_defined:
                rep.note("%s has columns but no rows defined (fine if it is a column template)" % where)
            elif not shared["columns"] and not cols_defined and rows_defined:
                rep.note("%s has rows but no columns defined (fine if it is a row template)" % where)
            for side, coll, child in (("rows", "rows", "row"), ("columns", "columns", "column")):
                if shared[side] and has_expansions(coll, child):
                    rep.warn(where, "%s are shared from a template but this cube view also defines %s "
                                    "member expansions; check which one OneStream uses" % (side, child))

            # Header dimTypes
            for hdrs in ("columnHeaders", "rowHeaders"):
                h = cv.find(hdrs)
                if h is not None:
                    for ch in h:
                        dt = text(ch, "dimType")
                        if dt not in DIM_TYPES:
                            rep.error(where, "%s has unknown dimType %r" % (hdrs, dt))

            # boundParameterNames / headerTextTypes need every dim attribute
            for tag, extra in (("boundParameterNames", ["cube"]), ("headerTextTypes", [])):
                el = cv.find(tag)
                if el is not None:
                    missing = [a for a in extra + POV_DIMS if el.get(a) is None]
                    if missing:
                        rep.error(where, "<%s> missing attribute(s): %s" % (tag, ", ".join(missing)))

            # Columns / rows
            for coll, child, order in (("columns", "column", COLUMN_ORDER), ("rows", "row", ROW_ORDER)):
                c = cv.find(coll)
                if c is None:
                    continue
                seen = set()
                elems = c.findall(child)
                if not elems:
                    rep.error(where, "<%s> is empty; exports always contain at least one %s" % (coll, child))
                for e in elems:
                    en = e.get("name", "")
                    ew = "%s %s %s" % (where, child, en)
                    if not en:
                        rep.error(where, "%s without a name" % child)
                    if en in seen:
                        rep.error(ew, "duplicate %s name" % child)
                    seen.add(en)
                    check_order(rep, ew, e, order)
                    check_bools(rep, ew, e)
                    me = e.find("memberExpansions")
                    if me is not None:
                        for x in me.findall("memberExpansion"):
                            pdt = text(x, "primaryDimType")
                            if pdt not in DIM_TYPES:
                                rep.error(ew, "memberExpansion has unknown primaryDimType %r" % pdt)
                            mf = text(x, "memberFilter") or ""
                            if not mf:
                                rep.warn(ew, "memberExpansion with empty memberFilter")
                            if re.search(r"T#(19|20)\d\d", mf):
                                rep.warn(ew, "hard-coded year in member filter %r; consider a parameter" % mf)
                    ov_coll = "rowOverrides" if child == "column" else "colOverrides"
                    ov = e.find(ov_coll)
                    if ov is not None:
                        for o in ov:
                            rc = o.find("rowsOrCols")
                            if rc is None or not (rc.get("range") or "").strip():
                                rep.error(ew, "%s entry without <rowsOrCols range=\"...\">" % ov_coll)
                            else:
                                check_order(rep, "%s %s %s" % (ew, ov_coll, rc.get("range")), o, OVERRIDE_ORDER)
                            omf = o.findtext("memberFilter") or ""
                            if re.search(r"T#(19|20)\d\d", omf):
                                rep.warn(ew, "override filter has a hard-coded period %r (often a leftover)" % omf)

    for where, tag, target in shared_refs:
        if target not in names:
            rep.note("%s shares %s from '%s' (not in this file; confirm it exists in the app)"
                     % (where, "rows" if "Rows" in tag else "columns", target))
    rep.note("cube views checked: %d" % len(names))


def split_list(s):
    return [x.strip() for x in (s or "").split(",") if x.strip()]


def validate_workspaces(rep, root):
    all_dashboards = {}
    mus = list(root.iter("maintenanceUnit"))
    for mu in mus:
        mname = mu.get("name", "?")
        mwhere = "maintenanceUnit %s" % mname
        check_order(rep, mwhere, mu, MU_SECTIONS)
        for grp in mu.iter("dashboardGroup"):
            for d in grp.iter("dashboard"):
                dn = d.get("name", "")
                if dn in all_dashboards:
                    rep.error("dashboard %s" % dn, "duplicate dashboard name (also in %s)" % all_dashboards[dn])
                all_dashboards[dn] = "%s/%s" % (mname, grp.get("name", "?"))

    all_components = {}
    all_params = set()
    for mu in mus:
        for p in mu.iter("parameter"):
            all_params.add(p.get("name", ""))
        comps = mu.find("components")
        if comps is not None:
            for c in comps.findall("component"):
                all_components.setdefault(c.get("name", ""), mu.get("name", "?"))

    for mu in mus:
        mname = mu.get("name", "?")
        mwhere = "maintenanceUnit %s" % mname

        # Parameters
        pnames = set()
        for p in mu.iter("parameter"):
            pn = p.get("name", "")
            pw = "parameter %s" % pn
            if pn in pnames:
                rep.error(pw, "duplicate parameter name in %s" % mwhere)
            pnames.add(pn)
            pt = p.get("parameterType")
            if pt not in KNOWN_PARAM_TYPES:
                rep.warn(pw, "parameterType %r not seen in reference exports; verify against an export" % pt)
            if pt == "DelimitedList":
                d, v = split_list(p.findtext("displayItems")), split_list(p.findtext("valueItems"))
                if len(d) != len(v):
                    rep.error(pw, "displayItems has %d entries but valueItems has %d" % (len(d), len(v)))
            if pt == "MemberList":
                if not (p.findtext("memberFilter") or "").strip():
                    rep.warn(pw, "MemberList parameter with empty memberFilter")

        # Components
        cnames = set()
        comps = mu.find("components")
        for c in (comps.findall("component") if comps is not None else []):
            cn = c.get("name", "")
            cw = "component %s" % cn
            if cn in cnames:
                rep.error(cw, "duplicate component name in %s" % mwhere)
            cnames.add(cn)
            ct = c.get("componentType")
            if ct not in KNOWN_COMPONENT_TYPES:
                rep.warn(cw, "componentType %r not seen in reference exports; verify structure against an export" % ct)
            bp = c.get("boundParameterName")
            if bp and bp not in all_params:
                rep.warn(cw, "boundParameterName '%s' not defined in this file" % bp)
            for dn in split_list(c.findtext("dashboardsToRedraw")):
                if dn not in all_dashboards:
                    rep.warn(cw, "dashboardsToRedraw references '%s', which is not a dashboard in this file" % dn)
            if ct == "EmbeddedDashboard":
                ed = c.get("embeddedDashboardName", "")
                if not ed:
                    rep.error(cw, "EmbeddedDashboard without embeddedDashboardName")
                elif ed not in all_dashboards:
                    rep.warn(cw, "embeddedDashboardName '%s' not found in this file" % ed)
            if ct == "CubeView":
                cvn = (c.findtext("componentDefinition/XFCubeViewDefinition/CubeViewName") or "").strip()
                if not cvn:
                    rep.error(cw, "CubeView component without CubeViewName")
                else:
                    rep.note("%s shows cube view '%s' (confirm it exists in the app)" % (cw, cvn))
            if ct == "Button" and c.get("selectionChangedTaskType") == "ExecuteDataManagementSequence":
                args = (c.findtext("selectionChangedTaskArgs") or "").strip()
                m = re.match(r"\{([^}]*)\}", args)
                if not m or not m.group(1).strip():
                    rep.error(cw, "ExecuteDataManagementSequence button without a {Sequence} in selectionChangedTaskArgs")
            if c.get("selectionChangedUIActionType") == "Refresh" and ct in ("ComboBox", "Button") \
                    and not split_list(c.findtext("dashboardsToRedraw")):
                rep.warn(cw, "selectionChangedUIActionType=Refresh but dashboardsToRedraw is empty")

        # Dashboards
        for d in mu.iter("dashboard"):
            dn = d.get("name", "")
            dw = "dashboard %s" % dn
            lt = d.get("layoutType")
            if lt not in KNOWN_LAYOUTS:
                rep.warn(dw, "layoutType %r not seen in reference exports" % lt)
            members = [m.get("name", "") for m in d.iter("componentMember")]
            for m in members:
                if m not in all_components:
                    rep.error(dw, "componentMember '%s' is not a component in this file" % m)
                elif all_components[m] != mname:
                    rep.note("%s uses component '%s' from maintenance unit %s" % (dw, m, all_components[m]))
            if lt == "Grid":
                cols = len(d.findall("DashboardDefinition/GridLayoutDefinition/ColumnDefinitions/ColumnDefinition"))
                rows = len(d.findall("DashboardDefinition/GridLayoutDefinition/RowDefinitions/RowDefinition"))
                cells = max(cols, 1) * max(rows, 1)
                if len(members) > cells:
                    rep.error(dw, "Grid has %d cell(s) (%d cols x %d rows) but %d component members"
                              % (cells, cols, rows, len(members)))
                elif len(members) < cells:
                    rep.warn(dw, "Grid has %d cell(s) but only %d component member(s)" % (cells, len(members)))
            if not members:
                rep.warn(dw, "dashboard has no component members")

    # Self-embedding cycles
    embeds = {}
    for c in root.iter("component"):
        if c.get("componentType") == "EmbeddedDashboard":
            embeds[c.get("name", "")] = c.get("embeddedDashboardName", "")
    children = {}
    for d in root.iter("dashboard"):
        children[d.get("name", "")] = [embeds[m.get("name")] for m in d.iter("componentMember")
                                       if m.get("name") in embeds]

    def has_cycle(start):
        stack, seen = list(children.get(start, [])), set()
        while stack:
            n = stack.pop()
            if n == start:
                return True
            if n in seen:
                continue
            seen.add(n)
            stack.extend(children.get(n, []))
        return False

    for dn in children:
        if has_cycle(dn):
            rep.error("dashboard %s" % dn, "embeds itself (directly or through a chain of embedded dashboards)")

    rep.note("maintenance units: %d, components: %d, dashboards: %d, parameters: %d"
             % (len(mus), len(all_components), len(all_dashboards), len(all_params)))

    # Cube views nested in a maintenance unit
    if root.find(".//maintenanceUnit/cubeViewGroups/cubeViewGroup") is not None:
        validate_cube_views(rep, root)


def validate_bytes(data, label="<memory>"):
    rep = Report(label)
    raw = data.decode("utf-8-sig", errors="replace")
    if not raw.lstrip().startswith("<?xml"):
        rep.warn("file", "no XML declaration; exports start with <?xml version=\"1.0\" encoding=\"utf-8\"?>")
    check_raw_text(rep, raw)
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        rep.error("XML", "not well-formed: %s" % e)
        return rep
    if root.tag != "OneStreamXF":
        rep.error("root", "root element must be <OneStreamXF>, found <%s>" % root.tag)
        return rep
    if not root.get("version"):
        rep.error("root", "<OneStreamXF> missing version attribute")
    kinds = tags(root)
    if not kinds:
        rep.error("root", "<OneStreamXF> is empty")
    for k in kinds:
        node = root.find(k)
        if k == "cubeViewsRoot":
            validate_cube_views(rep, node)
        elif k == "applicationWorkspacesRoot":
            validate_workspaces(rep, node)
        else:
            rep.warn("root", "<%s> is outside this validator's scope; only well-formedness was checked" % k)
    return rep


def validate(path):
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        rep = Report(path)
        rep.error("file", str(e))
        return rep
    return validate_bytes(data, path)


def main(argv):
    files = [a for a in argv if not a.startswith("--")]
    quiet = "--quiet" in argv
    if not files:
        print(__doc__)
        return 2
    any_errors = False
    for path in files:
        rep = validate(path)
        print("=== %s" % path)
        for e in rep.errors:
            print("ERROR   %s" % e)
        for w in rep.warnings:
            print("WARNING %s" % w)
        if not quiet:
            for i in rep.info:
                print("INFO    %s" % i)
        print("Result: %d error(s), %d warning(s)" % (len(rep.errors), len(rep.warnings)))
        any_errors = any_errors or bool(rep.errors)
    return 1 if any_errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
