"""Workspace / dashboard XML: one reporting screen with an entity picker and the cube views.

Element shapes are copied from the onestream-xml skill's dashboard-screen template
(frame / header / content pattern). Dashboard generation has NOT been round-trip tested
in OneStream yet (the skill says so too): load into a dev app and re-extract first.
"""
from __future__ import annotations

from ..model import Project
from .common import XML_DECL, esc, safe_name
from .cube_views import entity_param

WORKSPACE_ATTRS = ('name="Default" description="" notes="" accessGroup="Everyone" maintenanceGroup="Everyone" '
                   'isShareableWorkspace="true" sharedWorkspaceNames="" companyName="" versionNum="" author="" '
                   'namespacePrefix="Default" importsNamespace1="" importsNamespace2="" importsNamespace3="" '
                   'importsNamespace4="" importsNamespace5="" importsNamespace6="" importsNamespace7="" '
                   'importsNamespace8="" wsAssemblyService="" text1="" text2="" text3="" text4="" text5="" '
                   'text6="" text7="" text8=""')

DASHBOARD_DEF = """<DashboardDefinition>
    <ShowTitle>true</ShowTitle>
    <Notes />
    <DynamicDashboardDefinition>
        <ComponentTemplateRepeatItems />
    </DynamicDashboardDefinition>
    <CustomControlDbrdDefinition RequiredInputParameters="" />
    <GridLayoutDefinition>
{grid}
    </GridLayoutDefinition>
    <ScrollPosition>Default</ScrollPosition>
</DashboardDefinition>"""

EMPTY_GRID = "        <ColumnDefinitions />\n        <RowDefinitions />"
FRAME_GRID = """        <ColumnDefinitions>
            <ColumnDefinition ColumnType="Component" Width="*" />
        </ColumnDefinitions>
        <RowDefinitions>
            <RowDefinition RowType="Component" Height="Auto" />
            <RowDefinition RowType="Component" Height="*" />
        </RowDefinitions>"""


def _indent(block: str, n: int) -> str:
    pad = "    " * n
    return "\n".join(pad + line if line else line for line in block.splitlines())


def _dashboard(name, description, layout, grid, members) -> str:
    cm = "\n".join('    <componentMember name="%s" left="" top="" width="" height="" dockPosition="Left" />'
                   % esc(m) for m in members)
    return ('<dashboard name="%s" description="%s" pageCaption="" dashboardType="Unknown" layoutType="%s" '
            'isInitiallyVisible="true" loadDashboardTaskType="NoTask">\n%s\n<componentMembers>\n%s\n'
            '</componentMembers>\n</dashboard>'
            % (esc(name), esc(description), layout, _indent(DASHBOARD_DEF.format(grid=grid), 1), cm))


