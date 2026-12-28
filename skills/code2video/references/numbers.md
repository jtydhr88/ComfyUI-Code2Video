# Numbers: tables, charts, counters

## Nodes

- Numbers the user will exchange are one pasted table in the form, read by `C2V_Table`: its `data`, `running` and `totals` go into charts,
  its `total` into a Counter (topic `workflow`, Form values, tables and spoken words).
- `C2V_ChartLayer`: `data` as CSV (`label,value\n2019,2.1\n...`; more columns = more series) or JSON; `chart` = bar,
  hbar, line, area, pie, donut, race, stacked, segments, gauge, radar; `entrance` grow / draw / count;
  `entrance_duration`; `highlight` (row index) + `highlight_at` (seconds) + `highlight_color` + `dim_others` (opacity of the rest); `colors` JSON list;
  `text_color`, `axis_color`, `grid_color`; `font_size`; `prefix` / `suffix` / `decimals`; `bar_radius`, `bar_gap`;
  `axis`, `labels`, `values`, `legend` booleans. Place it with Transform; `width` / `height` are its box.
  `steps` changes the data in the same chart over time: `[{"at": 4, "data": "...", "duration": 1.5}]`, bars and lines move to the new values.
- `C2V_CounterLayer`: `from`, `to`, `decimals`, `prefix`, `suffix`, `count_duration`, `delay`, `style` plain / roll /
  flap, `digits` (fixed width), `size`, `weight`, `color`, `font`. With roll and flap, `text` turns letters in place of digits.
- A Counter that shows a value as it moves (a track, a loudness, a Value Math) has it on both `params.from` and `params.to`, an Animate each. With `to` alone it still
  counts up to the value and lags behind whatever else follows it.
- `C2V_Anchor` measures a point of a chart, `bar0_2` or `point0_2` (series, item), so that any layer can stand on it and follow it.
- A quantity drawn as something else than a bar is a shape whose `scale_y`, `trim_end` or matte follows the value (topics `shapes`, `layout-colour`), or
  a Repeater with as many `copies`.

## Marks and their numbers in step

Whatever shows the same value shows it at the same moment; `c2v_check` reports a number that runs ahead of its mark or behind it.

- Chart `entrance` `grow` / `draw` show every label at its final value while the bars rise; `count` lets the labels count with the bars, all bars together.
  For a line, `draw` and `count` both keep in step.
- Marks that come one at a time: `values` false plus one Counter per bar
  (`delay` = the bar's start, `count_duration` = its grow time), or bars from shapes (Transform `anchor_y` 1,
  `scale_y` keys 0 → 1) each with its Counter, the same easing on both.

## A number beside a label that changes

- A year, a name: people pause the film, so in every frame the number is the one of the label
  shown. One `C2V_Group` per step holds the label and its number, and the next Group starts when it ends. The number stands at
  its value from the first frame of the step, or it counts there while no label is on screen: Counter `from` the last value `to` this
  one, and the label's `start` at the second the count lands. One Counter that runs through all the steps, or keyframes on its `to`,
  shows 6.2 under "2022" when 2022 is 4.8. Whatever else shows the value (a bar, a level, a peak) moves in the same count.

  ```python
  rows, steps, last = [("2021", 3.2), ("2022", 4.8), ("2023", 7.5)], [], 0
  for k, (year, value) in enumerate(rows):
      number = wf.CounterLayer(**{"from": last, "to": value}, decimals=1, count_duration=0.6, size=0.2).Transform(y=0.45)
      label = wf.TextLayer(text=year, size=0.06, start=0.6).Transform(y=0.65).Enter(preset="fade", duration=0.2)
      steps.append(wf.group([number, label], start=2 * k, duration=2))
      last = value
  ```

## Reading them back

Values and labels are compared with the request by eye: `c2v_frames` with `times` at the end and `each`, every number read off the picture.
