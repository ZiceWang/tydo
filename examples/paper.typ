// Compile: typst compile paper.typ paper.pdf
// Semantic bridge: typst compile --features html paper.typ paper.html
#set document(title: "相关特征下岭回归的偏差与泛化误差", author: "示例作者", date: none)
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

#set page(paper: "a4", margin: (x: 18mm, top: 18mm, bottom: 18mm), numbering: "1", number-align: center)
#set columns(gutter: 7mm)

#let title-block = [
  #text(size: 17pt, weight: "bold", font: "SimHei")[相关特征下岭回归的偏差与泛化误差]

  #text(size: 11pt)[Bias and Generalization of Ridge Regression with Correlated Features]

  示例作者\
  计算方法研究组
]
#context if target() == "paged" { align(center, title-block) } else { title-block }

#block(inset: (y: 6pt))[
  *摘要*　当特征高度相关且训练样本有限时，最小二乘估计可能对采样噪声敏感。本文从二次目标函数出发，推导岭回归的闭式解、谱收缩形式与条件偏差方差，并用可复现的合成实验比较最小二乘、固定正则化和验证集选择三种方法。实验使用 40 维相关特征、60 个训练样本和 20 个随机种子，所有超参数仅由验证集决定。结果表明，适度收缩能降低该设定下的平均测试误差，而过强正则化会引入明显欠拟合。本文同时给出训练标准化、数据划分及数值求解细节，说明结果适用的条件与局限。

  *关键词*　岭回归；多重共线性；偏差方差；验证集；可复现计算
]

#show: body => context if target() == "paged" { columns(2, body) } else { body }

= 引言 <sec-intro>
线性模型的可解释性和求解效率使其适合作为回归任务的基线。然而，低训练误差并不必然带来低测试误差。若设计矩阵的若干列近似线性相关，模型可以通过幅度较大、符号相反的系数拟合噪声。训练数据略有变化，系数便可能显著改变。

Hoerl 和 Kennard 提出的岭回归通过对系数施加二次惩罚缓解这一问题 @hoerl1970。它允许估计产生偏差，以换取方差的下降。实际使用中仍需回答两个问题：收缩作用于哪些方向，以及应当收缩多少。前者可由奇异值分解解释，后者需要独立的数据选择机制。

本文以经典岭回归为对象，不提出新的估计器。我们给出统一的目标函数约定，推导与之对应的解析表达式，再用合成数据检验误差随正则化强度变化的趋势。实验同时保留独立测试集，避免用测试误差选择超参数。@sec-method 给出方法，@sec-experiment 说明实验设置，@sec-results 报告结果，@sec-discussion 讨论局限。

= 相关工作 <sec-related>
岭回归在普通最小二乘的法方程中加入对角修正。原始研究将这种修正与非正交预测变量下的估计不稳定联系起来 @hoerl1970。现代统计学习教材则把岭回归放在收缩估计和模型复杂度控制的框架中，强调预测风险与训练拟合之间的区别 @hastie2009。

通用机器学习软件提供了正则化线性模型和数据预处理接口 @pedregosa2011。使用这类接口时，必须核对目标函数的归一化方式：若某实现使用残差平方和，而本文使用平均残差平方，则两者的正则化参数相差训练样本数这一因子。本文的计算直接调用 NumPy 的线性方程求解器，不依赖 scikit-learn 训练模型；引用软件论文用于说明实现语境。

与稀疏惩罚相比，二次惩罚通常不把系数精确压为零。因此，岭回归更适合控制相关变量的共同波动，而不能直接替代变量选择。本文只研究预测误差，不把系数绝对值解释为因果效应。

= 方法 <sec-method>
== 问题定义
设训练集包含 $n$ 个样本，每个样本具有 $p$ 个特征。记标准化后的设计矩阵为 $X in RR^(n times p)$，中心化响应为 $y in RR^n$，系数向量为 $beta in RR^p$。采用线性生成模型
$ y = X beta^star + epsilon, quad epsilon ~ cal(N)(0, sigma^2 I_n). $ <eq-model>
此处的高斯假设用于解释条件偏差方差，并非求解目标函数所必需。截距由训练响应的均值单独恢复，不参与惩罚。

本文将岭回归定义为
$ J_lambda (beta) = 1/n norm(y-X beta)_2^2 + lambda norm(beta)_2^2. $ <eq-objective>
其中 $lambda >= 0$ 控制收缩强度。@eq-objective 中的 $1/n$ 必须在推导和实现之间保持一致，否则同名参数无法直接比较。

