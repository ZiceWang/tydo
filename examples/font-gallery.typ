#set document(title: "Font Gallery", date: none)
#set page(paper: "a4", margin: (x: 22mm, y: 20mm), numbering: "1")
#set text(
  font: ((name: "Georgia", covers: "latin-in-cjk"), "Microsoft YaHei"),
  lang: "zh",
  region: "cn",
  size: 11pt,
)

// Keep the native family names and sample strings as CJK font specimens.
#let chinese = (
  ("宋体", "SimSun"),
  ("新宋体", "NSimSun"),
  ("黑体", "SimHei"),
  ("微软雅黑", "Microsoft YaHei"),
  ("仿宋", "FangSong"),
  ("楷体", "KaiTi"),
  ("Noto 宋体", "Noto Serif SC"),
  ("思源黑体", "Source Han Sans SC"),
)

#let latin = (
  "Times New Roman", "Georgia", "Garamond", "Cambria",
  "Arial", "Calibri", "Consolas", "Cascadia Code",
)

#let sheet(rows, sample) = grid(
  columns: (1fr, 2fr),
  inset: (x: 5pt, y: 7pt),
  stroke: (top: 0.45pt + luma(210), bottom: 0.45pt + luma(210)),
  grid.header([Font], [Sample]),
  ..rows.map(((label, family)) => (label, text(font: family, sample))).flatten(),
)

#title[Font Gallery]

= Chinese Fonts

Each row uses the same sample so you can compare strokes, glyph shapes, and punctuation.

#sheet(
  chinese.map(((label, family)) => ([*#label* #linebreak() #family], family)),
  [清风拂过山间，松影落在纸上。 #linebreak() 「字体」·（排版）0123456789],
)

#pagebreak()

= Latin Fonts

Compare serif, sans-serif, and monospaced faces using the same text, numbers, and look-alike characters.

#sheet(
  latin.map(family => ([*#family*], family)),
  [Sphinx of black quartz, judge my vow. #linebreak() I l 1　O 0　0123456789],
)

#pagebreak()

= Mixed Scripts and Font Functions

== Font Pairs in One Paragraph

#text(font: ((name: "Georgia", covers: "latin-in-cjk"), "KaiTi"))[
  Georgia for Latin and KaiTi for CJK. 清风拂过山间，Sphinx of black quartz, reference A-0123.
]

== Local Font Changes

#let in-font(family, content) = text(font: family, content)

The order ID #in-font("Cascadia Code")[A-10O1] uses a monospaced font. The status
#in-font("SimHei")[*已核验*] uses SimHei, and the note #in-font("FangSong")[请保留原件] uses FangSong.

== Fonts in Grid Cells

#grid(
  columns: (35%, 1fr),
  row-gutter: 5pt,
  [Asset ID], in-font("Consolas")[A1L0-O102],
  [Description], in-font("KaiTi")[清风拂过山间，松影落在纸上。],
)

== Font Fallback and Missing Glyphs

#text(font: ("Georgia", "SimHei"))[Georgia 0123，黑体中文。]

This line uses an ordinary font fallback list. The exported DOCX keeps the primary font, and Word chooses a fallback for missing glyphs.
