# Typst 论文转 Word 转换器

转换器以 Typst HTML、分页求值和 Pandoc 为基础，再把分节、题注、编号及引用恢复成 Word 原生结构。

## 通用 Typst 文档

转换只需要指定 Typst 入口。转换器自己生成 HTML，并让 Typst 分页求值读取源稿的版式。有显式论文模板标记的旧稿继续使用对应的 Word 映射。`--style` 是可选覆盖项。

```powershell
uv run typ2docx "D:\my-project\main.typ" --output "D:\my-project\main.docx"
```

| Typst 写法 | Word 中的结果 |
| --- | --- |
| `title`、多级标题、`outline` | Word 标题样式和可点击的静态目录。通用模式以 Typst 的黑色粗体、字号层级和左对齐配置标题。正文开头的普通段落保持正文样式 |
| 项目符号、编号列表、术语表、块引用、代码 | 保留列表层级、术语与定义、引用段落、代码行和缩进 |
| 行内格式 | 保留粗体、斜体、下划线、删除线、上下标和黄色高亮 |
| 字体和字号 | 通用模式以 Typst 的 Libertinus Serif 和 11 pt 为正文默认值。`set text` 或局部 `text` 指定的字体和字号可写为 Word 字符样式，支持显式的 `latin-in-cjk` 字体组合。普通字体列表取首选字体，复杂字形覆盖规则、题注和链接的局部字体会记入 `fonts` 审计。字体文件由打开 Word 的环境提供 |
| 文字颜色 | 通用模式默认文字和链接为黑色。正文、标题、单元格、脚注、题注和链接中的不透明纯色写入对应 Word 文字。渐变、图案和透明填色记入 `fonts.unsupported_fills`，公式颜色暂未映射 |
| `table`、`grid` 的外观 | 通用模式保留常用的固定、百分比和 `fr` 列宽，以及统一绝对内边距、常规实线和静态列对齐。默认表格靠左，默认单元格靠左、靠上。精确行距、网格间距及复杂分隔线和动态样式仍有差异 |
| `table.header`、`table.cell(colspan: ..., rowspan: ...)` | 原生合并单元格和多行重复表头。无表头的普通表不会自动增加表头 |
| 表格内数学、自定义公式编号 | 保留原生公式。非标准编号在 Typst 返回文本时保留为静态文本，正文引用仍可点击 |
| `bibliography` | 保留参考文献和引用链接，编号内容来自 Typst |
| 单一页面设置 | 从 Typst 分页求值读取纸张尺寸、横竖版、绝对及百分比页边距、一到四栏及栏距。默认 `4%` 和百分比加固定长度的栏距按正文宽度计算，也支持模板或宏设置这些参数 |
| 页码、`pagebreak()`、`colbreak()` | 支持连续十进制页码和起始页码，以及正文顶层普通分页和换栏。Word 使用原生页码域和分页、换栏符 |
| `grid` | 正文、普通 `block` 及顶层 `figure` 中的网格转成可编辑 Word 表格。支持合并单元格、`x`/`y` 坐标、首部单个可重复表头和未填满的末行。列宽支持固定长度、百分比、`fr` 及混排。规则网格可以混入 `auto`，按内容估算宽度。单元格支持粗斜体、软换行和行内公式。超宽缩放会报告，网格间距、行高和复杂单元格装饰列在审计中 |
| 水平 `align` | 正文或普通 `block` 中含文字、粗斜体或行内公式的段落可用 Word 原生左对齐、居中或右对齐 |
| 固定页眉页脚 | 整篇一致的纯文本写入 Word 原生页眉页脚。字体和垂直位置使用 Word 的排版设置 |

每次导出的 `.audit.json` 里，`layout.applied_mm` 记录实际应用的页面设置，`layout.issues` 记录有意降级或没有取得的版式。Typst HTML 诊断带源文件、行列和 `mapped` 或 `unmapped` 状态。`pandoc_warnings` 记录 Pandoc 的警告。加 `--strict` 时，未映射的告警和降级会阻止写出 DOCX。HTML 实验功能通告和已恢复的诊断不算失败。