== 闭式解与数值实现
对 @eq-objective 求导并令梯度为零，可得
$ (X^T X+n lambda I_p) hat(beta)_lambda = X^T y. $ <eq-normal>
当 $lambda > 0$ 时，左侧矩阵正定，解唯一。对应的闭式表达式为
$ hat(beta)_lambda = (X^T X+n lambda I_p)^(-1) X^T y. $ <eq-solution>
本文实现求解 @eq-normal，而不显式形成 @eq-solution 中的逆矩阵。对 $lambda=0$，需要额外保证训练设计矩阵满列秩。若出现秩亏，应改用 QR 或 SVD 求解最小二乘问题，而非直接沿用本实验的求解分支。

== 谱收缩解释
设薄奇异值分解为 $X=U D V^T$，非零奇异值为 $d_j$。在满列秩的条件下，岭估计可写成
$ hat(beta)_lambda = V op("diag")(d_j/(d_j^2+n lambda)) U^T y. $ <eq-spectral>
与最小二乘的 $1/d_j$ 相比，@eq-spectral 抑制小奇异值方向的放大效应。训练预测在各主方向上的收缩因子为 $d_j^2/(d_j^2+n lambda)$，取值介于零与一之间。相关特征使某些方向上的信息不足，这些方向因而受到更强收缩。

令 $A=X^T X+n lambda I_p$。在固定 $X$ 的条件下，假设 @eq-model 成立，估计量的偏差和协方差分别为
$ "Bias"(hat(beta)_lambda) = -n lambda A^(-1) beta^star, $ <eq-bias>
$ "Cov"(hat(beta)_lambda) = sigma^2 A^(-1) X^T X A^(-1). $ <eq-cov>
@eq-bias 随收缩引入系统偏差，@eq-cov 则显示方差能够下降。二者共同决定风险，不能仅凭其中一个量判断预测效果。

== 验证集选择与误差指标
对候选集合 $Lambda$ 中的每个参数，仅使用训练集拟合，再按验证误差选择
$ hat(lambda) = arg min_(lambda in Lambda) 1/m sum_(i=1)^m (y_i - hat(y)_(i,lambda))^2. $ <eq-select>
选择结束后直接评估对应训练模型，不把验证集并入训练集重新拟合。该约定便于把三种方法保持在相同训练样本量下比较。测试指标为独立测试集上的均方误差
$ "MSE" = 1/q sum_(i=1)^q (y_i-hat(y)_i)^2. $ <eq-mse>
验证集和测试集承担不同职责：@eq-select 决定参数，@eq-mse 估计所选过程的样本外表现。

= 实验设置 <sec-experiment>
== 数据生成
全部数据由脚本 `experiment.py` 生成。每个随机种子独立产生 2 120 个样本，按生成顺序切分为训练集 60 个、验证集 60 个和测试集 2 000 个。特征服从零均值高斯分布，其协方差满足
$ Sigma_(j k) = rho^(abs(j-k)), quad rho=0.9. $ <eq-correlation>
原始特征维度为 40，前五个真实系数依次为 2、−1.5、1、−0.5、0.5，其余为零。独立噪声标准差为 1。真实系数作用于生成时的原始特征，训练阶段再进行标准化。训练响应中心化后拟合，预测时加回训练响应均值。

每次运行只用训练集估计各列均值和总体标准差，再将同一变换应用到验证集和测试集。该流程避免预处理阶段的数据泄漏。20 次运行使用 NumPy `default_rng`，种子取 0 至 19；同一运行内，各候选参数共享完全相同的数据。

== 比较方法与参数
最小二乘对应 $lambda=0$。固定岭回归使用 $lambda=1$，用于展示一个预先设定参数的行为。验证集方法从集合 $Lambda={0,0.001,0.01,0.1,1,10,100}$ 中选择参数。各方法均以 60 个训练样本完成拟合。

#figure(
  table(columns: (1.35fr, 1fr), align: (left, center), inset: 5pt, stroke: none,
    table.hline(stroke: 1pt),
    table.header([*配置项*], [*取值*]),
    table.hline(stroke: 0.5pt),
    [特征数], [40],
    [训练／验证样本], [60／60],
    [独立测试样本], [2 000],
    [相关系数／噪声标准差], [0.9／1.0],
    [重复次数], [20],
    table.hline(stroke: 1pt),
  ),
  caption: [合成实验配置],
) <tab-config>

@tab-config 汇总固定设置。本文报告跨种子的测试误差均值和样本标准差；标准差描述不同采样结果的波动，不是均值的置信区间。本文未进行显著性检验，也不声称结果覆盖其他维度、样本规模或噪声分布。

