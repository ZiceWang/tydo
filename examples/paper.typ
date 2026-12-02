// Compile: typst compile paper.typ paper.pdf
// Semantic bridge: typst compile --features html paper.typ paper.html
#set document(title: "Bias and Generalization of Ridge Regression", author: "Example Author", date: none)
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

#set page(paper: "a4", margin: (x: 18mm, top: 18mm, bottom: 18mm), numbering: "1", number-align: center)
#set columns(gutter: 7mm)

#let title-block = [
  #text(size: 17pt, weight: "bold")[Bias and Generalization of Ridge Regression]

  #text(size: 11pt)[Correlated Features and Small Training Sets]

  Example Author\
  Computational Methods Group
]
#context if target() == "paged" { align(center, title-block) } else { title-block }

#block(inset: (y: 6pt))[
  *Abstract.* Least squares can be sensitive to sampling noise when predictors are highly correlated and the training set is small. We derive the closed-form ridge solution, its spectral shrinkage, and its conditional bias and variance. A synthetic experiment compares least squares, ridge with a fixed penalty, and ridge tuned on a validation set. The experiment uses 40 correlated predictors, 60 training samples, and 20 random seeds. Moderate shrinkage reduces mean test error in this setting, while stronger penalties cause underfitting. We describe the preprocessing, data split, numerical solver, and limits of the comparison.

  *Keywords.* Ridge regression, multicollinearity, bias and variance, validation sets, reproducibility
]

#show: body => context if target() == "paged" { columns(2, body) } else { body }

= Introduction <sec-intro>
Linear models are an interpretable and inexpensive baseline for regression. Nearly dependent columns in the design matrix can let the model fit noise with large coefficients of opposite signs. Small changes to the training sample can then lead to large changes in the estimated coefficients.

Ridge regression addresses this instability with a quadratic penalty on the coefficients @hoerl1970. The penalty trades bias for lower variance. A singular value decomposition explains which directions shrink, and a separate validation set helps choose the strength.

We use one normalization of the classical ridge objective throughout and derive its analytical solution. We then use synthetic data to examine how test error varies with the penalty. A held-out test set measures performance after tuning. @sec-method describes the method, @sec-experiment gives the experimental setup, @sec-results presents the results, and @sec-discussion covers the limitations.

= Related Work <sec-related>
Ridge regression adds a diagonal term to the ordinary least-squares normal equations. The original work linked this adjustment to unstable estimates with nonorthogonal predictors @hoerl1970. Standard texts discuss ridge in terms of shrinkage, model complexity, and the relationship between training fit and predictive risk @hastie2009.

General-purpose machine learning libraries provide regularized linear models and preprocessing routines @pedregosa2011. Check how each implementation normalizes the objective. Switching from mean squared residuals to a sum of squared residuals changes the penalty parameter by a factor of the training set size. This experiment fits the models directly with NumPy's linear solver.

A quadratic penalty generally gives nonzero coefficients. It helps stabilize estimates for correlated predictors, while variable selection requires a separate method. We assess the resulting predictions by their error on held-out data.

= Method <sec-method>
== Problem Setup
Let the training set contain $n$ examples with $p$ features each. Write the standardized design matrix as $X in RR^(n times p)$, the centered response as $y in RR^n$, and the coefficients as $beta in RR^p$. The linear model is
$ y = X beta^star + epsilon, quad epsilon ~ cal(N)(0, sigma^2 I_n). $ <eq-model>
The Gaussian assumption serves the conditional bias and variance analysis. The optimization itself can be solved without this assumption. The training response mean supplies the intercept, which is unpenalized.

The ridge objective is
$ J_lambda (beta) = 1/n norm(y-X beta)_2^2 + lambda norm(beta)_2^2. $ <eq-objective>
The parameter $lambda >= 0$ controls shrinkage. We use the same $1/n$ factor in @eq-objective and in the implementation so that the penalty values are comparable.

