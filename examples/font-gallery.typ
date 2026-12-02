#set document(title: "字体样张", date: none)
#set page(paper: "a4", margin: (x: 22mm, y: 20mm), numbering: "1")
#set text(
  font: ((name: "Georgia", covers: "latin-in-cjk"), "Microsoft YaHei"),
  lang: "zh",
  region: "cn",
  size: 11pt,
)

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
  grid.header([字体], [样文]),
  ..rows.map(((label, family)) => (label, text(font: family, sample))).flatten(),
)

#title[字体样张]

= 中文字体

每行使用同一段样文，对照笔画、字面和标点。

#sheet(
  chinese.map(((label, family)) => ([*#label* #linebreak() #family], family)),
  [清风拂过山间，松影落在纸上。 #linebreak() 「字体」·（排版）0123456789],
)

#pagebreak()

= 西文字体

用同一段英文、数字和形近字符对照衬线、无衬线与等宽字体。

#sheet(
  latin.map(family => ([*#family*], family)),
  [Sphinx of black quartz, judge my vow. #linebreak() I l 1　O 0　0123456789],
)

#pagebreak()

= 混排与函数换字体

== 同一段指定中西文字体

#text(font: ((name: "Georgia", covers: "latin-in-cjk"), "KaiTi"))[
  楷体搭配 Georgia。清风拂过山间，Sphinx of black quartz，编号 A-0123。
]

== 局部换字体

#let in-font(family, content) = text(font: family, content)

订单号 #in-font("Cascadia Code")[A-10O1] 采用等宽字，状态
#in-font("SimHei")[*已核验*] 采用黑体，备注 #in-font("FangSong")[请保留原件] 采用仿宋。

== 网格单元格

#grid(
  columns: (35%, 1fr),
  row-gutter: 5pt,
  [资产编号], in-font("Consolas")[A1L0-O102],
  [登记说明], in-font("KaiTi")[清风拂过山间，松影落在纸上。],
)

== 候选字体与缺字

#text(font: ("Georgia", "SimHei"))[Georgia 0123，黑体中文。]

这行使用普通候选字体列表。导出到 Word 后保留首选字体，缺字由 Word 选用替代字体。