= 结果与分析 <sec-results>
#let r = json("results.json")
#let fmt(x) = str(calc.round(x, digits: 3))
#figure(
  table(columns: (1.2fr, 1fr, 1fr), inset: 5pt, align: (left, center, center), stroke: none,
    table.hline(stroke: 1pt),
    table.header([*方法*], [*训练 MSE*], [*测试 MSE*]),
    table.hline(stroke: 0.5pt),
    [最小二乘], [#fmt(r.train_mean.at(0))], [#fmt(r.test_mean.at(0)) ± #fmt(r.test_sd.at(0))],
    [固定岭回归], [#fmt(r.train_mean.at(1))], [#fmt(r.test_mean.at(1)) ± #fmt(r.test_sd.at(1))],
    [验证集选择], [#fmt(r.train_mean.at(2))], [#fmt(r.test_mean.at(2)) ± #fmt(r.test_sd.at(2))],
    table.hline(stroke: 1pt),
  ),
  caption: [20 次独立运行的误差比较。训练列为均值，测试列为均值 ± 样本标准差],
) <tab-results>

@tab-results 表明，最小二乘的训练拟合更充分，但在本设定下产生了更大的平均测试误差。验证集选择的平均测试 MSE 为 #fmt(r.test_mean.at(2))，最小二乘为 #fmt(r.test_mean.at(0))。这种差异与 @eq-spectral 的解释一致：收缩减少了低信息方向上的噪声放大，同时保留了一部分有效信号。

固定 $lambda=1$ 与验证集选择并不等价。固定参数无需额外选择，但不能适应每次采样得到的谱结构；验证集可以调整强度，却也会受到仅有 60 个验证样本的限制。因此，某个种子中选出的参数未必拥有最低测试误差，本文也没有利用测试集事后修正选择。

#figure(image("risk-curve.png", width: 100%),
  caption: [候选正则化强度与平均测试 MSE。横轴为正参数的对数尺度，最小二乘以水平虚线表示。该图仅作事后解释，不参与参数选择],
) <fig-risk>

@fig-risk 展示完整候选集合的风险趋势。非常弱的惩罚接近最小二乘，而非常强的惩罚会使预测逐渐接近训练响应均值。曲线并非单调下降，这说明“增加正则化”本身不是优化准则；应选择与数据规模及信噪比相适应的强度。

= 讨论与局限 <sec-discussion>
首先，相关高斯特征和稀疏真实系数只是一个受控环境。真实数据可能存在异方差、异常值、非线性结构或分布漂移，本文结果不能直接外推。若预测关系本身不适合线性模型，改善系数稳定性仍可能无法解决主要误差来源。

其次，训练集和验证集较小，单次划分的选择噪声较大。增加重复次数可以更稳定地估计本实验流程的平均表现，但无法消除划分机制本身的局限。后续可采用嵌套交叉验证比较完整选择过程，并预先固定评价方案。

再次，训练特征经过中心化和缩放，因此 @eq-bias 与 @eq-cov 应理解为给定处理后的设计矩阵、相应真实系数和中心化模型时的条件表达式。实际测试预测还包含截距估计与新样本噪声。不能把系数协方差的迹直接当成本文的测试 MSE。

最后，数值稳定性和统计稳定性需要分别检查。即使正则化后的线性系统易于求解，模型也可能因分布不匹配而失效。复现实验应记录参数约定、软件版本与数据生成规则，而不只报告一个误差数字。

= 结论 <sec-conclusion>
本文通过解析推导与重复合成实验，展示了岭回归在相关特征、小样本设定下的收缩作用。实验支持以下有限结论：适度正则化能在该数据生成过程中降低平均测试误差，过强惩罚则损失有效信号；独立验证集能够选择强度，但其效果仍受到样本量和候选集合的影响。

对于实际建模，关键步骤是统一目标函数的归一化约定，仅在训练数据上拟合预处理参数，并把超参数选择与最终评价分开。本文源码中的公式编号、章节编号、图表编号和文献引用均由 Typst 自动生成，可作为包含数学结构的双栏论文起点。

#heading(numbering: none)[数据与代码可用性]
全部样本均为程序合成。`experiment.py` 生成逐种子测试误差和汇总文件 `results.json`；表格从该文件读取，避免手工抄写。随机数生成及线性代数库的实现差异可能带来末位数值变化。本文是可运行的教学性论文示例，不对应已发表研究或真实机构背书。

#heading(numbering: none)[利益冲突与致谢]
本示例无外部资助和利益冲突。感谢经典正则化文献与开源数值计算工具提供的方法基础。

#context if target() == "paged" { colbreak() }
#bibliography("references.bib", title: [参考文献], style: "ieee")

#heading(numbering: none)[附录 A 复现步骤]
在安装 Python 和 uv 后，运行 `uv run --with numpy experiment.py`，再运行 `typst compile paper.typ paper.pdf`。本文未使用外部 Typst 模板或在线包，编译只需同目录的源文件、参考文献、结果文件及曲线图片。

公式交叉引用示例为 @eq-objective、@eq-solution 与 @eq-select；图表引用示例为 @tab-results 与 @fig-risk。修改标签对应的内容后重新编译，引用编号会随正文自动更新。
