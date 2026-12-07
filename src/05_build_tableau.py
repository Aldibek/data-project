"""Step 5 - Tableau inputs and workbook.

Writes tableau/earthquakes.csv (one row per earthquake, tidy labels) and
tableau/almaty_earthquakes.twb - a Tableau workbook (plain XML) with two dashboards
that read earthquakes.csv and forecast_2026_12.csv from the same folder.
Open the .twb in Tableau Public / Desktop 2026.3 or newer.
"""
import json, os, uuid
import xml.dom.minidom
from xml.sax.saxutils import escape
import pandas as pd
from common import CLEAN, TAB, M_COMPLETE

# ------------------------------------------------------------------ extract
cat = pd.read_csv(CLEAN / "catalog_clean.csv")
cat["date"] = cat["time"].str[:10]
cat["decade"] = (cat["year"] // 10 * 10).astype(str) + "s"
cat["source"] = cat["source"].map({"both": "Both catalogues", "usgs_only": "USGS only", "emsc_only": "EMSC only"})
cat["depth_quality"] = "Measured"
cat.loc[cat["depth_fixed"], "depth_quality"] = "Agency default"
cat.loc[cat["depth_km"].isna(), "depth_quality"] = "Missing"
cat["mag_class"] = cat["mag_class"].map({"<3 micro": "1 Below 3", "3-3.9 minor": "2 M 3-3.9", "4-4.9 light": "3 M 4-4.9",
                                         "5-5.9 moderate": "4 M 5-5.9", "6+ strong": "5 M 6+"})
cat["usgs_m47"] = (cat["mag_usgs"] >= M_COMPLETE).astype(int)
E_COLS = ["date", "year", "decade", "lat", "lon", "depth_km", "depth_quality", "mag", "mag_class", "source",
          "mag_usgs", "mag_emsc", "mag_diff", "place", "nearest_city", "nearest_city_km", "pop_within_100km",
          "dist_almaty_km", "usgs_m47"]
cat[E_COLS].to_csv(TAB / "earthquakes.csv", index=False)
fc = pd.read_csv(TAB / "forecast_2026_12.csv")
A = json.load(open(CLEAN / "analysis_summary.json"))
M = json.load(open(CLEAN / "model_metrics.json"))

# ------------------------------------------------------------------ xml helpers
DIR = os.environ.get("TABLEAU_DIR", str(TAB.resolve()))      # folder Tableau reads the CSVs from


def uid():
    return "{" + str(uuid.uuid4()).upper() + "}"


TYPES = {"object": "string", "str": "string", "int64": "integer", "float64": "real"}
REMOTE = {"string": ("129", "Count"), "integer": ("20", "Sum"), "real": ("5", "Sum")}
DIMS = {"year", "decade", "mag_class", "source", "depth_quality", "place", "nearest_city", "date", "cell", "forecast_month"}


class DS:
    """One CSV data source: knows its columns and writes the XML Tableau expects."""

    def __init__(self, key, file, df, calcs):
        self.name, self.file, self.cap = f"federated.0almatyquakes00000000000000{key}", file, file[:-4]
        self.conn = f"textscan.0almatyquakes00000000000000{key}"
        self.cols = [(c, TYPES[str(df[c].dtype)]) for c in df.columns]
        self.calcs = calcs                              # name -> (caption, datatype, format, formula)

    def col(self, c):
        if c in self.calcs:
            cap, dt, fmt_, f = self.calcs[c]
            f = escape(f, {"'": "&apos;"})
            return (f"<column caption='{cap}' datatype='{dt}' default-format='{fmt_}' name='[{c}]' role='measure' "
                    f"type='quantitative'><calculation class='tableau' formula='{f}' /></column>")
        dt = dict(self.cols)[c]
        if c in DIMS:
            kind = "ordinal" if dt == "integer" else "nominal"
            return f"<column datatype='{dt}' name='[{c}]' role='dimension' type='{kind}' />"
        return f"<column datatype='{dt}' name='[{c}]' role='measure' type='quantitative' />"

    def inst(self, i):                                   # 'none:year:ok' -> column-instance
        d, c, t = i.split(":")
        der = {"none": "None", "sum": "Sum", "avg": "Avg", "usr": "User"}[d]
        typ = {"nk": "nominal", "ok": "ordinal", "qk": "quantitative"}[t]
        return f"<column-instance column='[{c}]' derivation='{der}' name='[{i}]' pivot='key' type='{typ}' />"

    def f(self, i):
        return f"[{self.name}].[{i}]"

    def relation(self):
        cols = "".join(f"<column datatype='{dt}' name='{c}' ordinal='{k}' />" for k, (c, dt) in enumerate(self.cols))
        table = self.file.replace(".", "#")
        return (f"<relation connection='{self.conn}' name='{self.file}' table='[{table}]' type='table'>"
                f"<columns character-set='UTF-8' header='yes' locale='en_US' separator=','>{cols}</columns></relation>")

    def xml(self):
        meta = ""
        for k, (c, dt) in enumerate(self.cols):
            rt, ag = REMOTE[dt]
            extra = "<scale>1</scale><width>1073741823</width>" if dt == "string" else ""
            coll = "<collation flag='0' name='LEN_RUS' />" if dt == "string" else ""
            meta += (f"<metadata-record class='column'><remote-name>{c}</remote-name><remote-type>{rt}</remote-type>"
                     f"<local-name>[{c}]</local-name><parent-name>[{self.file}]</parent-name><remote-alias>{c}</remote-alias>"
                     f"<ordinal>{k}</ordinal><local-type>{dt}</local-type><aggregation>{ag}</aggregation>{extra}"
                     f"<contains-null>true</contains-null>{coll}<object-id>[Migrated Data]</object-id></metadata-record>")
        calcs = "".join(self.col(c) for c in self.calcs)
        dims = "".join(self.col(c) for c, _ in self.cols if c in DIMS)
        return f"""<datasource caption='{self.cap}' inline='true' name='{self.name}' version='18.1'>
<connection class='federated'><named-connections><named-connection caption='{self.cap}' name='{self.conn}'>
<connection class='textscan' directory='{DIR}' filename='{self.file}' password='' server='' /></named-connection></named-connections>
{self.relation()}<metadata-records>{meta}</metadata-records></connection><aliases enabled='yes' />{calcs}
<column caption='Migrated Data' datatype='table' name='[__tableau_internal_object_id__].[Migrated Data]' role='measure' type='quantitative' />
{dims}<layout dim-ordering='alphabetic' measure-ordering='alphabetic' show-structure='true' />
<object-graph><objects><object caption='Migrated Data' id='Migrated Data'><properties context=''>{self.relation()}</properties></object></objects></object-graph>
</datasource>"""


E = DS("1", "earthquakes.csv", cat[E_COLS], {
    "Calc_n": ("Earthquakes recorded", "integer", "n#,##0", "COUNT([source])"),
    "Calc_m5": ("Magnitude 5+", "integer", "n#,##0", "SUM(IIF([mag]>=5,1,0))"),
    "Calc_max": ("Largest magnitude", "real", "n#,##0.0", "MAX([mag])"),
    "Calc_default": ("Depths that are agency defaults", "real", "p0%", "AVG(IIF([depth_quality]='Agency default',1,0))")})
F = DS("2", "forecast_2026_12.csv", fc, {})
SLICES = ["none:decade:nk", "none:mag_class:nk", "none:source:nk"]          # dashboard filters (earthquakes only)
SLICE_COLS = {"decade", "mag_class", "source"}


def sheet(name, title, ds, used, insts, rows="", cols="", mark="Automatic", enc="", color=None, labels=False,
          agg=True, view_extra="", style="", pane_extra="", slices=True, pane_style="", extra_slice="", size=None, alpha=None):
    deps = "".join(ds.col(c) for c in sorted(set(used) | (SLICE_COLS if slices else set())))
    deps += "".join(ds.inst(i) for i in sorted(set(insts) | (set(SLICES) if slices else set())))
    sl = ""
    if slices:
        sl = "<slices>" + "".join(f"<column>{ds.f(i)}</column>" for i in SLICES) + extra_slice + "</slices>"
    mk = ""
    if labels:
        mk += "<format attr='mark-labels-show' value='true' /><format attr='mark-labels-cull' value='false' />"
    if color:
        mk += f"<format attr='mark-color' value='{color}' />"
    if size:
        mk += f"<format attr='size' value='{size}' />"
    if alpha:
        mk += f"<format attr='mark-transparency' value='{alpha}' />"
    mk = f"<style-rule element='mark'>{mk}</style-rule>" if mk else ""
    agg_s = "true" if agg else "false"
    return f"""<worksheet name='{name}'><layout-options><title><formatted-text><run bold='true' fontsize='12'>{escape(title)}</run></formatted-text></title></layout-options>
<table><view><datasources><datasource caption='{ds.cap}' name='{ds.name}' /></datasources>
<datasource-dependencies datasource='{ds.name}'>{deps}</datasource-dependencies>{view_extra}{sl}<aggregation value='{agg_s}' /></view>
<style>{style}</style>
<panes><pane selection-relaxation-option='selection-relaxation-allow'><view><breakdown value='auto' /></view><mark class='{mark}' />
<encodings>{enc}</encodings>{pane_extra}<style>{pane_style}{mk}</style></pane></panes>
<rows>{rows}</rows><cols>{cols}</cols></table><simple-id uuid='{uid()}' /></worksheet>"""


def top_filter(ds, dim, expr, n=10):
    return (f"<filter class='categorical' column='{ds.f(dim)}'><groupfilter count='{n}' end='top' function='end' units='records' "
            f"user:ui-marker='end' user:ui-top-by-field='true'><groupfilter direction='DESC' expression='{expr}' function='order' "
            f"user:ui-marker='order'><groupfilter function='level-members' level='[{dim}]' user:ui-enumeration='all' "
            f"user:ui-marker='enumerate' /></groupfilter></groupfilter></filter>")


def sort_desc(ds, dim, measure):
    return (f"<shelf-sorts><shelf-sort-v2 dimension-to-sort='{ds.f(dim)}' direction='DESC' is-on-innermost-dimension='true' "
            f"measure-to-sort-by='{ds.f(measure)}' shelf='rows' /></shelf-sorts>")


def axis(ds, i, scope, title):
    return f"<style-rule element='axis'><format attr='title' class='0' field='{ds.f(i)}' scope='{scope}' value='{title}' /></style-rule>"


def fmt(ds, i, f):
    return f"<style-rule element='cell'><format attr='text-format' field='{ds.f(i)}' value='{f}' /></style-rule>"


def nolabel(scope):
    return f"<style-rule element='worksheet'><format attr='display-field-labels' scope='{scope}' value='false' /></style-rule>"


# ------------------------------------------------------------------ worksheets
kpi = ["usr:Calc_n:qk", "usr:Calc_m5:qk", "usr:Calc_max:qk", "usr:Calc_default:qk"]
mn = f"[{E.name}].[:Measure Names]"
mv = f"[{E.name}].[Multiple Values]"
kpi_view = (f"<filter class='categorical' column='{mn}'><groupfilter function='union' user:op='manual'>"
            + "".join(f"<groupfilter function='member' level='[:Measure Names]' member='&quot;{E.f(i)}&quot;' />" for i in kpi)
            + f"</groupfilter></filter><manual-sort column='{mn}' direction='ASC'><dictionary>"
            + "".join(f"<bucket>&quot;{E.f(i)}&quot;</bucket>" for i in kpi) + "</dictionary></manual-sort>")
kpi_style = ("<style-rule element='cell'>"
             + "".join(f"<format attr='text-format' field='{E.f(i)}' value='{E.calcs[i.split(':')[1]][2]}' />" for i in kpi)
             + "<format attr='color' value='#ffffff' /></style-rule>"
             + f"<style-rule element='label'><format attr='display' field='{mn}' value='false' /></style-rule>"
             + "<style-rule element='table'><format attr='background-color' value='#1757ac' /></style-rule>"
             + "<style-rule element='table-div'><format attr='line-visibility' scope='rows' value='off' />"
             + "<format attr='line-visibility' scope='cols' value='off' /></style-rule>")
kpi_pane = (f"<customized-label><formatted-text><run bold='true' fontsize='20'><![CDATA[<{mv}>]]></run>"
            f"<run><![CDATA[\n<{mn}>]]></run></formatted-text></customized-label>")
center = "<style-rule element='cell'><format attr='text-align' value='center' /><format attr='vertical-align' value='center' /></style-rule>"

sheets = [
    sheet("KPIs", "KPIs", E, ["Calc_n", "Calc_m5", "Calc_max", "Calc_default", "mag", "depth_quality"], kpi, cols=mn,
          enc=f"<text column='{mv}' /><text column='{mn}' />", view_extra=kpi_view, style=kpi_style, pane_extra=kpi_pane,
          labels=True, pane_style=center, extra_slice=f"<column>{mn}</column>"),
    sheet("Map", "Where the earthquakes are (each dot = one earthquake)", E, ["lat", "lon"],
          ["none:lat:qk", "none:lon:qk"], rows=E.f("none:lat:qk"), cols=E.f("none:lon:qk"), mark="Circle", agg=False, size=0.35, alpha=150,
          enc=f"<color column='{E.f('none:mag_class:nk')}' />",
          style=axis(E, "none:lat:qk", "rows", "Latitude") + axis(E, "none:lon:qk", "cols", "Longitude")),
    sheet("Per year", "Recorded earthquakes per year, by catalogue", E, ["Calc_n", "year"], ["none:year:ok", "usr:Calc_n:qk"],
          rows=E.f("usr:Calc_n:qk"), cols=E.f("none:year:ok"), mark="Bar", enc=f"<color column='{E.f('none:source:nk')}' />",
          style=axis(E, "usr:Calc_n:qk", "rows", "Earthquakes") + nolabel("cols")),
    sheet("USGS M4.7+", "Same period, only USGS magnitude 4.7+ (consistently recorded)", E, ["usgs_m47", "year"],
          ["none:year:ok", "sum:usgs_m47:qk"], rows=E.f("sum:usgs_m47:qk"), cols=E.f("none:year:ok"), mark="Bar",
          color="#f47230", style=axis(E, "sum:usgs_m47:qk", "rows", "Earthquakes M4.7+") + nolabel("cols")),
    sheet("Cities", "Cities nearest to the most magnitude 5+ earthquakes", E, ["Calc_m5", "nearest_city", "mag"],
          ["none:nearest_city:nk", "usr:Calc_m5:qk"], rows=E.f("none:nearest_city:nk"), cols=E.f("usr:Calc_m5:qk"),
          mark="Bar", color="#257de0", labels=True, enc=f"<text column='{E.f('usr:Calc_m5:qk')}' />",
          view_extra=top_filter(E, "none:nearest_city:nk", "SUM(IIF([mag]&gt;=5,1,0))")
          + sort_desc(E, "none:nearest_city:nk", "usr:Calc_m5:qk"),
          style=axis(E, "usr:Calc_m5:qk", "cols", "Magnitude 5+ earthquakes") + nolabel("rows")),
    sheet("Agreement", "Same earthquake, two magnitudes: USGS vs EMSC", E, ["mag_usgs", "mag_emsc"],
          ["none:mag_usgs:qk", "none:mag_emsc:qk"], rows=E.f("none:mag_usgs:qk"), cols=E.f("none:mag_emsc:qk"),
          mark="Circle", agg=False, color="#257de0", size=0.6, alpha=120,
          style=axis(E, "none:mag_usgs:qk", "rows", "USGS magnitude") + axis(E, "none:mag_emsc:qk", "cols", "EMSC magnitude")),
    sheet("Forecast grid", "Forecast for December 2026: chance of an M4.7+ earthquake per 1x1 degree cell", F,
          ["lat_c", "lon_c", "p_model"], ["none:lat_c:qk", "none:lon_c:qk", "none:p_model:qk"], rows=F.f("none:lat_c:qk"),
          cols=F.f("none:lon_c:qk"), mark="Square", agg=False, slices=False, size=4,
          enc=f"<color column='{F.f('none:p_model:qk')}' />",
          style=axis(F, "none:lat_c:qk", "rows", "Latitude") + axis(F, "none:lon_c:qk", "cols", "Longitude")),
    sheet("Top cells", "Ten cells with the highest forecast probability", F, ["cell", "p_model"],
          ["none:cell:nk", "sum:p_model:qk"], rows=F.f("none:cell:nk"), cols=F.f("sum:p_model:qk"), mark="Bar",
          color="#f47230", labels=True, slices=False, enc=f"<text column='{F.f('sum:p_model:qk')}' />",
          view_extra=top_filter(F, "none:cell:nk", "SUM([p_model])") + sort_desc(F, "none:cell:nk", "sum:p_model:qk"),
          style=axis(F, "sum:p_model:qk", "cols", "Probability") + fmt(F, "sum:p_model:qk", "p0.0%") + nolabel("rows")),
]
NAMES = ["KPIs", "Map", "Per year", "USGS M4.7+", "Cities", "Agreement", "Forecast grid", "Top cells"]


# ------------------------------------------------------------------ dashboards
def text(i, x, y, w, h, runs, bg=None):
    r = "".join(f"<run {a}>{escape(t)}</run><run>Æ&#10;</run>" for a, t in runs)
    z = ""
    if bg:
        z = ("<zone-style><format attr='border-color' value='#444444' /><format attr='border-style' value='none' />"
             f"<format attr='border-width' value='0' /><format attr='background-color' value='{bg}' /></zone-style>")
    return f"<zone forceUpdate='true' h='{h}' id='{i}' type-v2='text' w='{w}' x='{x}' y='{y}'><formatted-text>{r}</formatted-text>{z}</zone>"


def view(i, name, x, y, w, h, title=True):
    st = "" if title else "show-title='false' "
    return f"<zone h='{h}' id='{i}' name='{name}' {st}w='{w}' x='{x}' y='{y}' />"


def filt(i, inst, x, y, w, h):
    return (f"<zone h='{h}' id='{i}' mode='checklist' name='KPIs' param='{E.f(inst)}' type-v2='filter' w='{w}' x='{x}' y='{y}'>"
            "<zone-style><format attr='border-color' value='#444444' /><format attr='border-style' value='none' />"
            "<format attr='border-width' value='0' /><format attr='background-color' value='#ffffff' /></zone-style></zone>")


b, n = "bold='true' fontcolor='#000000' fontsize='9'", "fontcolor='#000000' fontsize='9'"
head = "bold='true' fontcolor='#ffffff' fontsize='14'"
ca, tl, tm = A["catalogue_agreement"], A["trend_all_events_spearman"], A["trend_usgs_m47_spearman"]
T = M["test"]
base, lr, su = T["baseline: historical rate"], T["logistic regression"], M["surprise_events"]
slice_deps = E.col("decade") + E.col("mag_class") + E.col("source") + "".join(E.inst(i) for i in SLICES)
SIZE = "<size maxheight='850' maxwidth='1300' minheight='850' minwidth='1300' sizing-mode='fixed' />"

findings = text(16, 0, 64000, 23077, 36000, [
    (b, "Findings"),
    (n, f"1. Recorded earthquakes grew strongly over time (Spearman rho {tl['rho']:.2f}), but USGS M4.7+ shows no trend "
        f"(rho {tm['rho']:.2f}, p {tm['p']:.2f}). The growth is better detection, not more earthquakes."),
    (n, f"2. The two catalogues give different magnitudes for the same event: {ca['share_abs_diff_ge_0.3']:.0%} of "
        f"{ca['n_matched']:,} matched events differ by 0.3 or more."),
    (n, "3. Most depth values are agency defaults, not measurements."),
    (b, "Use the filters above: they apply to every chart.")])
d1 = f"""<dashboard name='Seismic record'><style />{SIZE}
<datasources><datasource caption='{E.cap}' name='{E.name}' /></datasources>
<datasource-dependencies datasource='{E.name}'>{slice_deps}</datasource-dependencies>
<zones><zone h='100000' id='4' type-v2='layout-basic' w='100000' x='0' y='0'>
{text(11, 0, 0, 23077, 12000, [(head, "Earthquakes within 500 km of Almaty, 1970-2026")], "#1757ac")}
{view(12, 'KPIs', 23077, 0, 76923, 12000, False)}
{filt(13, 'none:mag_class:nk', 0, 12000, 23077, 18000)}{filt(14, 'none:source:nk', 0, 30000, 23077, 13000)}{filt(15, 'none:decade:nk', 0, 43000, 23077, 21000)}
{findings}
{view(17, 'Map', 23077, 12000, 40000, 58000)}{view(18, 'Per year', 63077, 12000, 36923, 29000)}{view(19, 'USGS M4.7+', 63077, 41000, 36923, 29000)}
{view(20, 'Cities', 23077, 70000, 40000, 30000)}{view(21, 'Agreement', 63077, 70000, 36923, 30000)}
</zone></zones><simple-id uuid='{uid()}' /></dashboard>"""

model_text = text(34, 55000, 60000, 45000, 40000, [
    (b, "How good is the model? Tested on 2013-2026, never seen in training"),
    (n, f"Baseline (each cell's historical rate): PR-AUC {base['pr_auc']:.3f}, ROC-AUC {base['roc_auc']:.2f}."),
    (n, f"Logistic regression on recent activity: PR-AUC {lr['pr_auc']:.3f}, ROC-AUC {lr['roc_auc']:.2f}. Watching the top 5% "
        f"of cell-months catches {lr['recall_top5pct']:.0%} of events (baseline {base['recall_top5pct']:.0%})."),
    (n, f"Limit: {su['n']} of {M['setup']['positives_test']} test events struck cells that had been quiet for a year. The model "
        f"caught {su['caught_in_top5pct | logistic regression']} of them, the same as the baseline. It forecasts "
        "aftershock-type activity, not surprise mainshocks."),
    (b, "Recommendation: use the map for where to prepare (building checks, drills), not for when.")])
d2_title = "Can we forecast the next magnitude 4.7+ earthquake? A probability per map cell, not a prediction"
d2 = f"""<dashboard name='Forecast'><style />{SIZE}
<zones><zone h='100000' id='4' type-v2='layout-basic' w='100000' x='0' y='0'>
{text(31, 0, 0, 100000, 9000, [(head, d2_title)], "#1757ac")}
{view(32, 'Forecast grid', 0, 9000, 55000, 91000)}{view(33, 'Top cells', 55000, 9000, 45000, 51000)}
{model_text}
</zone></zones><simple-id uuid='{uid()}' /></dashboard>"""

CARDS = ("<cards><edge name='left'><strip size='160'><card type='pages' /><card type='filters' /><card type='marks' /></strip></edge>"
         "<edge name='top'><strip size='2147483647'><card type='columns' /></strip><strip size='2147483647'><card type='rows' /></strip>"
         "<strip size='31'><card type='title' /></strip></edge></cards>")


def dwin(name, views, active, mx=""):
    vp = "".join(f"<viewpoint name='{v}'><zoom type='entire-view' /></viewpoint>" for v in sorted(views))
    return (f"<window class='dashboard' {mx}name='{name}'><viewpoints>{vp}</viewpoints><active id='{active}' />"
            f"<simple-id uuid='{uid()}' /></window>")


windows = ("".join(f"<window class='worksheet' name='{s}'>{CARDS}<simple-id uuid='{uid()}' /></window>" for s in NAMES)
           + dwin("Seismic record", NAMES[:6], 12, "maximized='true' ") + dwin("Forecast", NAMES[6:], 32))
shared_filters = "".join(
    f"<filter class='categorical' column='{E.f(i)}'><groupfilter function='level-members' level='[{i}]' "
    "user:ui-enumeration='all' user:ui-marker='enumerate' /></filter>" for i in SLICES)
shared = (f"<shared-views><shared-view name='{E.name}'><datasources><datasource caption='{E.cap}' name='{E.name}' /></datasources>"
          f"<datasource-dependencies datasource='{E.name}'>{slice_deps}</datasource-dependencies>{shared_filters}"
          "</shared-view></shared-views>")
manifest = ("<AnimationOnByDefault /><IntuitiveSorting /><IntuitiveSorting_SP2 /><MarkAnimation /><ObjectModelEncapsulateLegacy />"
            "<ObjectModelTableType /><SchemaViewerObjectModel /><SetMembershipControl /><SheetIdentifierTracking />"
            "<SortTagCleanup /><WindowsPersistSimpleIdentifiers />")
twb = f"""<?xml version='1.0' encoding='utf-8' ?>
<workbook original-version='18.1' source-build='2026.3.2 (20263.26.1120.1648)' source-platform='mac' version='18.1' xmlns:user='http://www.tableausoftware.com/xml/user'>
<document-format-change-manifest>{manifest}</document-format-change-manifest>
<preferences><preference name='ui.encoding.shelf.height' value='24' /><preference name='ui.shelf.height' value='26' /></preferences>
<datasources>{E.xml()}{F.xml()}</datasources>{shared}
<worksheets>{''.join(sheets)}</worksheets>
<dashboards>{d1}{d2}</dashboards>
<windows source-height='30'>{windows}</windows>
</workbook>
"""
xml.dom.minidom.parseString(twb.encode("utf-8"))             # fails loudly if the XML is malformed
(TAB / "almaty_earthquakes.twb").write_text(twb, encoding="utf-8")
print("wrote", TAB / "almaty_earthquakes.twb", len(twb), "bytes; data folder:", DIR)
