// User-defined diagrams become one native picture per composition in Word.
#set document(title: "Typst function drawings", date: none)
#set page(columns: 2)

#let node(label, fill) = rect(width: 23mm, height: 10mm, fill: fill, radius: 2pt)[#label]
#let pipeline() = stack(dir: ltr, spacing: 3mm,
  node([Input], aqua),
  line(length: 7mm),
  node([Output], yellow),
)
#let canvas() = block(width: 75mm, height: 20mm)[
  #align(top)[
    #place(top + left, dx: 3mm, dy: 3mm, node([
      #set text(weight: "bold")
      First
    ], aqua))
    #place(top + left, dx: 40mm, dy: 4mm, circle(radius: 5mm, fill: red))
  ]
]

= Composed drawings

#figure(pipeline(), kind: image, caption: [Composition made with a user-defined stack]) <pipeline>

See @pipeline for the first diagram.

#figure(canvas(), kind: image, caption: [Composition using a fixed-size canvas]) <canvas>

See @canvas for the second diagram. A small #circle(radius: 2mm, fill: blue) marker remains inline.

#figure(
  rotate(12deg, node([Tilted], lime), reflow: true),
  kind: image,
  caption: [Composition using rotation],
) <tilted>

The rotation is shown in @tilted.
