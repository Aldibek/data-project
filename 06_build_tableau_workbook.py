"""Step 6 - write the Tableau workbook (.twb is plain XML) that points at tableau/almaty_air_tableau.csv.

Run after 05_export_tableau.py. Open tableau/almaty_air_dashboard.twb in Tableau Desktop.
If the folder is moved, Tableau will ask where the CSV is - point it to the same file.
"""
import uuid
from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd

ROOT = Path(__file__).parent
TAB = ROOT / "tableau"
CSV = "almaty_air_tableau.csv"
DS = "federated.0almatyair00000000000000001"
CONN = "textscan.0almatyair00000000000000002"
D = f"[{DS}]"

df = pd.read_csv(TAB / CSV, nrows=2000)

# ---- column types for Tableau
DATES = {"time_local": "datetime", "date": "date"}
DIMENSION_INTS = ["year", "month", "hour"]


def ttype(col):
    if col in DATES:
        return DATES[col]
    kind = df[col].dtype.kind
    return {"i": "integer", "f": "real"}.get(kind, "string")


cols = [(c, ttype(c)) for c in df.columns]
# all-empty-in-sample safety: these are known types
FORCE = {"daily_pm25": "real", "daily_mixing_height_m": "real", "daily_temp_c": "real", "daily_wind_ms": "real",
         "daily_pm25_predicted": "real", "model_set": "string", "humidity_pct": "integer", "wind_dir_deg": "integer"}
cols = [(c, FORCE.get(c, t)) for c, t in cols]
REMOTE = {"string": 129, "integer": 20, "real": 5, "date": 133, "datetime": 135}
AGG = {"string": "Count", "integer": "Sum", "real": "Sum", "date": "Year", "datetime": "Year"}

relation = (
    f"<relation connection='{CONN}' name='{CSV}' table='[{CSV.replace('.', '#')}]' type='table'>"
    "<columns character-set='UTF-8' header='yes' locale='en_US' separator=','>"
    + "".join(f"<column datatype='{t}' name='{c}' ordinal='{i}' />" for i, (c, t) in enumerate(cols))
    + "</columns></relation>")


def meta(i, c, t):
    extra = "<scale>1</scale><width>1073741823</width>" if t == "string" else ""
    coll = "<collation flag='0' name='LEN_RUS' />" if t == "string" else ""
    return (f"<metadata-record class='column'><remote-name>{c}</remote-name><remote-type>{REMOTE[t]}</remote-type>"
            f"<local-name>[{c}]</local-name><parent-name>[{CSV}]</parent-name><remote-alias>{c}</remote-alias>"
            f"<ordinal>{i}</ordinal><local-type>{t}</local-type><aggregation>{AGG[t]}</aggregation>{extra}"
            f"<contains-null>true</contains-null>{coll}<object-id>[Migrated Data]</object-id></metadata-record>")


metadata = "<metadata-records>" + "".join(meta(i, c, t) for i, (c, t) in enumerate(cols)) + "</metadata-records>"

# ---- calculated fields: name -> (caption, datatype, format, formula)
CALCS = {
    "Calc_avg": ("Average PM2.5 (µg/m³)", "real", "n#,##0.0", "AVG([pm25])"),
    "Calc_who": ("Hours above WHO limit (15)", "real", "p0%", "AVG(IIF([pm25] > 15, 1, 0))"),
    "Calc_unhealthy": ("Unhealthy hours (above 55)", "real", "p0.0%", "AVG(IIF([pm25] > 55.4, 1, 0))"),
    "Calc_hours": ("Hours measured", "integer", "n#,##0", "COUNT([pm25])"),
    "Calc_share": ("Share of hours", "real", "p0%", "COUNT([pm25]) / MIN({EXCLUDE [aqi_category] : COUNT([pm25])})"),
    "Calc_daily": ("Daily PM2.5 (µg/m³)", "real", "n#,##0.0", "AVG([daily_pm25])"),
    "Calc_mix": ("Daily mixing height (m)", "real", "n#,##0", "AVG([daily_mixing_height_m])"),
    "Calc_pred": ("Predicted from weather (µg/m³)", "real", "n#,##0.0", "AVG([daily_pm25_predicted])"),
}


