// Compile with: typst compile paper-features.typ
#set document(title: "Two-Column Paper Conversion", author: "Example Author", date: none)
#metadata("ieee") <tw-docx-profile>
#set text(font: ("Times New Roman", "SimSun"), size: 10pt, lang: "en")
#set par(justify: true, leading: 0.62em, first-line-indent: 2em)
#let ieee-heading-numbering(..nums) = {
  let levels = nums.pos()
  if levels.len() == 1 { numbering("I.", levels.at(0)) }
  else { numbering("A.", levels.at(1)) }
}
#set heading(numbering: ieee-heading-numbering)
#set math.equation(numbering: "(1)", supplement: [Eq.])
#set figure(gap: 0.6em)
// Adapt IEEEtran conference hierarchy with slightly larger, bold headings.
// Use a little extra space below headings to match the legacy profile.
#show heading: set text(font: ("Times New Roman", "SimHei"), size: 11pt,
  weight: "bold", top-edge: "ascender", bottom-edge: "descender")
// KaiTi supplies the Chinese counterpart of the italic subsection style.
#show heading.where(level: 2): set text(font: ("Times New Roman", "KaiTi"), size: 10.5pt, style: "italic")
#show heading: it => context {
  if target() == "paged" {
    let level = if it.level == auto { it.depth + it.offset } else { it.level }
    let content = [
      #if it.numbering != none { counter(heading).display(it.numbering); h(0.4em) }
      #it.body
    ]
    block(width: 100%, above: 0pt, below: 0pt, sticky: true, breakable: false)[
      #v(6.75pt, weak: false)
      #if level == 1 { align(center, content) } else { content }
      #v(6pt, weak: false)
    ]
  } else { it }
}
#show figure.caption: set text(size: 9pt)
#show bibliography: set text(size: 8.5pt)

#set page(paper: "a4", margin: 18mm, numbering: "1")
#set columns(gutter: 7mm)
#show figure.where(kind: table): set figure.caption(position: top)

#let title-block = [
  #text(size: 17pt, weight: "bold")[Two-Column Paper Conversion]

  #text(size: 11pt)[Full-width Figures and Editable Academic Structures]

  Example Author\
  Typst and Word layout comparison
]
#context if target() == "paged" { align(center, title-block) } else { title-block }

*Abstract.* This document demonstrates wide figures, wide three-rule tables, single-column figures, captions, equation references, and footnotes in a two-column paper. Its chart and values come from the synthetic experiment in the companion example. Word uses sections for wide objects and retains their order in the source. Their page positions may differ from Typst.

*Keywords.* Wide figures, three-rule tables, automatic captions, native equations, footnotes

#show: body => context if target() == "paged" { columns(2, body) } else { body }

= Structure and Reading Order
The paper introduces the experiment in two columns. @fig-wide spans both columns, and the discussion returns to two columns afterward. @tab-wide has seven columns and a caption above it. @fig-local stays within a single column. Together these objects exercise changes in the available width.

Wide and single-column figures share a numbering sequence. Tables have a separate sequence. Word uses REF fields for references and SEQ fields for caption numbers. Existing numbers can be updated. New objects need the same fields and bookmarks.

== Equations and Footnotes
The numbered display remains an editable Word equation.
$ J_lambda(beta) = 1/n norm(y-X beta)_2^2 + lambda norm(beta)_2^2. $ <eq-demo>
The following display is unnumbered.
#math.equation(block: true, numbering: none)[$X = U D V^T.$]
Unnumbered displays leave the numbered sequence intact. The penalty in @eq-demo controls shrinkage along the spectral directions. In the experiment, the standardization parameters are estimated from the training set.

#figure(
  image("risk-curve.png", width: 100%, alt: "Test error versus regularization strength across both columns"),
  scope: "parent", placement: top,
  caption: [Regularization strength and mean test error. The figure spans both columns, with an editable caption and number.],
) <fig-wide>

= Returning to Two Columns
@fig-wide shows the experiment's curve. The horizontal axis gives regularization strength and the vertical axis gives mean test error. Word places the figure in a one-column section and resumes the two-column layout afterward. The image and its caption can be resized or edited in place.

The figure uses the original PNG. The text, equations, captions, notes, and tables remain editable. Changes to fonts or image size can affect pagination.

== Tables with Several Columns
@tab-wide uses seven columns. The converter allocates widths within the available space. Header rows can repeat across pages, and data rows stay together. The top and bottom rules are 1 pt, and the rule below the header is 0.5 pt.

#figure(
  table(
    columns: (1.4fr, 1fr, 1fr, 1fr, 1fr, 1fr, 1.5fr),
    align: center, inset: 5pt, stroke: none,
    table.hline(y: 0, stroke: 1pt),
    table.header([Method], [Train size], [Validation size], [Features], [Train MSE], [Test MSE], [Parameter choice]),
    table.hline(y: 1, stroke: 0.5pt),
    [Least squares], [60], [60], [40], [0.325], [3.385], [Fixed at zero],
    [Fixed ridge], [60], [60], [40], [1.265], [1.752], [Fixed at one],
    [Tuned ridge], [60], [60], [40], [0.827], [1.627], [Validation set],
    table.hline(stroke: 1pt),
  ),
  scope: "parent", placement: top,
  caption: [Seven-column summary of the synthetic experiment in the companion paper.],
) <tab-wide>

= Single-Column Figures and References
The body returns to two columns after the wide table. @fig-local tests that an ordinary figure stays within one column. @fig-wide and @fig-local are the first and second entries in the same figure sequence, while @tab-wide uses the table sequence.

#figure(
  image("risk-curve.png", width: 100%, alt: "Test error curve in a single column"),
  caption: [The same test error curve fitted to a single column.],
) <fig-local>

See @hoerl1970 for the original treatment of ridge regression and @hastie2009 for a textbook discussion. Typst generates the bibliography. The exported entries and citations are static text with clickable links.

In Word, try editing a coefficient in @eq-demo, changing a cell in @tab-wide, or replacing the image in @fig-local. #footnote[This note is an editable Word footnote with its own numbering sequence.]

#bibliography("references.bib", title: [References], style: "ieee")