== Closed-Form Solution and Numerical Implementation
Setting the gradient of @eq-objective to zero gives
$ (X^T X+n lambda I_p) hat(beta)_lambda = X^T y. $ <eq-normal>
When $lambda > 0$, the matrix on the left is positive definite and the solution is unique. The closed form is
$ hat(beta)_lambda = (X^T X+n lambda I_p)^(-1) X^T y. $ <eq-solution>
The implementation solves @eq-normal directly. Forming the inverse in @eq-solution is unnecessary. With $lambda=0$, this approach requires full column rank. Use QR or SVD to solve the least-squares problem if the design is rank deficient.

== Spectral Shrinkage
Let the thin singular value decomposition be $X=U D V^T$, with nonzero singular values $d_j$. Under full column rank, the ridge estimate is
$ hat(beta)_lambda = V op("diag")(d_j/(d_j^2+n lambda)) U^T y. $ <eq-spectral>
Least squares scales each direction by $1/d_j$. The ridge factor in @eq-spectral reduces the amplification associated with small singular values. The shrinkage factor for the training predictions is $d_j^2/(d_j^2+n lambda)$, which lies between zero and one. Directions with less information receive stronger shrinkage.

Let $A=X^T X+n lambda I_p$. Under @eq-model, conditional on $X$, the bias and covariance of the estimator are
$ "Bias"(hat(beta)_lambda) = -n lambda A^(-1) beta^star, $ <eq-bias>
$ "Cov"(hat(beta)_lambda) = sigma^2 A^(-1) X^T X A^(-1). $ <eq-cov>
@eq-bias shows the systematic bias induced by shrinkage. @eq-cov shows how variance can fall. Predictive risk depends on both.

== Validation and Error Metrics
For each penalty in the candidate set $Lambda$, fit the model on the training set and use validation error to select the penalty.
$ hat(lambda) = arg min_(lambda in Lambda) 1/m sum_(i=1)^m (y_i - hat(y)_(i,lambda))^2. $ <eq-select>
We evaluate the selected training fit directly, so all three methods use the same training sample size. Test performance is the mean squared error on the independent test set.
$ "MSE" = 1/q sum_(i=1)^q (y_i-hat(y)_i)^2. $ <eq-mse>
@eq-select chooses the penalty on the validation set. @eq-mse estimates out-of-sample performance after selection.

= Experimental Setup <sec-experiment>
== Data Generation
Each seed generates 2,120 independent samples, split in generation order into 60 training, 60 validation, and 2,000 test samples. The predictors have a zero-mean Gaussian distribution with covariance
$ Sigma_(j k) = rho^(abs(j-k)), quad rho=0.9. $ <eq-correlation>
The design has 40 predictors. The first five true coefficients are 2, −1.5, 1, −0.5, and 0.5, and all others are zero. Independent noise has a standard deviation of 1. The response is generated from the raw features before they are standardized. We fit the centered training response and add its mean back to predictions.

In each run, the training data supply the column means and population standard deviations. We apply this same transformation to the validation and test sets. The 20 runs use NumPy's `default_rng` with seeds 0 through 19. All candidate penalties share the same data within a run.

== Methods and Penalties
Least squares corresponds to $lambda=0$. The fixed ridge method uses $lambda=1$. The tuned ridge method selects its penalty from $Lambda={0,0.001,0.01,0.1,1,10,100}$ using validation error. Each method fits the model on 60 training samples.

#figure(
  table(columns: (1.35fr, 1fr), align: (left, center), inset: 5pt, stroke: none,
    table.hline(stroke: 1pt),
    table.header([*Setting*], [*Value*]),
    table.hline(stroke: 0.5pt),
    [Features], [40],
    [Train / validation size], [60 / 60],
    [Test size], [2,000],
    [Correlation / noise SD], [0.9 / 1.0],
    [Runs], [20],
    table.hline(stroke: 1pt),
  ),
  caption: [Synthetic experiment settings],
) <tab-config>

@tab-config summarizes the fixed settings. We report the mean and sample standard deviation of test error across seeds. The standard deviation measures variation across samples. The comparison is descriptive and applies to the dimensions, sample sizes, and noise distribution tested here.