def calc_xml(name):
    cap, dt, fmt, formula = CALCS[name]
    return (f"<column caption='{escape(cap)}' datatype='{dt}' default-format='{fmt}' name='[{name}]' role='measure' "
            f"type='quantitative'><calculation class='tableau' formula='{escape(formula, {chr(39): '&apos;'})}' /></column>")


def dim_xml(c):
    t = dict(cols)[c]
    kind = "ordinal" if t in ("integer", "date", "datetime") else "nominal"
    return f"<column datatype='{t}' name='[{c}]' role='dimension' type='{kind}' />"


def inst(field):
    """column-instance for a field reference like 'none:year:ok', 'usr:Calc_avg:qk', 'tmn:date:qk'."""
    deriv, col, kind = field.split(":")
    derivation = {"none": "None", "usr": "User", "tmn": "Month-Trunc", "tdy": "Day-Trunc"}[deriv]
    typ = {"ok": "ordinal", "nk": "nominal", "qk": "quantitative"}[kind]
    return f"<column-instance column='[{col}]' derivation='{derivation}' name='[{field}]' pivot='key' type='{typ}' />"


FILTERS = ["none:year:ok", "none:season:nk"]  # shown on the dashboard, applied to every sheet
RAW_USED = {"Calc_avg": ["pm25"], "Calc_who": ["pm25"], "Calc_unhealthy": ["pm25"], "Calc_hours": ["pm25"],
            "Calc_share": ["pm25", "aqi_category"], "Calc_daily": ["daily_pm25"],
            "Calc_mix": ["daily_mixing_height_m"], "Calc_pred": ["daily_pm25_predicted"]}


def deps(fields):
    fields = list(dict.fromkeys(fields + FILTERS))
    base, out = [], []
    for f in fields:
        col = f.split(":")[1]
        if col in CALCS:
            out.append(calc_xml(col))
            base += RAW_USED[col]
        else:
            base.append(col)
    for c in dict.fromkeys(base):
        t = dict(cols)[c]
        if c in DIMENSION_INTS or t in ("string", "date", "datetime"):
            out.append(dim_xml(c))
        else:
            out.append(f"<column datatype='{t}' name='[{c}]' role='measure' type='quantitative' />")
    out += [inst(f) for f in fields]
    return f"<datasource-dependencies datasource='{DS}'>" + "".join(out) + "</datasource-dependencies>"


def ref(f):
    return f"{D}.[{f}]"


def worksheet(name, title, rows, cols_, mark, fields, encodings="", extra_view="", extra_style="", labels=False,
              color=None, measure_names=None):
    slices = "".join(f"<column>{ref(f)}</column>" for f in FILTERS)
    if measure_names:
        members = "".join(f"<groupfilter function='member' level='[:Measure Names]' member='&quot;{ref(m)}&quot;' />"
                          for m in measure_names)
        buckets = "".join(f"<bucket>&quot;{ref(m)}&quot;</bucket>" for m in measure_names)
        extra_view += (f"<filter class='categorical' column='{D}.[:Measure Names]'><groupfilter function='union' "
                       f"user:op='manual'>{members}</groupfilter></filter>"
                       f"<manual-sort column='{D}.[:Measure Names]' direction='ASC'><dictionary>{buckets}</dictionary></manual-sort>")
        slices += f"<column>{D}.[:Measure Names]</column>"
    fmts = "".join(f"<format attr='text-format' field='{ref(f)}' value='{CALCS[f.split(':')[1]][2]}' />"
                   for f in fields if f.split(":")[1] in CALCS)
    mark_style = ""
    if labels or color:
        mark_style = "<style><style-rule element='mark'>"
        if labels:
            mark_style += "<format attr='mark-labels-show' value='true' /><format attr='mark-labels-cull' value='false' />"
        if color:
            mark_style += f"<format attr='mark-color' value='{color}' />"
        mark_style += "</style-rule></style>"
    return f"""<worksheet name='{name}'>
<layout-options><title><formatted-text><run bold='true' fontsize='12'>{escape(title)}</run></formatted-text></title></layout-options>
<table><view><datasources><datasource caption='almaty_air_tableau' name='{DS}' /></datasources>
{deps(fields)}{extra_view}<slices>{slices}</slices><aggregation value='true' /></view>
<style><style-rule element='cell'>{fmts}</style-rule>{extra_style}</style>
<panes><pane selection-relaxation-option='selection-relaxation-allow'><view><breakdown value='auto' /></view>
<mark class='{mark}' /><encodings>{encodings}</encodings>{mark_style}</pane></panes>
<rows>{rows}</rows><cols>{cols_}</cols></table>
<simple-id uuid='{{{str(uuid.uuid4()).upper()}}}' /></worksheet>"""