通用页面子集暂不覆盖混合纸张或版心、五栏以上、镜像页边距、动态或富文本页眉页脚、依奇偶页分页、弱分页和复合对齐。`grid` 的多级或中途表头、`grid.footer`、装饰分隔线、表格单元格内嵌套的网格，以及与合并或显式坐标一起使用的混合 `auto` 列会列为未映射。Typst 的自动断行、浮动位置和分页由 Word 重新计算。某些混合页面设置会让上游 HTML 编译直接拒绝。已经使用 `data-tw` 显式标记的分节和分页仍然支持。

输出包的顺序和生成时间固定，回归会对同一输入的两次 DOCX 逐字节比较。复现依赖相同的工具版本、字体、资源、输入参数和源稿求值结果。源稿若主动读取当前日期，日期也会影响结果。

模板也可以主动提供分页标记。脚本会识别以下既有写法：

```typst
#show pagebreak: it => context if target() == "html" {
  html.elem("div", attrs: ("data-tw": "page-break"))[]
} else {
  it
}
```

## 已实现并验证

| 功能 | Word 中的结果 |
| --- | --- |
| 跨栏大图 | 图片和题注进入单栏节，结束后恢复双栏正文 |
| 跨栏表格 | 原生 Word 表格，可编辑单元格，支持超过三列 |
| 图表题注 | 图、表分别使用 SEQ 编号域；恢复源稿的上方或下方题注位置 |
| 图表引用 | 正文中的标准十进制图表引用转换为 REF 域 |
| 三线表 | 1 pt 顶线和底线、0.5 pt 表头线，无竖线、无底纹 |
| 长表基础设置 | 表头可跨页重复，行不从中间拆开，允许整张表跨页延续 |
| 公式 | 原生 OMML；十进制公式编号使用 SEQ，引用使用 REF |
| 不编号公式 | 保留原生数学结构，不增加编号，不占用编号序列 |
| 脚注 | 转为原生 Word 脚注，从 1 开始连续编号 |
| 图片 | 按当前栏宽等比例缩放，保留替代文字。正文和脚注内的 SVG 都保留矢量，并在缺少位图时用 Typst 生成 PNG 备份 |
| 基本绘图指令 | 自动识别 Typst 执行后得到的 `rect`、`square`、`circle`、`ellipse`、`line`、`polygon`、`curve`。原生绘制结果作为 SVG 图片，独立图或带题注的图可保留引用 |
| 自定义函数生成的组合图 | 图元、短文字与无标签的行内公式可合成整张 SVG，支持 `stack`、图形变换，以及固定尺寸 `block` 内的 `place`。图内公式随图保留。含标题、列表或独立显示公式的组合继续列在审计中 |
| CeTZ 与 Fletcher | `examples/package-diagrams.typ` 用 CeTZ 0.5.3 画柱状图、用 Fletcher 0.6.0 画流程图，两张图都作为 SVG 插入，题注和引用使用 Word 域。首次运行由 Typst 下载示例依赖 |
| 输入与版心 | 可指定输入文件、单栏或双栏、A4 页边距与栏距 |
| 检查报告 | 输出 `.audit.json`，记录跨栏对象、数学对象、SEQ、REF 和失效引用 |

`examples/paper-features.typ` 是功能演示，包含跨栏大图、跨栏七列表格、普通单栏图、上置表题、带编号与不编号公式，以及脚注。原来的 `paper.typ` 也已使用新版转换器重新验证。

## 安装与运行

需安装 Typst 0.15.1 或更新版、Pandoc（本次实测 3.14）和 uv。Windows 字体使用 SimSun、SimHei、KaiTi、Times New Roman、Cambria Math。

```powershell
uv run typ2docx examples/paper-features.typ --output paper-features.docx --pandoc "C:/path/to/pandoc.exe"
```

传入一个 `.typ` 入口作为位置参数。默认输出为输入文件名加 `-editable.docx`，报告默认与 DOCX 同名并使用 `.audit.json`。

兼容旧论文模板时，可以在模板中一次性声明 `#metadata("ieee") <tw-docx-profile>`，或依赖旧心理学模板已有的刊头标记。其他项目无需声明。命令行显式传入的 `--style`、`--columns`、`--margin-mm` 和 `--gutter-mm` 优先于提取值。

```powershell
# 每个跨栏图表从新页开始，适合较高的大图
uv run typ2docx my-paper.typ --wide-placement page

# 调整版心；源稿自己的 PDF 页设置也应相应修改
uv run typ2docx my-paper.typ --margin-mm 20 --gutter-mm 8

# 单栏导出
uv run typ2docx my-paper.typ --columns 1
```

