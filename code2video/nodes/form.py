from __future__ import annotations

import difflib
import json

from comfy_api.latest import io

from .. import tabledata
from .common import CAT, Params


class FormValue(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_FormValue", display_name="Form Value", category=f"{CAT}/Composition",
            description="One value of the Composition Params form as an output, for nodes other than layers: the word of Word Timings, the language of Transcribe, the text of Table. Text, colour and "
                        "JSON inputs of layers take {{name}} directly.",
            inputs=[Params.Input("params", tooltip="The form, from Composition Params."), io.String.Input("name", default="", tooltip="The name of the field in "
                                                                                        "Composition Params.")],
            outputs=[io.String.Output("text"), io.Float.Output("number"), io.Int.Output("integer")])

    @classmethod
    def execute(cls, params, name) -> io.NodeOutput:
        if name not in params:
            near = difflib.get_close_matches(name, params, n=3, cutoff=0.5)
            raise ValueError(f"Form Value: the form has no {name!r}" + (f" (did you mean {', '.join(near)}?)" if near else "") +
                             f"; it has {', '.join(params) or 'no params'}")
        v = params[name].get("default")
        text = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
        try:
            number = float(v)
        except (TypeError, ValueError):
            number = 0.0
        return io.NodeOutput(text, number, round(number))


class Table(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_Table", display_name="Table", category=f"{CAT}/Data",
            description="Reads a pasted table, one line per item: a name and its numbers, separated by spaces, tabs or commas, "
                        "with or without a first line of column names. Gives it to a Chart Layer as series, as running "
                        "totals for a chart race and as one total per item, and single names and numbers to other nodes.",
            inputs=[io.String.Input("text", multiline=True, default="A 1 2 3\nB 4 5 6",
                                    tooltip="The table. Connect Form Value to keep it in the form."),
                    io.Int.Input("row", default=0, min=-10000, max=10000, optional=True,
                                 tooltip="Line for name and value: 0 = the first, -1 = the last."),
                    io.Int.Input("column", default=-1, min=-1, max=10000, optional=True,
                                 tooltip="Number of that line for value: 0 = the first, -1 = the sum of the line.")],
            outputs=[io.String.Output("data", tooltip="CSV for a Chart Layer: one row per column of the table, one series per item."),
                     io.String.Output("running", tooltip="The same, adding up from column to column, for chart race."),
                     io.String.Output("totals", tooltip="CSV name,value: the sum of each line, for a donut, pie or bar chart."),
                     io.Float.Output("total", tooltip="The sum of the whole table."),
                     io.String.Output("name", tooltip="The name in line row."), io.Float.Output("value")])

    @classmethod
    def execute(cls, text, row=0, column=-1) -> io.NodeOutput:
        t = tabledata.read(text)
        if not -len(t.rows) <= row < len(t.rows):
            raise ValueError(f"Table: no line {row}, the table has {len(t.rows)} (0 to {len(t.rows) - 1})")
        name, values = t.rows[row]
        if column >= len(values):
            raise ValueError(f"Table: no column {column}, a line has {len(values)} numbers (0 to {len(values) - 1})")
        return io.NodeOutput(t.series(), t.series(running=True), t.totals(), t.total, name,
                             float(sum(values) if column < 0 else values[column]))


NODES = [FormValue, Table]