def axis_title(field, scope, text):
    return f"<format attr='title' class='0' field='{ref(field)}' scope='{scope}' value='{escape(text)}' />"


KPI_FIELDS = ["usr:Calc_avg:qk", "usr:Calc_who:qk", "usr:Calc_unhealthy:qk", "usr:Calc_hours:qk"]
AQI_ORDER = ["Good", "Moderate", "Unhealthy for sensitive", "Unhealthy", "Very unhealthy", "Hazardous"]
aqi_sort = (f"<manual-sort column='{ref('none:aqi_category:nk')}' direction='ASC'><dictionary>"
            + "".join(f"<bucket>&quot;{a}&quot;</bucket>" for a in AQI_ORDER) + "</dictionary></manual-sort>")

kpi = worksheet("KPIs", "KPIs", "", f"{D}.[:Measure Names]", "Automatic", KPI_FIELDS, measure_names=KPI_FIELDS)
# KPI tile look: big number + caption, white on dark
kpi = kpi.replace("<encodings></encodings>", f"""<encodings><text column='{D}.[Multiple Values]' /><text column='{D}.[:Measure Names]' /></encodings>
<customized-label><formatted-text><run bold='true' fontsize='20'><![CDATA[<{D}.[Multiple Values]>]]></run><run><![CDATA[
<{D}.[:Measure Names]>]]></run></formatted-text></customized-label>
<style><style-rule element='cell'><format attr='text-align' value='center' /><format attr='vertical-align' value='center' /></style-rule>
<style-rule element='mark'><format attr='mark-labels-show' value='true' /><format attr='mark-labels-cull' value='false' /></style-rule></style>""")
kpi = kpi.replace("</style-rule></style>\n<panes>", f"""<format attr='color' value='#ffffff' /></style-rule>
<style-rule element='label'><format attr='display' field='{D}.[:Measure Names]' value='false' /></style-rule>
<style-rule element='table'><format attr='background-color' value='#7a2e12' /></style-rule>
<style-rule element='table-div'><format attr='line-visibility' scope='rows' value='off' /><format attr='line-visibility' scope='cols' value='off' /></style-rule></style>
<panes>""", 1)

sheets = {
    "KPIs": kpi,
    "Trend": worksheet(
        "Trend", "Every winter the air turns unhealthy (monthly average PM2.5)",
        ref("usr:Calc_avg:qk"), ref("tmn:date:qk"), "Line", ["usr:Calc_avg:qk", "tmn:date:qk"], color="#b5451b",
        extra_style="<style-rule element='axis'>" + axis_title("usr:Calc_avg:qk", "rows", "PM2.5, µg/m³")
                    + axis_title("tmn:date:qk", "cols", "Month") + "</style-rule>"),
    "Hour x Month": worksheet(
        "Hour x Month", "When is it worst? Hour of day x month",
        ref("none:hour:ok"), ref("none:month:ok"), "Square", ["none:hour:ok", "none:month:ok", "usr:Calc_avg:qk"],
        encodings=f"<color column='{ref('usr:Calc_avg:qk')}' />"),
    "AQI share": worksheet(
        "AQI share", "How much of the time is the air in each category?",
        ref("none:aqi_category:nk"), ref("usr:Calc_share:qk"), "Bar", ["none:aqi_category:nk", "usr:Calc_share:qk"],
        encodings=f"<text column='{ref('usr:Calc_share:qk')}' />", labels=True, color="#b5451b",
        extra_view=aqi_sort,
        extra_style="<style-rule element='axis'>" + axis_title("usr:Calc_share:qk", "cols", "Share of measured hours")
                    + "</style-rule><style-rule element='worksheet'><format attr='display-field-labels' scope='rows' value='false' /></style-rule>"),
    "Weather": worksheet(
        "Weather", "Shallow air layer = dirty day (each dot is one day)",
        ref("usr:Calc_daily:qk"), ref("usr:Calc_mix:qk"), "Circle",
        ["usr:Calc_daily:qk", "usr:Calc_mix:qk", "tdy:date:qk", "none:heating_season:nk"],
        encodings=f"<color column='{ref('none:heating_season:nk')}' /><lod column='{ref('tdy:date:qk')}' />"),
    "Model": worksheet(
        "Model", "Weather-only forecast vs reality (each dot is one day)",
        ref("usr:Calc_daily:qk"), ref("usr:Calc_pred:qk"), "Circle",
        ["usr:Calc_daily:qk", "usr:Calc_pred:qk", "tdy:date:qk", "none:model_set:nk"],
        encodings=f"<color column='{ref('none:model_set:nk')}' /><lod column='{ref('tdy:date:qk')}' />"),
}

