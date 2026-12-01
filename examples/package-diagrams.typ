// The pinned packages are downloaded by Typst on first use.
#import "@preview/cetz:0.5.3"
#import "@preview/fletcher:0.6.0": diagram, node, edge

#set document(title: "Diagrams from imported Typst functions", date: none)
#let include-text = sys.inputs.at("text", default: "yes") == "yes"

#let chart(values) = cetz.canvas({
  import cetz.draw: *
  line((0, 0), (3, 0), mark: (end: ">"))
  for (i, value) in values.enumerate() {
    let x = 0.4 + i * 1.1
    rect((x, 0), (x + 0.6, value), fill: (blue, orange).at(i))
    content((x + 0.3, value + 0.25), [$x_#(i + 1) = #value$])
  }
})

#let workflow(first, last) = diagram(
  node-stroke: 0.8pt,
  node-fill: blue.lighten(85%),
  spacing: 30pt,
  node((0, 0), first),
  edge((0, 0), (1, 0), "-|>", [check]),
  node((1, 0), last),
)

#if include-text [= Diagrams from imported Typst functions]

#figure(chart((1.2, 1.8)), caption: [Measurements drawn with CeTZ]) <bars>

#figure(workflow([Input], [Output]), caption: [Workflow drawn with Fletcher]) <flow>

#if include-text [
  See @bars for the measurements and @flow for the workflow. The difference is $x_2 - x_1$.
]