def build_dashboards_xml(p: Project, reports: list) -> str:
    cfg = p.config
    d = cfg.get("dashboard", {})
    screen = safe_name(d.get("screen", "TB"))
    nn = safe_name(d.get("number_prefix", "01"))
    frame, header, content = "%s_%s_Frame" % (nn, screen), "%sa_%s_Header" % (nn, screen), \
        "%sb_%s_Content" % (nn, screen)
    param = entity_param(p)
    top_entity = cfg.get("top_entity", "Total_Entities")
    cbx = "cbx_%s_Entity" % screen

    params = """<parameter name="{param}" description="" userPrompt="Select Entity:" parameterType="MemberList" sortOrder="0">
    <defaultValue></defaultValue>
    <resultFormatStringType>Default</resultFormatStringType>
    <resultCustomFormatString></resultCustomFormatString>
    <parameterCommandType>Unknown</parameterCommandType>
    <sqlQuery></sqlQuery>
    <dbLocation>Application</dbLocation>
    <externalDBConnName></externalDBConnName>
    <methodType>Unknown</methodType>
    <methodQuery></methodQuery>
    <resultsTableName></resultsTableName>
    <displayMember></displayMember>
    <valueMember></valueMember>
    <displayItems></displayItems>
    <valueItems></valueItems>
    <cubeName>{cube}</cubeName>
    <dimType>Entity</dimType>
    <dimName>{dim}</dimName>
    <memberFilter>E#{top}.Base</memberFilter>
</parameter>""".format(param=esc(param), cube=esc(cfg.get("cube", "")), dim=esc(cfg.get("entity_dimension", "")),
                       top=esc(top_entity))

    comps = ["""<component name="{cbx}" description="" xfText="Select Entity:" toolTip="" componentType="ComboBox" templateParameterValues="" brText1="" brText2="" boundParameterName="{param}" applyParamValueToCurrentDbrd="true" selectionChangedSaveType="NoAction" selectionChangedPovActionType="NoAction" selectionChangedTaskType="NoTask" selectionChangedUIActionType="Refresh" selectionChangedNavigationType="NoAction">
    <displayFormat>FontFamily = Arial, FontSize = 11, LabelBold = True, LabelFontFamily = Arial, LabelFontSize = 11, LabelPosition = Left, MarginBottom = 5, MarginLeft = 10, MarginRight = 10, MarginTop = 5, ShowSearch = True, VerticalAlignment = Center</displayFormat>
    <dashboardsToRedraw>{content}</dashboardsToRedraw>
    <adapterMembers />
</component>""".format(cbx=esc(cbx), param=esc(param), content=esc(content))]

    cv_components = []
    for r in reports:
        cname = "CV_%s" % r["name"]
        cv_components.append(cname)
        comps.append("""<component name="{name}" description="" xfText="{text}" toolTip="" componentType="CubeView" templateParameterValues="" brText1="" brText2="" boundParameterName="" applyParamValueToCurrentDbrd="true" selectionChangedSaveType="NoAction" selectionChangedPovActionType="NoAction" selectionChangedTaskType="NoTask" selectionChangedUIActionType="NoAction" selectionChangedNavigationType="NoAction">
    <componentDefinition>
        <XFCubeViewDefinition>
            <CubeViewName>{cv}</CubeViewName>
            <ShowHeader>true</ShowHeader>
            <ShowToggleSizeButton>true</ShowToggleSizeButton>
        </XFCubeViewDefinition>
    </componentDefinition>
    <adapterMembers />
</component>""".format(name=esc(cname), text=esc(r["description"]), cv=esc(r["name"])))

    for target in (header, content):
        comps.append("""<component name="Embedded {t}" description="" xfText="" toolTip="" componentType="EmbeddedDashboard" embeddedDashboardName="{t}" templateNameSuffix="" templateParameterValues="" brText1="" brText2="">
    <componentDefinition />
    <adapterMembers />
</component>""".format(t=esc(target)))

    content_layout = "Tabs" if len(cv_components) > 1 else "Uniform"
    dashboards = [
        _dashboard(frame, d.get("title", "Trial Balance Reporting"), "Grid", FRAME_GRID,
                   ["Embedded " + header, "Embedded " + content]),
        _dashboard(header, "", "HorizontalStackPanel", EMPTY_GRID, [cbx]),
        _dashboard(content, "", content_layout, EMPTY_GRID, cv_components),
    ]

    mu = """<maintenanceUnit name="{mu}" description="" accessGroup="{access}" maintenanceGroup="Administrators" wsAssemblyService="" category="">
    <fileResources />
    <stringResources />
    <parameters>
{params}
    </parameters>
    <adapters />
    <components>
{comps}
    </components>
    <dashboardGroups>
        <dashboardGroup name="{group}" description="" accessGroup="{access}">
            <dashboards>
{dashboards}
            </dashboards>
        </dashboardGroup>
    </dashboardGroups>
    <workspaceAssemblies />
    <cubeViewGroups />
    <dataManagementGroups />
</maintenanceUnit>""".format(
        mu=esc(safe_name(d.get("maintenance_unit", "TB_Reporting"))),
        access=esc(d.get("access_group", "Everyone")),
        group=esc(safe_name(d.get("dashboard_group", "TB_Reporting"))),
        params=_indent(params, 2),
        comps="\n".join(_indent(c, 2) for c in comps),
        dashboards="\n".join(_indent(x, 4) for x in dashboards))

    return "\n".join([
        XML_DECL,
        '<OneStreamXF version="%s">' % esc(cfg.get("onestream_version", "")),
        "    <applicationWorkspacesRoot>",
        "        <workspaces>",
        "            <workspace %s>" % WORKSPACE_ATTRS,
        "                <maintenanceUnits>",
        _indent(mu, 5),
        "                </maintenanceUnits>",
        "            </workspace>",
        "        </workspaces>",
        "    </applicationWorkspacesRoot>",
        "</OneStreamXF>",
        "",
    ])
