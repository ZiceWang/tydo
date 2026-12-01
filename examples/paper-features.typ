// Compile: typst compile paper.typ paper.pdf
// Semantic bridge: typst compile --features html paper.typ paper.html
#set document(title: "双栏论文转换功能验证", author: "转换示例", date: none)
#metadata("ieee") <tw-docx-profile>
#set text(font: ("Times New Roman", "SimSun"), size: 10pt, lang: "zh", region: "CN")
#set par(justify: true, leading: 0.62em, first-line-indent: 2em)
#let ieee-heading-numbering(..nums) = {
  let levels = nums.pos()
  if levels.len() == 1 { numbering("I.", levels.at(0)) }
  else { numbering("A.", levels.at(1)) }
}
#set heading(numbering: ieee-heading-numbering)
#set math.equation(numbering: "(1)", supplement: [式])
#set figure(gap: 0.6em)
// Adapt IEEEtran conference hierarchy with slightly larger, bold headings.
// The nominal skips are 6.75pt / 3.15pt at 10pt; the PDF adds 2.85pt
// below headings to compensate for the following CJK paragraph's font edges.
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
  #text(size: 17pt, font: "SimHei", weight: "bold")[双栏论文转换功能验证]

  #text(size: 11pt)[Full-width Figures and Editable Academic Structures]

  转换示例\
  Typst 与 Word 排版验证
]
#context if target() == "paged" { align(center, title-block) } else { title-block }

*摘要*　本文件验证双栏论文中的跨栏图片、跨栏三线表、普通单栏图片、图表题注、公式交叉引用与脚注。所有曲线和数值沿用原论文的合成实验；此处只演示文档转换，不增加科学结论。Word 使用节切换实现跨栏，图表保留在源文档的逻辑顺序，具体浮动页码可能与 Typst 不同。

*关键词*　跨栏图；三线表；自动题注；原生公式；脚注

#show: body => context if target() == "paged" { columns(2, body) } else { body }

= 结构与阅读顺序
双栏正文先解释实验，然后展示跨栏大图。@fig-wide 的宽度覆盖两栏；图后继续双栏讨论。@tab-wide 使用七列展示配置，表题位于表格上方。@fig-local 保留为单栏图，三种对象共同检验宽度切换。

跨栏与单栏图共用图编号序列，表格使用独立序列。正文里的图表引用在 Word 中转换为 REF 域，题注中的编号转换为 SEQ 域。已有编号可以更新，新增对象时仍需复制相同的域和书签结构。

== 公式与脚注
保留带编号的原生公式
$ J_lambda(beta) = 1/n norm(y-X beta)_2^2 + lambda norm(beta)_2^2. $ <eq-demo>
以及不编号的独立公式
#math.equation(block: true, numbering: none)[$X = U D V^T.$]
不编号公式保持不编号，不挤占后续编号序列。@eq-demo 中的惩罚项用于控制谱方向上的收缩。实验中只使用训练集估计标准化参数。

#figure(
  image("risk-curve.png", width: 100%, alt: "正则化参数与测试误差曲线，覆盖左右两栏"),
  scope: "parent", placement: top,
  caption: [跨栏大图：正则化参数与平均测试误差。图覆盖完整版心宽度，题注和编号仍可编辑。],
) <fig-wide>

= 图后的双栏正文
@fig-wide 展示原论文的实验曲线。横轴为正则化参数，纵轴为平均测试误差。Word 的跨栏图通过单栏节承载，结束后恢复双栏；它不会把图覆盖到正文之上。该方式便于后续修改图片大小及题注文字。

图形本身沿用原始 PNG。正文、公式、题注、脚注和表格保留可编辑结构。改变字体或图片大小会引起重新分页，因此应在最终使用的 Word 环境中检查版面。

== 多列表格
@tab-wide 包含七列，转换器根据实际可用宽度分配列宽。表头可在长表跨页时重复，数据行不从中间拆开。顶线和底线为 1 pt，表头下方为 0.5 pt，继续使用传统三线表。

#figure(
  table(
    columns: (1.4fr, 1fr, 1fr, 1fr, 1fr, 1fr, 1.5fr),
    align: center, inset: 5pt, stroke: none,
    table.hline(y: 0, stroke: 1pt),
    table.header([方法], [训练样本], [验证样本], [特征数], [训练 MSE], [测试 MSE], [参数来源]),
    table.hline(y: 1, stroke: 0.5pt),
    [最小二乘], [60], [60], [40], [0.325], [3.385], [固定为零],
    [固定岭回归], [60], [60], [40], [1.265], [1.752], [预设为一],
    [验证集选择], [60], [60], [40], [0.827], [1.627], [验证集选择],
    table.hline(stroke: 1pt),
  ),
  scope: "parent", placement: top,
  caption: [跨栏七列三线表。数据来自原论文的合成实验汇总。],
) <tab-wide>

= 单栏对象与参考文献
宽表结束后，正文继续使用双栏。@fig-local 是普通单栏图片，用于验证宽图设置不会意外作用于所有图片。@fig-wide 与 @fig-local 的编号分别为同一图序列中的第一项和第二项；@tab-wide 属于独立的表序列。

#figure(
  image("risk-curve.png", width: 100%, alt: "单栏测试误差曲线"),
  caption: [单栏图：同一曲线用于对比单栏宽度。],
) <fig-local>

岭回归的理论背景见 @hoerl1970，教材讨论见 @hastie2009。文献仍由 Typst 在源稿中生成；转换后的文献条目和引文保持静态文本与可点击链接。

后续还可以继续编辑 @eq-demo 的系数、修改 @tab-wide 的单元格，或者替换 @fig-local 的图片。文档不要求把整页转成截图来维持跨栏布局。#footnote[脚注也是可编辑的 Word 脚注。这里说明预处理约定，不参与图表和公式编号。]

#bibliography("references.bib", title: [参考文献], style: "ieee")