# ---- dashboard
FINDINGS = [
    "1. Winter air is ~6x dirtier than summer: 65 vs 11 µg/m³. 96% of winter days break the WHO limit of 15.",
    "2. Heating season, not traffic: heating days have 2.9x the median PM2.5; weekdays and weekends do not differ (p = 0.27).",
    "3. The lid matters more than the wind: on days with a shallow mixing layer PM2.5 is 67 vs 25 µg/m³.",
    "4. Weather alone predicts smog: a simple regression catches 89% of smog days (R² = 0.56 on the last 12 months).",
]
ANSWER = ("Answer: smog days are predictable a day ahead from the weather forecast. The city can issue "
          "next-day smog warnings and target heating emissions (coal) rather than weekday traffic.")
runs = "<run bold='true' fontcolor='#000000' fontsize='9'>Findings</run><run>Æ&#10;</run>"
for f in FINDINGS:
    runs += f"<run fontcolor='#000000' fontsize='9'>{escape(f)}</run><run>Æ&#10;</run>"
runs += f"<run bold='true' fontcolor='#000000' fontsize='9'>{escape(ANSWER)}</run><run>Æ&#10;</run>"
runs += ("<run fontcolor='#666666' fontsize='8'>Data: OpenAQ archive (AirNow monitor, Almaty) + Open-Meteo ERA5 weather, "
         "Apr 2020 - Nov 2025. One monitor in the upper city; monitor offline for long periods in 2021-2022.</run><run>Æ&#10;</run>")
ZS = ("<zone-style><format attr='border-color' value='#444444' /><format attr='border-style' value='none' />"
      "<format attr='border-width' value='0' /><format attr='background-color' value='{}' /></zone-style>")

dashboard = f"""<dashboard name='Almaty air'>
<style /><size maxheight='850' maxwidth='1300' minheight='850' minwidth='1300' sizing-mode='fixed' />
<datasources><datasource caption='almaty_air_tableau' name='{DS}' /></datasources>
<datasource-dependencies datasource='{DS}'>{dim_xml('season')}{dim_xml('year')}{inst(FILTERS[0])}{inst(FILTERS[1])}</datasource-dependencies>
<zones><zone h='100000' id='4' type-v2='layout-basic' w='100000' x='0' y='0'>
<zone forceUpdate='true' h='12000' id='11' type-v2='text' w='23077' x='0' y='0'><formatted-text>
<run bold='true' fontcolor='#ffffff' fontsize='14'>Almaty smog: when, why, and can we see it coming?</run><run>Æ&#10;</run></formatted-text>{ZS.format('#7a2e12')}</zone>
<zone h='12000' id='12' name='KPIs' show-title='false' w='76923' x='23077' y='0' />
<zone h='21000' id='13' mode='checklist' name='KPIs' param='{ref(FILTERS[0])}' type-v2='filter' w='23077' x='0' y='12000'>{ZS.format('#ffffff')}</zone>
<zone h='15000' id='14' mode='checklist' name='KPIs' param='{ref(FILTERS[1])}' type-v2='filter' w='23077' x='0' y='33000'>{ZS.format('#ffffff')}</zone>
<zone forceUpdate='true' h='52000' id='15' type-v2='text' w='23077' x='0' y='48000'><formatted-text>{runs}</formatted-text></zone>
<zone h='32000' id='16' name='Trend' w='44923' x='23077' y='12000' />
<zone h='32000' id='17' name='AQI share' w='32000' x='68000' y='12000' />
<zone h='56000' id='18' name='Hour x Month' w='26923' x='23077' y='44000' />
<zone h='56000' id='19' name='Weather' w='25000' x='50000' y='44000' />
<zone h='56000' id='20' name='Model' w='25000' x='75000' y='44000' />
</zone></zones><simple-id uuid='{{{str(uuid.uuid4()).upper()}}}' /></dashboard>"""

