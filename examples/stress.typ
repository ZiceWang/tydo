// Default: composite stress test. Use --input rows=480 for a larger document.
// Use --input mode=edge to exercise reported conversion losses.
#let mode = sys.inputs.at("mode", default: "main")
#let rows = int(sys.inputs.at("rows", default: "78"))
#set document(title: "Typst to Word stress test", date: none)
#set page(
  paper: "a4",
  flipped: true,
  margin: (left: 17mm, right: 23mm, top: 19mm, bottom: 21mm),
  columns: if mode == "edge" { 4 } else { 3 },
  numbering: "1",
  header: if mode == "edge" { context [Custom running header #counter(page).display()] } else { auto },
)
#set columns(gutter: 6mm)
#set heading(numbering: "1.1")
#set math.equation(numbering: "(1)")
#show figure.where(kind: table): set figure.caption(position: top)
#counter(page).update(7)

#title[Typst to Word conversion stress test]
#outline(depth: 3)

= Reading order and inline structure <stress-start>

正文测试。 *Bold*, _italic_, #underline[underline], #strike[strike],
#highlight[highlight], H#sub[2]O, x#super[2], and `inline-code`.
#link(<stress-results>)[Jump to the final section].
#link("https://typst.app/")[External link].
#footnote[First footnote, with _emphasis_ and inline math $x_1 + x_2$.]

#enum(start: 4,
  [Numbered item
    - Nested bullet
      + Nested numbered item
  ],
  [Second numbered item],
)

/ Fixture: A document with combinations that can break during conversion.
/ Audit: The observed result of that conversion.

#quote(block: true, attribution: [Fixture author])[
  A block quotation with *emphasis* and a #link(<stress-start>)[link].
]

```text
first line
  indented line
    deeper line
```

#colbreak()

== Equations, figures and references <stress-math>

$ A = mat(1, 2; 3, 4) $ <stress-eq>

#math.equation(block: true, numbering: "Eq. I")[$ u = v^2 $] <stress-roman>

#math.equation(block: true, numbering: none)[$ x + y = z $]

References before the objects: @stress-eq, @stress-roman, @stress-wide, @stress-table.
The bibliography citation follows here @hoerl1970.

#let wide-image(path, caption) = figure(
  image(path, width: 55%, alt: "Wide stress plot"),
  scope: "parent",
  placement: top,
  caption: caption,
)
#wide-image("risk-curve.png", [A cross-column figure with $theta$.]) <stress-wide>

#figure(
  table(
    columns: 4,
    table.header(table.cell(colspan: 4)[Merged group heading], [A], [B], [C], [D]),
    table.cell(rowspan: 2)[Vertical merge], [one], [two], [three],
    [four], [five], [six],
  ),
  scope: "parent",
  placement: top,
  caption: [A cross-column table with both merge directions.],
) <stress-table>

The wide objects ended here. #footnote[Second footnote, after both section breaks.]

#pagebreak()

== Rows and page flow <stress-rows>

#table(
  columns: 3,
  table.header([Record], [Value], [Status]),
  ..range(1, rows + 1).map(i => (
    [CASE-#i],
    [#(i * 7)],
    [#if calc.even(i) { [even] } else { [odd] }],
  )).flatten(),
)

= Results and links <stress-results>

Final sentinel after the long table. Back to @stress-start and @stress-wide.
#footnote[Third footnote, after the long table.]

#bibliography("references.bib", title: [References], style: "ieee")

#if mode == "edge" [
  = Explicit edge cases
  #pagebreak(weak: true)
  #pagebreak(to: "odd")
  #align(right)[Right-aligned *stress* paragraph.]
  #align(top + right)[Text with compound alignment that is expected to be audited.]
  #grid(columns: 2, [Left grid cell], [Right grid cell])
  #let weighted-grid(first, second) = grid(columns: (1fr, 3fr), first, second)
  #weighted-grid([A deliberately long *bold label*], [_Value_])
  #grid(columns: (20mm, auto), [Mixed first track], [Mixed second track])
  Edge sentinel after the unsupported constructs.
]