= Results <sec-results>
#let r = json("results.json")
#let fmt(x) = str(calc.round(x, digits: 3))
#figure(
  table(columns: (1.2fr, 1fr, 1fr), inset: 5pt, align: (left, center, center), stroke: none,
    table.hline(stroke: 1pt),
    table.header([*Method*], [*Train MSE*], [*Test MSE*]),
    table.hline(stroke: 0.5pt),
    [Least squares], [#fmt(r.train_mean.at(0))], [#fmt(r.test_mean.at(0)) ± #fmt(r.test_sd.at(0))],
    [Fixed ridge], [#fmt(r.train_mean.at(1))], [#fmt(r.test_mean.at(1)) ± #fmt(r.test_sd.at(1))],
    [Tuned ridge], [#fmt(r.train_mean.at(2))], [#fmt(r.test_mean.at(2)) ± #fmt(r.test_sd.at(2))],
    table.hline(stroke: 1pt),
  ),
  caption: [Errors over 20 independent runs. Train MSE is the mean and test MSE is the mean ± sample standard deviation.],
) <tab-results>

In @tab-results, least squares has the lowest training error and the highest mean test error. Mean test MSE is #fmt(r.test_mean.at(2)) for tuned ridge and #fmt(r.test_mean.at(0)) for least squares. This pattern is consistent with @eq-spectral, where shrinkage reduces noise amplification along directions with little information while preserving some signal.

The fixed penalty $lambda=1$ stays the same across samples. Validation tuning adapts to each sample, and its choice is subject to noise from the 60 validation points. The penalty chosen for a given seed may therefore differ from the one that would minimize test error. The analysis keeps the original validation choices.

#figure(image("risk-curve.png", width: 100%),
  caption: [Mean test MSE across penalties. Positive penalties appear on a logarithmic scale, with least squares shown by the dashed line. The plot summarizes the results after tuning.],
) <fig-risk>

@fig-risk shows the error curve across the candidate set. A weak penalty approaches the least-squares fit. A very strong penalty pulls predictions toward the training response mean. Error rises again at larger penalties, so the appropriate strength depends on the data size and signal-to-noise ratio.

= Discussion and Limitations <sec-discussion>
Correlated Gaussian predictors and sparse true coefficients provide a controlled setting. Real data can have heteroskedasticity, outliers, nonlinear structure, or distribution shifts. If the prediction relationship is poorly described by a linear model, more stable coefficients may do little to reduce its main errors.

Small training and validation sets make a single split noisy. More repetitions can estimate the average performance of this procedure more precisely. A follow-up comparison could use nested cross-validation with a prespecified evaluation protocol.

The training features are centered and scaled. @eq-bias and @eq-cov are therefore conditional expressions for the transformed design, the corresponding true coefficients, and the centered model. Test predictions also reflect estimation of the intercept and noise in new samples.

Assess numerical and statistical stability separately. A well-conditioned system can still yield poor predictions when the data distribution changes. Reproducing the experiment requires the penalty convention, software versions, and data-generation procedure as well as the reported error.

= Conclusion <sec-conclusion>
The derivation and repeated synthetic runs illustrate ridge shrinkage with correlated predictors and a small sample. Moderate penalties lower mean test error for this data-generating process. Large penalties lose useful signal. A separate validation set can choose a penalty, with results that depend on the sample size and candidate set.

Use a consistent normalization of the objective, estimate preprocessing parameters from the training set, and reserve independent data for final evaluation. Typst generates the equation, section, figure, and table numbers and the citations in this two-column example.

#heading(numbering: none)[Data and Code Availability]
All samples are synthetic. The tables read the checked-in summary in `results.json`. The repository includes the summary and plot used to compile this example. Reimplementations of the experiment may differ in the last digits because of random number and linear algebra libraries. This paper is a teaching example.

#heading(numbering: none)[Conflicts of Interest and Acknowledgments]
This example had no external funding or conflicts of interest. It draws on classical work on regularization and open-source numerical software.

#context if target() == "paged" { colbreak() }
#bibliography("references.bib", title: [References], style: "ieee")

#heading(numbering: none)[Appendix A. Building the Example]
From the directory containing this example, run `typst compile paper.typ paper.pdf`. The source uses the bibliography, results file, and plot in the same directory. Typst can compile it with these local files.

@eq-objective, @eq-solution, and @eq-select are equation references. @tab-results and @fig-risk refer to a table and a figure. When you change the source and build it again, Typst updates the reference numbers.
