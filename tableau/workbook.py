"""Write a Tableau workbook from Python.

A .twbx file is a zip holding an XML description of the sheets plus the data. This
module covers only what the dashboards here need: bars, lines, points, heatmaps,
big numbers, sorting, top-N, and a filter shared by a dashboard's sheets.

A field is written as "how:column", for example "sum:revenue", "none:store_name"
or "calc:Shelf availability". "calc" means a calculated field from add_source().
"""

import uuid
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

HOW = {  # how: (Tableau's name for it, prefix, discrete or continuous)
    "none": ("None", "none", "nk"), "date": ("None", "none", "qk"),
    "month": ("Month-Trunc", "tmn", "qk"), "sum": ("Sum", "sum", "qk"),
    "avg": ("Avg", "avg", "qk"), "median": ("Median", "med", "qk"),
    "min": ("Min", "min", "qk"), "max": ("Max", "max", "qk"), "calc": ("User", "usr", "qk"),
}
INK, MUTED, ACCENT = "#1f2933", "#616e7c", "#2f6690"
PALETTE = ["#2f6690", "#d97732", "#7a9e7e", "#9a6fb0", "#c9b458", "#8a9aa8"]


def tag(name, _body="", /, **attributes):
    text = "".join(f" {k.replace('__', '-')}={quoteattr(str(v))}" for k, v in attributes.items())
    return f"<{name}{text}>{_body}</{name}>" if _body else f"<{name}{text} />"


def text_run(words, size, color=INK, bold=False):
    extra = {"bold": "true"} if bold else {}
    return tag("run", escape(words), fontcolor=color, fontsize=size, **extra)


class Source:
    def __init__(self, table, caption, columns, calculations, formats):
        self.table, self.caption = table, caption
        self.name = f"federated.{uuid.uuid5(uuid.NAMESPACE_DNS, table).hex[:28]}"
        self.columns = columns            # column -> string, integer, real, date, datetime, boolean
        self.calculations = calculations  # caption -> formula
        self.formats = formats            # column or caption -> Tableau number format

    def column(self, name):
        if name in self.calculations:
            calculation = tag("calculation", formula=self.calculations[name], **{"class": "tableau"})
            attributes = dict(caption=name, datatype="real", role="measure", type="quantitative")
            return tag("column", calculation, name=f"[{self.key(name)}]", **attributes, **self.format(name))
        kind = self.columns[name]
        measure = kind in ("integer", "real")
        return tag("column", caption=name.replace("_", " ").capitalize(), datatype=kind,
                   name=f"[{name}]", role="measure" if measure else "dimension",
                   type="quantitative" if measure else "ordinal" if "date" in kind else "nominal",
                   **self.format(name))

    def format(self, name):
        return {"default-format": self.formats[name]} if name in self.formats else {}

    def key(self, name):
        if name not in self.calculations:
            return name
        return "Calculation_" + str(list(self.calculations).index(name) + 1).zfill(4)

    def pill(self, field):
        how, name = field.split(":", 1)
        _, prefix, suffix = HOW[how]
        return f"[{prefix}:{self.key(name)}:{suffix}]"

    def full(self, field):
        return f"[{self.name}].{self.pill(field)}"

    def instance(self, field):
        how, name = field.split(":", 1)
        derivation, _, suffix = HOW[how]
        return tag("column-instance", column=f"[{self.key(name)}]", derivation=derivation,
                   name=self.pill(field), pivot="key",
                   type="nominal" if suffix == "nk" else "quantitative")

    def dependencies(self, fields):
        names = {field.split(":", 1)[1] for field in fields}
        for name in list(names):  # a calculation also needs the columns it uses
            names |= {c for c in self.columns if f"[{c}]" in self.calculations.get(name, "")}
        body = "".join(self.column(n) for n in sorted(names))
        body += "".join(self.instance(f) for f in sorted(set(fields)))
        return tag("datasource-dependencies", body, datasource=self.name)

    def xml(self, hyper_path):
        connection = f"hyper.{self.name[-20:]}"
        inner = tag("connection", authentication="auth-none", dbname=hyper_path, schema="public",
                    username="tableau_internal_user", **{"class": "hyper", "default-settings": "yes"})
        named = tag("named-connections", tag("named-connection", inner, caption=Path(hyper_path).stem,
                                             name=connection))
        relation = tag("relation", connection=connection, name=self.table,
                       table=f"[public].[{self.table}]", type="table")
        body = tag("connection", named + relation, **{"class": "federated"})
        body += tag("aliases", enabled="yes")
        body += "".join(self.column(n) for n in [*self.columns, *self.calculations])
        return tag("datasource", body, caption=self.caption, inline="true", name=self.name,
                   version="18.1")