输入文件引用项目根目录资源时，可加 `--root "项目根目录"`；指定报告位置可用 `--report report.json`。

## 跨栏图的 Typst 写法

```typst
#figure(
  image("overview.png", width: 100%, alt: "方法整体流程"),
  scope: "parent",
  placement: top,
  caption: [方法整体流程。],
) <fig-overview>

如 @fig-overview 所示，……
```

`scope: "parent"` 与非 `none` 的 `placement` 共同表示跨栏；只写 `scope` 而不设置浮动位置，在 Typst 中没有跨栏效果。转换器通过 Typst 自己执行宏后读取元素属性，因此宏或 show 规则生成的标准 figure 也可识别。[Typst figure 文档](https://typst.app/docs/reference/model/figure/)

## 跨栏三线表的 Typst 写法

```typst
#show figure.where(kind: table): set figure.caption(position: top)

#figure(
  table(
    columns: 4,
    stroke: none,
    table.hline(y: 0, stroke: 1pt),
    table.header([方法], [参数], [误差], [时间]),
    table.hline(y: 1, stroke: 0.5pt),
    [方法 A], [10], [0.12], [1.5 s],
    [方法 B], [20], [0.09], [2.1 s],
    table.hline(stroke: 1pt),
  ),
  scope: "parent", placement: top,
  caption: [不同方法的比较。],
) <tab-comparison>
```

Word 列宽根据版心和单元格文本分配，论文模式下普通两三列表保留原论文的列宽比例。支持横向和纵向合并及多行重复表头。逐单元格自定义线条仍取决于 Typst HTML 能否表达。

## Word 中更新编号

按 `Ctrl+A`、`F9` 更新已有公式和图表的编号及引用。新增公式或题注时，需要沿用 SEQ 域；新建引用还需要对应书签。普通手敲的数字不会自动加入序列。最方便的维护方式仍是修改 Typst，再重新导出。

## 排版边界

跨栏默认用连续分节实现，按源码中的逻辑位置插入，前面的双栏可能重新平衡；不会复制 Typst 的浮动队列，也不保证相同页码或页顶位置。`--wide-placement page` 会让跨栏对象从新页开始。[Word 分节机制](https://python-docx.readthedocs.io/en/latest/user/sections.html)

脚注与连续分节同时出现在一页时，Word 或 LibreOffice 可能额外分页。转换器启用了 Word 对这一情形的兼容设置，但不同排版引擎仍可能有差异；较复杂稿件应检查最终 Word 环境的分页。[Microsoft 对这一行为的说明](https://learn.microsoft.com/nl-be/openspecs/office_standards/ms-oe376/8a382070-ad9b-4723-98f9-49f0277f56cd)

标准图表的 `"1"` 和公式的 `"(1)"`、`"1"` 编号可转动态域。自定义图表或公式编号使用静态文本。公式编号函数若返回富内容，转换器会在审计中报告编号缺失。章节编号、文献条目和文献引文保持为静态内容及链接。

子图独立计数、算法环境、任意绘图插件、复杂环绕和嵌套 figure 暂未支持。布局依赖 `context`、`align`、`grid` 等元素的模板，需要提供 HTML 兼容分支，不能把 PDF 中能编译当成 HTML 可转换的保证。[Typst HTML 导出限制](https://typst.app/docs/reference/html/)

示例 PDF 由 Typst 生成；Word 由本机 LibreOffice 渲染逐页检查。正文、公式、题注和表格可编辑，PNG 图片本身不变成可编辑矢量图。

## 回归检查

```powershell
uv run pytest
```

检查真实转换结果的栏宽、节切换、图表域、脚注、原生数学和书签目标；测试中间文件放在 `work/` 下。结构检查通过后，最终交付仍需渲染并目视检查分页。

## 压测稿

`stress.typ` 把目录、三栏和换栏、跨整版图表、两种公式编号、三条脚注、合并表头和跨页长表放在同一份稿中。`rows` 控制长表的行数。边界模式切换到四栏，并保留弱分页、奇数页分页、自定义页眉、显式对齐和不同列宽的网格作为审计用例。

```powershell
uv run typ2docx examples/stress.typ --strict
uv run typ2docx examples/stress.typ --typst-input rows=480 --output work\stress-large.docx --strict
uv run typ2docx examples/stress.typ --typst-input mode=edge --typst-input rows=12 --output work\stress-edge.docx
```