CARDS = """<cards><edge name='left'><strip size='160'><card type='pages' /><card type='filters' /><card type='marks' /></strip></edge>
<edge name='top'><strip size='2147483647'><card type='columns' /></strip><strip size='2147483647'><card type='rows' /></strip>
<strip size='31'><card type='title' /></strip></edge></cards>"""
windows = "".join(f"<window class='worksheet' name='{n}'>{CARDS}<simple-id uuid='{{{str(uuid.uuid4()).upper()}}}' /></window>"
                  for n in sheets)
windows += ("<window class='dashboard' maximized='true' name='Almaty air'><viewpoints>"
            + "".join(f"<viewpoint name='{n}'><zoom type='entire-view' /></viewpoint>" for n in sorted(sheets))
            + f"</viewpoints><active id='12' /><simple-id uuid='{{{str(uuid.uuid4()).upper()}}}' /></window>")

filters_xml = "".join(
    f"<filter class='categorical' column='{ref(f)}'><groupfilter function='level-members' level='[{f}]' "
    "user:ui-enumeration='all' user:ui-marker='enumerate' /></filter>" for f in FILTERS)

twb = f"""<?xml version='1.0' encoding='utf-8' ?>
<workbook original-version='18.1' source-build='2026.3.2 (20263.26.1120.1648)' source-platform='mac' version='18.1' xmlns:user='http://www.tableausoftware.com/xml/user'>
<document-format-change-manifest><AnimationOnByDefault /><IntuitiveSorting /><IntuitiveSorting_SP2 /><MarkAnimation />
<ObjectModelEncapsulateLegacy /><ObjectModelTableType /><SchemaViewerObjectModel /><SetMembershipControl />
<SheetIdentifierTracking /><SortTagCleanup /><WindowsPersistSimpleIdentifiers /></document-format-change-manifest>
<preferences><preference name='ui.encoding.shelf.height' value='24' /><preference name='ui.shelf.height' value='26' /></preferences>
<datasources><datasource caption='almaty_air_tableau' inline='true' name='{DS}' version='18.1'>
<connection class='federated'><named-connections><named-connection caption='almaty_air_tableau' name='{CONN}'>
<connection class='textscan' directory='{escape(str(TAB))}' filename='{CSV}' password='' server='' /></named-connection></named-connections>
{relation}{metadata}</connection>
<aliases enabled='yes' />
{''.join(calc_xml(c) for c in CALCS)}
<column caption='Migrated Data' datatype='table' name='[__tableau_internal_object_id__].[Migrated Data]' role='measure' type='quantitative' />
{''.join(dim_xml(c) for c in DIMENSION_INTS)}
<layout dim-ordering='alphabetic' measure-ordering='alphabetic' show-structure='true' />
<object-graph><objects><object caption='Migrated Data' id='Migrated Data'><properties context=''>{relation}</properties></object></objects></object-graph>
</datasource></datasources>
<shared-views><shared-view name='{DS}'><datasources><datasource caption='almaty_air_tableau' name='{DS}' /></datasources>
<datasource-dependencies datasource='{DS}'>{dim_xml('season')}{dim_xml('year')}{inst(FILTERS[0])}{inst(FILTERS[1])}</datasource-dependencies>
{filters_xml}</shared-view></shared-views>
<worksheets>{''.join(sheets.values())}</worksheets>
<dashboards>{dashboard}</dashboards>
<windows source-height='30'>{windows}</windows>
</workbook>
"""

import xml.dom.minidom  # noqa: E402  (self-check: the file must at least be well-formed XML)
xml.dom.minidom.parseString(twb.encode("utf-8"))
out = TAB / "almaty_air_dashboard.twb"
out.write_text(twb, encoding="utf-8")
print("written", out)