class Workbook:
    def __init__(self):
        self.sources, self.sheets, self.dashboards = [], {}, []

    def add_source(self, table, caption, columns, calculations=None, formats=None):
        source = Source(table, caption, columns, calculations or {}, formats or {})
        self.sources.append(source)
        return source

    def add_sheet(self, name, source, title="", rows=(), cols=(), mark="Bar", color=None, detail=(),
                  label=None, sort_by=None, descending=True, top=None, keep=None, filter_on=None,
                  number=False, colors=None, axis_from_zero=True, hide_axis=False):
        """One chart. `top` is (field to limit, count, expression to rank by, 'top' or 'bottom')."""
        fields = [*rows, *cols, *detail]
        fields += [f for f in (color, label, sort_by, keep and keep[0]) if f]
        fields += [filter_on] if filter_on else []
        fields += [top[0]] if top else []

        view = tag("datasources", tag("datasource", caption=source.caption, name=source.name))
        view += source.dependencies(fields)
        filtered = []
        if filter_on:
            view += tag("filter", tag("groupfilter", function="level-members", level=source.pill(filter_on)),
                        column=source.full(filter_on), **{"class": "categorical", "filter-group": "2"})
            filtered.append(filter_on)
        if keep:  # (field, smallest, largest)
            view += tag("filter", tag("min", str(keep[1])) + tag("max", str(keep[2])),
                        column=source.full(keep[0]), **{"class": "quantitative",
                                                        "included-values": "in-range"})
            filtered.append(keep[0])
        if top:
            field, count, expression, end = top
            ordered = tag("groupfilter", tag("groupfilter", function="level-members", level=source.pill(field)),
                          direction="DESC" if end == "top" else "ASC", expression=expression, function="order")
            view += tag("filter", tag("groupfilter", ordered, count=count, end="top", function="end",
                                      units="records"),
                        column=source.full(field), **{"class": "categorical"})
            filtered.append(field)
        if sort_by:
            view += tag("computed-sort", column=source.full(rows[0]), using=source.full(sort_by),
                        direction="DESC" if descending else "ASC")
        if filtered:
            view += tag("slices", "".join(tag("column", source.full(f)) for f in filtered))
        view += tag("aggregation", value="true")

        encodings = ""
        if color:
            encodings += tag("color", column=source.full(color))
        for field in detail:
            encodings += tag("lod", column=source.full(field))
        if label:
            encodings += tag("text", column=source.full(label))
        pane = tag("view", tag("breakdown", value="auto")) + tag("mark", **{"class": mark})
        pane += tag("encodings", encodings) if encodings else ""
        if number:
            words = tag("formatted-text", tag("run", escape(f"<{source.full(label)}>"), fontsize=20,
                                              fontcolor=INK, bold="true"))
            pane += tag("customized-label", words)
        looks = tag("format", attr="mark-labels-show", value="true" if label else "false")
        if not color:
            looks += tag("format", attr="mark-color", value=ACCENT)
        pane += tag("style", tag("style-rule", looks, element="mark"))

        style = self._style(source, rows, cols, color, colors, axis_from_zero, hide_axis)
        table = tag("view", view) + (tag("style", style) if style else "<style />")
        table += tag("panes", tag("pane", pane, **{"selection-relaxation-option": "selection-relaxation-allow"}))
        table += tag("rows", self._shelf(source, rows)) + tag("cols", self._shelf(source, cols))
        heading = tag("layout-options", tag("title", tag("formatted-text", text_run(title or name, 11, INK, True))))
        self.sheets[name] = tag("worksheet", heading + tag("table", table) + self._id(name), name=name)
        return name

    @staticmethod
    def _shelf(source, fields):
        if not fields:
            return ""
        joined = [source.full(f) for f in fields]
        if len(joined) == 1:
            return joined[0]
        measures = all(HOW[f.split(":")[0]][2] == "qk" for f in fields)
        return "(" + (" + " if measures else " / ").join(joined) + ")"

    @staticmethod
    def _style(source, rows, cols, color, colors, axis_from_zero, hide_axis):
        style = ""
        axis = ""
        for scope, fields in (("rows", rows), ("cols", cols)):
            for field in fields:
                if HOW[field.split(":")[0]][2] != "qk" or field.startswith(("date:", "month:")):
                    continue
                if not axis_from_zero:
                    axis += tag("encoding", attr="space", field=source.full(field), scope=scope, type="space",
                                **{"class": "0", "field-type": "quantitative", "include-zero": "false"})
                if hide_axis:
                    axis += tag("format", attr="display", field=source.full(field), scope=scope,
                                value="false", **{"class": "0"})
        if axis:
            style += tag("style-rule", axis, element="axis")
        style += tag("style-rule", tag("format", attr="line-visibility", scope="rows", value="off")
                     + tag("format", attr="line-visibility", scope="cols", value="off"), element="gridline")
        if color and isinstance(colors, dict):
            maps = "".join(tag("map", tag("bucket", escape(f'"{value}"')), to=shade)
                           for value, shade in colors.items())
            style += tag("style-rule", tag("encoding", maps, attr="color", field=source.full(color),
                                           type="palette"), element="mark")
        elif color and colors:  # two shades, low to high
            shades = "".join(tag("color", shade) for shade in colors)
            custom = tag("color-palette", shades, custom="true", name="", type="ordered-sequential")
            style += tag("style-rule", tag("encoding", custom, attr="color", field=source.full(color),
                                           type="interpolated"), element="mark")
        return style

    @staticmethod
    def _id(name):
        return tag("simple-id", uuid="{" + str(uuid.uuid5(uuid.NAMESPACE_DNS, name)).upper() + "}")

    def add_dashboard(self, name, subtitle, zones, filter_field=None, width=1200, height=800):
        """Zones are (sheet, x, y, width, height) in pixels, below a 70-pixel header."""
        numbers = iter(range(3, 1000))

        def place(x, y, w, h):
            return dict(id=next(numbers), x=round(x * 100000 / width), y=round(y * 100000 / height),
                        w=round(w * 100000 / width), h=round(h * 100000 / height))

        margin = tag("zone-style", tag("format", attr="margin", value="6"))
        header = tag("formatted-text", text_run(name + "\n", 18, INK, True) + text_run(subtitle, 10, MUTED))
        body = tag("zone", header + margin, **place(10, 6, width - 260, 64), **{"type-v2": "text"})
        sheets = [zone[0] for zone in zones]
        extra = ""
        if filter_field:
            owner, source, field = filter_field
            body += tag("zone", margin, name=owner, param=source.full(field), mode="checkdropdown",
                        **place(width - 240, 8, 230, 56), **{"type-v2": "filter"})
            extra = tag("datasources", tag("datasource", caption=source.caption, name=source.name))
            extra += source.dependencies([field])
        for sheet, x, y, w, h in zones:
            body += tag("zone", margin, name=sheet, **place(x, y, w, h))
        page = tag("zone", body, h=100000, w=100000, x=0, y=0, id=2, **{"type-v2": "layout-basic"})
        size = tag("size", maxheight=height, minheight=height, maxwidth=width, minwidth=width)
        self.dashboards.append((name, sheets, tag(
            "dashboard", "<style />" + size + extra + tag("zones", page) + self._id("dashboard " + name),
            name=name)))

    def save(self, path, hyper_file):
        inside = f"Data/{Path(hyper_file).name}"
        windows = ""
        for number, (name, sheets, _) in enumerate(self.dashboards):
            views = "".join(tag("viewpoint", tag("zoom", type="entire-view"), name=s) for s in sheets)
            first = {"maximized": "true"} if number == 0 else {}
            windows += tag("window", tag("viewpoints", views) + tag("active", id="-1"), name=name,
                           **{"class": "dashboard"}, **first)
        for name in self.sheets:
            windows += tag("window", self._id("window " + name), name=name, hidden="true",
                           **{"class": "worksheet"})
        palette = tag("preferences", "")
        body = palette + tag("datasources", "".join(s.xml(inside) for s in self.sources))
        body += tag("worksheets", "".join(self.sheets.values()))
        body += tag("dashboards", "".join(xml for *_, xml in self.dashboards))
        body += tag("windows", windows)
        document = "<?xml version='1.0' encoding='utf-8' ?>\n" + tag(
            "workbook", body, version="18.1", **{"source-build": "2026.3.0", "source-platform": "mac",
                                               "xmlns:user": "http://www.tableausoftware.com/xml/user"})
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as package:
            package.writestr(Path(path).with_suffix(".twb").name, document)
            package.write(hyper_file, inside)
