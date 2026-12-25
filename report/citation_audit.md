# Citation audit

Every source cited in the report, what was read of it, and what it is used for. The sources were opened between 21 and 25 December 2026. "Supports" is a paraphrase of what the source says at the place given, not a quotation.

86 sources: 14 full text, 50 relevant sections, 17 working paper version, 1 abstract only, 4 secondary sources only.

- **Full text**: read from start to finish.
- **Relevant sections**: the sections named were read in the published or arXiv version.
- **Working paper version**: the published article was not opened. Numbers of theorems and pages are those of the version named.
- **Abstract only**: the report claims no more than the abstract says.
- **Secondary sources only**: the original was not opened. The formula or result was read in the later sources named and, where possible, derived or computed again.

## Behind a paywall

These should be fetched through a library, to replace an abstract, a working paper or a secondary source:

- Most useful: `armitage1969repeated`, `harvey1997testing`, `holm1979simple`, `kish1965survey`, `koenker1978regression`.
- To compare with the version that was read: `barber2023conformal`, `claeskens2016forecast`, `diebold1995comparing`, `diebold2015comparing`, `giacomini2006tests`, `kath2021conformal`, `nowotarski2018recent`, `sensfuss2008merit`, `tangeras2018real`, `timmermann2006forecast`, `uniejewski2018variance`, `ziel2018dayahead`.
- Free on the publisher's site, but closed to automated downloads: `weron2014electricity`, `nosek2018preregistration`, `bailey2014pseudo`.

## Sources

### `acer2026decision`

- Link: <https://www.acer.europa.eu/sites/default/files/documents/Individual%20Decisions_annex/ACER-Decision-02-2026-AnnexI.pdf>
- Read: relevant sections. Decision 02/2026 and Annex I (the methodology, 8 pp.), articles 1 to 5. Annex I of ACER Decision 01/2023 was opened for comparison.
- Used in `05-data.tex`: The upper one is 4000, according to the notices published up to 23 December 2026, and moves in steps of 500 [acer2026decision].
- Supports: The reference limits for the day-ahead auction are +4000 and -500 EUR/MWh. (Annex I, Art. 3, p. 5)
- Supports: The maximum rises by 500 EUR/MWh when the price in at least one zone exceeds 70 percent of the maximum in at least two market time units on at least two different days within 30 rolling days. (Annex I, Art. 4(1), p. 5)
- Supports: The minimum falls by 100 EUR/MWh when the price in at least one zone goes below 70 percent of the minimum under the same counting rule. (Annex I, Art. 4(2)(a), p. 6)

### `akaike1974new`

- Link: <https://doi.org/10.1109/TAC.1974.1100705>
- Read: relevant sections. Published version, in a scan on a university course page. This entry linked to the scan until 25 December 2026; the link was replaced because it is not clear that the scan may be shared. Read the abstract, sections IV-V and the start of VI.
- Used in `04-theory.tex`: LEAR uses Akaike's criterion [akaike1974new].
- Supports: AIC(theta_hat) = (-2) log(maximum likelihood) + 2k, k = number of independently adjusted parameters. (abstract p. 716; section V, p. 719)

### `alghumayjan2026fewshot`

- Link: <https://arxiv.org/abs/2602.16735>
- Read: full text. arXiv 2602.16735v1 (17 February 2026).
- Used in `03-related-work.tex`: [alghumayjan2026fewshot] asked GPT-4.1 whether the next day in Texas would bring price spikes. On past data, with nine such days in the test year, they found it comparable to two trained models.
- Supports: GPT-4.1 gets a text with the day's features and a few similar past days, and answers yes or no with a confidence. ERCOT, real-time prices, 2021 to 2023 for training and 2024 for testing. (sections II and III.A)
- Supports: The authors call the results comparable to SVM and XGBoost. Nine spike days in the test year (true positives plus false negatives); with the thresholds that suit each model best, F1 is 33 for XGBoost, 35 for SVM and 31 for GPT-4.1. (section III.C, table II)
- Note: The thresholds were chosen on the test year, and the paper does not discuss whether GPT-4.1 had read about 2024. It is a yes or no question, not a price forecast.

### `anthropic2026sonnet`

- Link: <https://platform.claude.com/docs/en/models/sonnet-5-5/overview>
- Read: full text. Page read in full on 2026-12-23.
- Used in `04-theory.tex`: According to its provider, the model used here was trained on data up to June 2026 and released on 28 September 2026 [anthropic2026sonnet].
- Used in `07-models.tex`: claude_v1 is Claude Sonnet 5.5, a commercial language model from Anthropic, called once per day through its programming interface [anthropic2026sonnet].
- Supports: Model id claude-sonnet-5-5, released 28 September 2026. Status on the access date: active (legacy), with Sonnet 5.6 as the current Sonnet. (overview)
- Supports: Reliable knowledge cutoff and training data cutoff are both June 2026. (overview, model details)
- Supports: Retirement not sooner than 28 September 2027. (overview)

### `armitage1969repeated`

- Link: <https://lakens.github.io/statistical_inferences/10-sequential.html>
- Read: secondary sources only. The 1969 article was not opened. Its numbers were read in Lakens (online textbook, section 10.1) and in Ludbrook (2003, Table 2, open access), and recomputed.
- Used in `04-theory.tex`: With five equally spaced looks a two-sided 5% test on normally distributed data finds a difference that does not exist in \ExLooksFive{} of cases [armitage1969repeated].
- Supports: Testing a true null at 5% at each of 5 equally spaced looks gives a false-positive probability of 0.142; 0.374 at 100 looks, 0.530 at 1000 looks. (Lakens, section 10.1, citing Armitage et al. (1969))
- Supports: Independent check by numerical integration for a normal mean with known variance, two-sided 5%: 0.050, 0.083, 0.107, 0.126, 0.142 for 1 to 5 equally spaced looks and 0.193 for 10. (own computation (theory only, no project data))

### `bailey2014pseudo`

- Link: <https://www.davidhbailey.com/dhbpapers/backtest-pseudo.pdf>
- Read: working paper version. Author's version of 1 April 2014: abstract, sections 1 to 4 and 6 (first part). The AMS page blocked automated access.
- Used in `01-introduction.tex`: [bailey2014pseudo] show for trading strategies how few attempts are needed before the best backtest looks good by luck, and point out that a reader cannot judge a backtest without knowing how many attempts there were.
- Supports: A backtest that does not say how many configurations were tried cannot be judged for overfitting. (section 3)
- Supports: High backtest performance is easy to reach by trying a fairly small number of configurations; the more are tried, the likelier the backtest is overfit. (abstract; section 2)
- Supports: With N independent configurations and no real skill, the best in-sample Sharpe ratio grows with N, bounded by sqrt(2 ln N) for one year of data; N = 10 already gives about 1.57. (section 2, proposition 2.1)

### `barber2023conformal`

- Link: <https://arxiv.org/abs/2202.13415>
- Read: working paper version. arXiv 2202.13415v5 (17 March 2023), sections 1, 4 and 5.2. Theorem numbers are those of the arXiv version.
- Used in `04-theory.tex`: How far it can fall is bounded by how much the joint distribution of the scores changes when a past score and the new one change places [barber2023conformal], and for prices that is unknown.
- Supports: Theorem 2: with fixed weights, coverage is at least 1-alpha minus the weighted sum of total-variation distances between the residual vector and the same vector with point i and the test point swapped. No assumption on the joint distribution. (section 4, theorem 2)
- Supports: With equal weights the theorem bounds the loss of ordinary (split) conformal prediction when exchangeability fails. (section 4, discussion of theorem 2)

### `bi2025nswepnews`

- Link: <https://arxiv.org/abs/2506.11050>
- Read: relevant sections. arXiv 2506.11050v1 (22 May 2025): abstract, sections 1 to 5, tables 2 to 4, start of appendix A.
- Used in `03-related-work.tex`: [bi2025nswepnews] did test two general chat models, ChatGPT-4o and Gemini 1.5 Pro, on past prices in New South Wales, and report that the answers were often faulty: ChatGPT-4o tended to repeat prices it had been given, and Gemini often broke the required format when asked to reason step by step.
- Supports: Half-hourly prices in New South Wales with news and temperature, 2015 to 2024. The models are asked for the 48 prices of the next day with four kinds of prompt. (abstract; section 3)
- Supports: The abstract speaks of frequent hallucinations, such as fabricated and malformed price sequences. What is counted is narrower. ChatGPT-4o copied at least ten of the 48 input prices in 47% to 96% of the answers, depending on the prompt, and broke the format in at most 1.2%. Gemini 1.5 Pro broke the format in 36% (without examples) and 45% (with examples) of the answers with step-by-step reasoning, and in at most 1.1% without it. (section 4, tables 3 and 4)
- Note: The text and table 2 contradict each other on which model is better, so the report does not cite a ranking.

### `chernozhukov2010quantile`

- Link: <https://arxiv.org/abs/0704.3649>
- Read: relevant sections. arXiv v3. Read sections 1 and 2.
- Used in `04-theory.tex`: [chernozhukov2010quantile] prove a related result for whole quantile curves.
- Supports: PROPOSITION 4: for every x, sample size and estimator, ||Q* - Q0||_p <= ||Q - Q0||_p for all p in [1, infinity], where Q0 is the true (increasing) quantile curve; strict for 1 < p < infinity if the estimated curve is strictly decreasing where Q0 is strictly increasing (sets of positive measure). (Proposition 4, section 2.4 (arXiv v3))

### `claeskens2016forecast`

- Link: <https://papers.tinbergen.nl/14127.pdf>
- Read: working paper version. Tinbergen Institute Discussion Paper 14-127/III, September 2014. Read abstract and sections 1-2.
- Used in `04-theory.tex`: It can cost more than the optimal weights gain, which is one explanation of why plain averages are hard to beat in practice [claeskens2016forecast].
- Supports: When weights are estimated they are random: the combination of unbiased forecasts is then in general biased, E(y_c) = mu + cov(w, y1 - y2), and in the normal case its variance gets extra non-negative terms var(w) var(y1 - y2) + cov(w, y1 - y2)^2. (eqs (3)-(4), section 1)
- Supports: Hence there is no guarantee that estimated 'optimal' weights beat equal weights, or even the single forecasts. (abstract; section 1, Fig. 2)

### `commission2010swedish`

- Link: <https://ec.europa.eu/competition/antitrust/cases/dec_docs/39351/39351_1223_4.pdf>
- Read: relevant sections. Public version of the decision: recitals 1 to 49, 69, 92 to 99, Table 1, Figure 2 and the operative part.
- Used in `02-market.tex`: It was divided after a case at the European Commission, which concerned exports that were cut when lines inside the country were full [commission2010swedish].
- Supports: Svenska kraftnat committed to divide Sweden into two or more bidding zones and to manage congestion without limiting interconnector capacity, with an exception for the West Coast Corridor until a new line was built. (recitals 47-48)
- Supports: The Commission's preliminary view was that Svenska kraftnat may have abused a dominant position by reducing export capacity to relieve congestion inside Sweden, which treats domestic and export users differently. (recitals 27 and 42-44)

### `commission2015regulation`

- Link: <http://publications.europa.eu/resource/celex/02015R1222-20210315>
- Read: relevant sections. Consolidated text 02015R1222-20210315 from the Publications Office (CELLAR), articles 2, 20, 38 to 43 and 46 to 48; the original 32015R1222 was opened to check the OJ reference. eur-lex.europa.eu itself did not load, so the ELI address in the BibTeX entry was not opened.
- Used in `02-market.tex`: The deadline is noon in Central European time, which is also Swedish time, all year round [commission2015regulation].
- Supports: Gate closure of the day-ahead market is noon market time on the day before delivery. (Art. 47(2))
- Supports: 'Market time' is defined as CET or CEST, whichever is in effect, so the deadline follows the Swedish clock all year. (Art. 2 (definition of market time))

### `cramer2022evaluation`

- Link: <https://pmc.ncbi.nlm.nih.gov/articles/PMC9169655/>
- Read: full text. Published text through Europe PMC (main text and methods; not the SI appendix).
- Used in `01-introduction.tex`: During the pandemic, dozens of models submitted weekly forecasts of deaths in the United States to a public repository, and the 28 that had taken part often enough, a simple baseline among them, were compared [cramer2022evaluation].
- Used in `03-related-work.tex`: In the pandemic forecasts mentioned in Section \ref{ch:introduction}, the plain combination of all models was seldom the best on a given occasion but the most dependable over time [cramer2022evaluation].
- Supports: Forecasts were collected in real time in a public repository from April 2020 and scored later. 28 models met the fixed eligibility rule (at least 60% of the weeks), the baseline and the ensemble among them; more models had submitted. (introduction; methods, eligibility)
- Supports: The ensemble was rarely the single best model for a given forecast but the most consistent one. (results, fig. 2)

### `diebold1995comparing`

- Link: <https://www.minneapolisfed.org/research/DP/DP52.pdf>
- Read: working paper version. 1991 working paper 'Comparing Predictive Accuracy I: An Asymptotic Test' (Federal Reserve Bank of Minneapolis Discussion Paper 52). Read pp. 1-13, which contain the test. The 1995 article could not be opened.
- Used in `04-theory.tex`: The test is due to [diebold1995comparing].
- Supports: Null of equal accuracy: E[g(e1_t)] = E[g(e2_t)], i.e. the loss differential d_t = g(e1_t) - g(e2_t) has mean zero. The loss g need not be quadratic or symmetric; errors may be non-Gaussian, biased, serially and contemporaneously correlated. (section 3, pp. 9-10 (1991 WP))
- Supports: Statistic: DM = d_bar / sqrt(2 pi f_d(0) / T), with 2 pi f_d(0) = sum over all lags of the autocovariances of d_t; asymptotically N(0,1) under the null. (section 3, pp. 10-11 (1991 WP))

### `diebold2015comparing`

- Link: <https://economics.sas.upenn.edu/sites/default/files/filevault/12-035.pdf>
- Read: working paper version. PIER Working Paper 12-035, September 2012. Read sections 1-3.
- Used in `04-theory.tex`: Both models may have large errors in winter, and the difference can still have a constant mean [diebold2015comparing].
- Supports: Assumption DM: the loss differential has constant mean, autocovariances that depend only on the lag, and finite variance. Under it DM = d_bar/se(d_bar) -> N(0,1) if the mean is zero. (eqs (1)-(2), section 2 (2012 WP))
- Supports: The assumption is on the loss DIFFERENTIAL, not on the losses or the series; common nonstationarity can cancel. It can and should be checked with plots, autocorrelations and tests for breaks. (section 2.2 (2012 WP))

### `ecmwf2026dissemination`

- Link: <https://confluence.ecmwf.int/display/DAC/Dissemination+schedule>
- Read: relevant sections. The IFS tables for the control forecast (stream oper) and the ensemble.
- Used in `05-data.tex`: According to ECMWF's schedule, the parts of the 00 UTC run that concern the next day are sent out shortly before 06 UTC and the following hours by 06:12 [ecmwf2026dissemination], and Open-Meteo needs some time after that.
- Supports: 00 UTC run, control forecast (the former HRES): steps 0-90 h are sent between 05:45 and 06:12 UTC, steps 93-144 h until 06:27 and steps 150-360 h until 07:34. (table 'IFS Medium-range Control Forecast')

### `efron2004least`

- Link: <https://arxiv.org/abs/math/0406456>
- Read: relevant sections. arXiv v2 (reprint of the published article). Read sections 1-4 and 7; not the discussion contributions.
- Used in `04-theory.tex`: A small modification of least angle regression computes the whole path at a cost of the same order as one least-squares fit when there are more observations than inputs [efron2004least].
- Supports: With the lasso modification (a variable is dropped when its coefficient crosses zero), and assuming one variable enters or leaves at a time, the LARS algorithm produces all lasso solutions. (Theorem 1, section 3.1)
- Supports: The full path costs of the same order as one least-squares fit, O(m^3 + n m^2) for m covariates and n observations. (section 7)

### `ei2025sveriges`

- Link: <https://ei.se/download/18.3f4d315019a0f5489b07296/1761916461843/Sveriges-el-och-naturgasmarknad-2024-Ei-R2025-12.pdf>
- Read: relevant sections. Pages 7, 13-14, 37-46 and 53.
- Used in `02-market.tex`: The Swedish regulator links the growing number of negative hours to more wind and solar power, and to thermal plants that bid below zero to avoid the cost of stopping and starting [ei2025sveriges].
- Supports: The regulator names more wind and solar power as a possible explanation of the negative prices, and thermal plants that keep running to avoid the cost of stopping and starting as a further one. (p. 45)

### `ei2026sveriges`

- Link: <https://ei.se/download/18.52b1391b1a1a19d6c1e214d/1793797500821/Sveriges-el-och-naturgasmarknad-2025-Ei-R2026-13.pdf>
- Read: relevant sections. Summary, sections on bidding zones (pp. 12-13), the day-ahead market (pp. 35-37), prices (pp. 41-51) and Tables 5 and 6.
- Used in `02-market.tex`: In 2025 there were four different prices about 94% of the time, although in just over half of those periods at least two zones were less than one EUR/MWh{} apart [ei2026sveriges].
- Supports: In 2025 the four Swedish zones had four different prices about 94 percent of the time, largely an effect of flow-based. In just over half of those periods two or more zones were within 1 EUR/MWh of each other. (p. 44)

### `energinet2017methodology`

- Link: <https://www.acer.europa.eu/en/Electricity/MARKET-CODES/CAPACITY-ALLOCATION-AND-CONGESTION-MANAGEMENT/16%20CCM/Action%201%20-%20CCM%20Nordic%20explanatory%20docuement.pdf>
- Read: relevant sections. Chapter 3 (introduction to flow-based, pp. 22-29) and p. 26 on the earlier method; the approved proposal of 16 May 2018 was searched for its use of CNTC.
- Used in `02-market.tex`: More combinations of trades can become possible [energinet2017methodology].
- Supports: In that example every exchange that is possible with CNTC is also possible with flow-based, while flow-based allows more. (Fig. 3-4, pp. 28-29)
- Supports: With the older method, capacity must be set aside in advance for flows caused by other trades; if the forecast is wrong the capacity is wasted. Flow-based brings these flows into the auction. (section 3.1, pp. 24-25)

### `energyarena2026challenges`

- Link: <https://energy-arena.org/challenges>
- Read: relevant sections. The list of challenges on the website, opened on 24 December 2026, the entries for day-ahead prices.
- Used in `03-related-work.tex`: The zones here are the four Swedish ones, of which Energy-Arena also takes price forecasts for SE4 [energyarena2026challenges].
- Supports: Three challenges for day-ahead prices in SE4 (point, quantile and ensemble forecasts), with the deadline at 12:00 the day before delivery. SE1, SE2 and SE3 are not in the list. (list of challenges)
- Note: Whether anyone takes part in the challenges for SE4 could not be seen.

### `epftoolbox2025software`

- Link: <https://github.com/jeslago/epftoolbox>
- Read: relevant sections. Source files at commit 47d6e0629f65ebd19d3c12cb5689dbad0c2ea078: LEAR model, scaler, DM, GW and rMAE functions, README, setup.py, LICENSE, published Nord Pool forecasts (CSV); issues 8, 10, 15, 35 and pull request 37. Also the _least_angle.py file of scikit-learn 0.24.2 and 1.0.2, and the source of statsmodels.robust.mad.
- Used in `04-theory.tex`: The reference implementation of LEAR calls that function [epftoolbox2025software] and therefore did the same when run with those versions.
- Supports: In scikit-learn 0.24.2 the AIC criterion is n times MSE divided by the variance of the target, plus twice the degrees of freedom. The implicit noise variance is therefore the variance of the (scaled) target, not a residual variance. (scikit-learn 0.24.2, linear_model/_least_angle.py, LassoLarsIC.fit)
- Supports: The scaler called 'Invariant' subtracts the median, divides by the MAD and applies asinh, column by column. It is used on the target of each hour and on all inputs except the 7 weekday dummies. Forecasts are transformed back with sinh, without a bias correction. (_lear.py and epftoolbox/data/_wrangling.py)

### `friedman2001greedy`

- Link: <https://faculty.cc.gatech.edu/~zha/CS8803WST/boosting.pdf>
- Read: working paper version. Technical report dated 24 February 1999. Read sections 1, 4.2 and 5. The published version could not be opened (bot protection at Project Euclid), so equation and algorithm numbers are those of the report.
- Used in `04-theory.tex`: Boosting adds many small trees, each correcting the sum of the ones before [friedman2001greedy].
- Used in `04-theory.tex`: [friedman2001greedy] does this for the median, and LightGBM, the software library used here, for any quantile [lightgbm2026parameters].
- Supports: Boosting as gradient descent in function space: each step fits a small tree to the negative gradient (pseudo-responses) of the loss at the current fit, then adds it. (sections 1-4 (1999 report))
- Supports: For absolute loss the pseudo-response is sign(y_i - F(x_i)); the tree is grown by least squares on these signs, and the value in each leaf is then replaced by the MEDIAN of the residuals in the leaf (LAD_TreeBoost). The start value is the median of y. (section 4.2, eq. (12), Algorithm 3 (1999 report))

### `genov2026energybench`

- Link: <https://arxiv.org/abs/2611.07784>
- Read: full text. arXiv 2611.07784v1 (5 November 2026). The daily scores on energybench.live were looked at on 24 December 2026.
- Used in `03-related-work.tex`: EnergyBench [genov2026energybench] has forecast prices daily since October 2026, now in six European zones, before the same auction as here and with some forty models.
- Used in `03-related-work.tex`: Neither is described in the papers on the other three.
- Supports: Every model runs at 11:30, before the day-ahead auction (SDAC) closes at 12:00, and forecasts price, wind, solar and load for the next day in BE, NL, FR, DE-LU, DK1 and DK2. (abstract; section 3.2)
- Supports: Operation began on 2 October 2026 with BE, NL and FR; DE-LU, DK1 and DK2 followed on 15 October. (section 1)
- Supports: 43 active entries on 31 October: baselines, trained models, foundation models for time series and combinations. No chat model is among them. (section 3, table 4)
- Supports: The forecasts are fixed before the outcome is known, but the analyses were not registered in advance. (section 5)
- Note: On the website, live price scores exist for every day from 2 October to 23 December except 15 November, when all zones are missing, and one or two further days in FR and NL. The report therefore says "daily" and not "every day".

### `giacomini2006tests`

- Link: <http://fmwww.bc.edu/EC-P/wp572.pdf>
- Read: working paper version. Boston College Working Paper 572, April 2003. Read sections 1-3.
- Used in `04-theory.tex`: [giacomini2006tests] test whole forecasting methods, including how they are estimated, and allow estimation error that does not vanish, but their theory requires that the estimation window stays below a fixed length.
- Supports: Null: E[ L(Y_{t+tau}, f_hat) - L(Y_{t+tau}, g_hat) | F_t ] = 0, with the ESTIMATED parameters. The object compared is a forecasting method: model, estimation procedure and window together. (sections 1-2, eqs (2)-(3) (2003 WP))
- Supports: Estimation error does not vanish because the window stays finite (rolling window). An expanding estimation scheme is explicitly ruled out. (section 3, comments after Theorem 1 (2003 WP))

### `gibbs2021adaptive`

- Link: <https://arxiv.org/abs/2106.00170>
- Read: relevant sections. arXiv 2106.00170v3 (28 October 2021), sections 1 to 4.2; venue data from the NeurIPS proceedings page.
- Used in `04-theory.tex`: [gibbs2021adaptive] adjust the level after every outcome so that the long-run miss rate is right whatever the data do, and [zaffran2022adaptive] apply the idea to French electricity prices.
- Supports: Adaptive conformal inference updates the working level after each outcome: alpha_{t+1} = alpha_t + gamma (alpha - err_t), with err_t = 1 for a miss. (section 2, eq. (2))
- Supports: Proposition 4.1: the long-run miss rate satisfies |mean(err_t) - alpha| <= (max(alpha_1, 1-alpha_1) + gamma)/(T gamma), with no assumption on how the data arise. (section 4.1, proposition 4.1)

### `gneiting2007strictly`

- Link: <https://sites.stat.washington.edu/raftery/Research/PDF/Gneiting2007jasa.pdf>
- Read: relevant sections. Author copy of the published article. Read sections 2.1, 4.2 and 6.
- Used in `04-theory.tex`: It is proper if a forecaster who believes in $G$ can do no better than to report $G$: $\E_{Y\sim G}S(G,Y)\le\E_{Y\sim G}S(P,Y)$ for all $P$ [gneiting2007strictly].
- Supports: Definition: a (positively oriented) scoring rule S is proper if S(Q,Q) >= S(P,Q) for all P, Q, and strictly proper if equality holds only for P = Q. Honest forecasting is then optimal. (eq. (1), section 2.1)

### `gneiting2011making`

- Link: <https://arxiv.org/abs/0912.0902>
- Read: relevant sections. arXiv v2. Read sections 1-3 and the discussion.
- Used in `04-theory.tex`: Since the loss function decides which feature of the distribution is the right answer, [gneiting2011making] argues that forecasters should be told in advance either the loss function or the feature that is asked for.
- Supports: Recommendation: tell forecasters the scoring function, or the functional asked for, in advance. (sections 1 and 4)

### `gruver2023large`

- Link: <https://arxiv.org/abs/2310.07820>
- Read: relevant sections. arXiv 2310.07820v3 (12 August 2024): abstract, section 4, section 7, appendix B; venue data from the NeurIPS page.
- Used in `03-related-work.tex`: [gruver2023large] wrote time series as strings of digits and found that language models continued them about as well as methods built for the purpose.
- Supports: Writes numbers as strings of digits and lets GPT-3 or LLaMA-2 continue them; without training this matched or beat purpose-built models on the tested benchmarks (Darts, Monash, Informer). (abstract; section 4)

### `halawi2024approaching`

- Link: <https://arxiv.org/abs/2402.18563>
- Read: relevant sections. arXiv 2402.18563v1 (28 February 2024), main text and result tables; venue data from the NeurIPS page. The final NeurIPS text was not compared.
- Used in `03-related-work.tex`: On questions about world events, a system built around a language model came close to the combined forecast of a human crowd but on average did not reach it [halawi2024approaching].
- Supports: A retrieval-augmented language model system answers yes/no questions from forecasting platforms; the 914 test questions were published from June 2023, after the models' training cutoffs. (section 3.1)
- Supports: Brier score 0.179 against 0.149 for the human crowd; accuracy 71.5% against 77.0%; always answering 50% scores 0.250. (section 6.1, main results table)

### `harvey1997testing`

- Link: <https://www.nottingham.ac.uk/research/groups/grangercentre/documents/17-03.pdf>
- Read: secondary sources only. The 1997 article is behind a paywall and was not opened. The formula was read in a later paper that shares two of its authors: Harvey, Leybourne and Whitehouse, Granger Centre Discussion Paper 17/03, section 2.
- Used in `04-theory.tex`: The small-sample correction of [harvey1997testing] multiplies the statistic by $\sqrt{(n-1)/n}$ for forecasts one step ahead, 0.997 at 180 days, and compares it with Student's $t$ instead of the normal distribution.
- Supports: Corrected statistic: DM* = DM x sqrt( [T + 1 - 2h + h(h-1)/T] / T ), compared with Student's t with T - 1 degrees of freedom. (eq. (2), section 2 of Harvey, Leybourne and Whitehouse (2017), attributing it to the 1997 paper)
- Supports: For h = 1 the factor is sqrt((T-1)/T). (direct consequence of the formula)

### `hofman2023preregistration`

- Link: <https://arxiv.org/abs/2311.18807>
- Read: relevant sections. arXiv 2311.18807v1 (30 November 2023): sections 3 to 6.1 and table 1. No journal version found in Crossref.
- Used in `03-related-work.tex`: [hofman2023preregistration] adapt it to predictive modelling and suggest that time-stamped commits in a code repository could serve as a light form of it, which is what I use.
- Supports: Adapts pre-registration to predictive modelling in two phases: (A) problem, data, metrics and baselines before training; (B) the final model before testing. (section 4, table 1)
- Supports: Suggests that time-stamped commits of the plan to a code repository could be a light but effective way to pre-register. (section 6)

### `holm1979simple`

- Link: <https://arxiv.org/abs/1211.3313>
- Read: secondary sources only. The 1979 article was not opened (copies blocked; the title is not in Crossref; volume and pages from a web search of JSTOR and library records). Procedure and proof idea were read in Shaffer (1986, pp. 826-827), Goeman and Solari (2010, section 3) and Lehmann, Romano and Shaffer (2005, Remark 3.2).
- Used in `04-theory.tex`: Holm's procedure [holm1979simple] keeps the family-wise error rate, the probability of rejecting at least one true null hypothesis, at $\alpha$.
- Supports: Procedure: order the p-values p(1) <= ... <= p(m); reject H(1) if p(1) <= a/m, then H(2) if p(2) <= a/(m-1), and so on, a/(m-j+1) at step j; stop at the first non-rejection. (Shaffer (1986), p. 826)
- Supports: Theorem (Holm): the probability of rejecting one or more true hypotheses is at most a, whatever the number of true hypotheses and whatever the dependence between the tests. (Shaffer (1986), pp. 826-827; Lehmann et al. (2005), Remark 3.2)

### `holmberg2023swedish`

- Link: <https://www.riksbank.se/globalassets/media/rapporter/pov/artiklar/engelska/2023/230512/2023_1-the-swedish-electricity-market--today-and-in-the-future.pdf>
- Read: relevant sections. Sections 1 to 3.1.1 (pp. 5-16), Tables 1 to 3 and Figures 1 to 3.
- Used in `02-market.tex`: [holmberg2023swedish] give an accessible account of how the zones work.
- Supports: Each zone gets its own price when a bottleneck binds: the price goes down where there is a surplus and up where there is a deficit, until flows fit the grid. Zones without a bottleneck between them have the same price. (section 3.1.1, p. 14)
- Supports: Sweden was divided into four zones on 1 November 2011, after the EU held that limiting exports to Denmark could break competition rules. (footnote 15, p. 14)

### `hong2016probabilistic`

- Link: <https://robjhyndman.com/papers/gefcom2014.pdf>
- Read: relevant sections. Published PDF from an author's page: sections 3, 5, 6.2 and 7 (parts) and Table 8.
- Used in `03-related-work.tex`: The Global Energy Forecasting Competition of 2014 scored quantile forecasts with the pinball loss, and quantile regression was behind most of the best price entries [hong2016probabilistic].
- Supports: All tracks were scored with the pinball loss, averaged over 99 percentiles and over periods and zones. It was chosen as a proper score related to the CRPS that is easy to implement and explain. (Section 3.2)
- Supports: Fourteen teams beat the benchmark and submitted reports. Three of the four best price teams used quantile regression, and the winner combined several models, among them quantile regression, random forest and gradient boosting. (Section 5.2, Table 8)

### `kapoor2023leakage`

- Link: <https://pmc.ncbi.nlm.nih.gov/articles/PMC10499856/>
- Read: relevant sections. Published text through Europe PMC: abstract, highlights, taxonomy and model info sheets.
- Used in `01-introduction.tex`: [kapoor2023leakage] collect surveys that found leakage of some form in at least 294 papers from 17 fields, and it generally made results look better than they were.
- Supports: A survey of reviews found leakage in at least 294 papers across 17 fields, leading to overoptimistic results. The count covers all eight types of leakage in the paper, of which information from the future is one. (abstract; highlights; taxonomy)

### `karger2025forecastbench`

- Link: <https://arxiv.org/abs/2409.19839>
- Read: relevant sections. arXiv 2409.19839v5 (28 February 2025): main text and table 2; venue data from the ICLR proceedings page.
- Used in `03-related-work.tex`: In a continuously updated benchmark that only asks about the future, expert forecasters remained clearly ahead of the best model [karger2025forecastbench].
- Used in `04-theory.tex`: For the same reason [karger2025forecastbench] test language models only on questions whose answers do not exist yet.
- Supports: Avoids contamination by construction: only questions about future events whose answer is unknown when the forecast is submitted. (abstract; sections 1 and 3)
- Supports: On 200 questions superforecasters scored a Brier of 0.096, the public 0.121 and the best language model (Claude 3.5 Sonnet) 0.122; the superforecasters' lead over both has p < 0.001. (section 5.2, table 2)

### `kath2021conformal`

- Link: <https://arxiv.org/abs/1905.07886>
- Read: working paper version. arXiv 1905.07886v2 (17 September 2020; slightly different title), sections 2, 3.1, 5.1, 5.2 and 6, table 2.
- Used in `03-related-work.tex`: [kath2021conformal] brought them to power prices, and [lipiecki2024postprocessing] compared them with other ways of turning point forecasts into distributions for Germany and Spain.
- Used in `04-theory.tex`: [kath2021conformal] find that conformal intervals covered close to their target on the Nordic system price in the second half of 2013, but not on every market.
- Supports: Daily coverage of nominal 90% intervals on Nord Pool ranged from 89.5 to 90.3% for normalized conformal with lasso, nearest neighbours or support vectors, against 80.9% for quantile regression averaging; on GEFCom2014 no method reached 90% (82.1 to 87.7%). (table 2)
- Supports: Normalized conformal prediction was equal to or better than the benchmarks in Winkler score, pinball loss and coverage tests, but no single model was best in every market. (sections 5.2 and 6)

### `ke2017lightgbm`

- Link: <https://papers.nips.cc/paper_files/paper/2017/file/6449f44a102fde848669bdd9eb6b76fa-Paper.pdf>
- Read: full text. Main paper PDF from the NeurIPS proceedings (sections 1-6; the supplement was not read).
- Used in `04-theory.tex`: LightGBM [ke2017lightgbm] makes the search for splits fast by sorting each input into bins, at most 255 by default [lightgbm2026parameters], and grows trees leaf by leaf: it always splits the leaf with the largest gain, where a leaf with $n_\ell$ rows contributes $(\sum g_i)^2/n_\ell$, the amount by which the squared error in the leaf falls when the leaf predicts the mean of its $g_i$ instead of zero.
- Supports: Histogram algorithm: feature values are put into bins, which makes the search for splits fast. This idea is from earlier work. The number 255 is not in the paper but in the LightGBM documentation. (section 2.1)
- Supports: Trees are grown leaf-wise in the experiments. Training is reported as up to over 20 times faster at almost the same accuracy. (section 5; abstract)

### `kish1965survey`

- Link: <https://arxiv.org/abs/2307.06024>
- Read: secondary sources only. The book was not read. Attribution and formula were read in Sarig, Galili and Eilat (arXiv 2307.06024, section 3.4.4 and appendix C), which also lists Kish (1992), 'Weighting for unequal P_i', Journal of Official Statistics 8, 183-200.
- Used in `04-theory.tex`: This is Kish's effective sample size [kish1965survey].
- Supports: Design effect from unequal weights: Deff = n sum w_i^2 / (sum w_i)^2; effective sample size n/Deff = (sum w_i)^2 / sum w_i^2. (Sarig et al., eqs (9) and (11), appendix C, attributing it to Kish (1965))
- Supports: Valid when the observations are uncorrelated with equal variance and the weights are fixed and unrelated to the outcome. (Sarig et al., appendix C.2)

### `kleinebrahm2026energyarena`

- Link: <https://arxiv.org/abs/2604.24705>
- Read: full text. arXiv 2604.24705 (27 April 2026); venue, pages and DOI from Crossref.
- Used in `03-related-work.tex`: TS-Arena [meyer2026tsarena] and Energy-Arena [kleinebrahm2026energyarena] collect forecasts before the outcome is known.
- Used in `03-related-work.tex`: Neither is described in the papers on the other three.
- Supports: Participants send forecasts through an interface before a deadline that follows the closing time of the market, and they are scored when the outcome is known. (abstract; section II)
- Supports: The paper mentions no registered hypotheses and no chat model. (whole paper)

### `koenker1978regression`

- Link: <https://www.econometricsociety.org/publications/econometrica/1978/01/01/regression-quantiles>
- Read: abstract only. Abstract on the site of the Econometric Society. Free full-text copies were blocked.
- Used in `04-theory.tex`: The estimation of regression functions for quantiles goes back to [koenker1978regression].
- Supports: Sample quantiles are the solution of a simple minimisation problem in the location model; the paper extends this to the linear model and calls the resulting estimators regression quantiles. (abstract)

### `lago2018forecasting`

- Link: <https://doi.org/10.1016/j.apenergy.2018.02.069>
- Read: relevant sections. Published open-access PDF from the TU Delft repository: sections 1, 2, 5.5 and 5.6, Table 7.
- Used in `03-related-work.tex`: [lago2018forecasting] compared 27 methods on a year of Belgian prices.
- Supports: Twenty-seven methods are compared on the Belgian day-ahead market with one year of test data (1 Dec 2015 to 30 Nov 2016) and daily re-estimation. (Sections 5.1 and 5.5)
- Supports: sMAPE in percent: deep neural network 12.34 (best), support vector regression 13.29, gradient boosting (XGBoost) 13.74, linear model with elastic net 13.76, with lasso 13.92, random forest 15.39. (Section 5.5, Table 7)
- Note: A published correction (Applied Energy 229, 2018, p. 1286, <https://doi.org/10.1016/j.apenergy.2018.06.131>), read on 25 December 2026, restores the name of the ARX model, which was missing in Tables 7 and 8, and corrects the naming of the appendices and some misplaced references. No result changes, and nothing here depends on it.

### `lago2021forecasting`

- Link: <https://arxiv.org/abs/2008.08004>
- Read: relevant sections. arXiv v2 (21 Dec 2020), sections 2.4 to 8 with Tables 1 to 4, and the published article (open copy in TU Delft's repository): Table 3 (p. 15) and the test results (p. 16). Other section and table numbers are those of arXiv v2.
- Used in `03-related-work.tex`: [lago2021forecasting] answered with open data for five markets, open code for two strong benchmarks, one linear (LEAR) and one a deep neural network, and a list of recommended practices, among them several markets, at least a year of test data, estimating the models again every day, relative errors and statistical tests.
- Used in `03-related-work.tex`: In the benchmark of [lago2021forecasting], an average of networks had a lower mean absolute error than an average of LEAR models in all five markets.
- Used in `03-related-work.tex`: Averages of different models are hard to beat in many fields [timmermann2006forecast], and in the benchmark of [lago2021forecasting] averages did better than the single models they consist of.
- Used in `04-theory.tex`: [lago2021forecasting] use last week's prices, and I follow them so that the definitions agree.
- Used in `04-theory.tex`: The multivariate version of the Diebold--Mariano test [ziel2018dayahead,lago2021forecasting] reduces each day to one number, the loss differential (formula) where $L_t$ is the mean absolute error over the hours of day $t$.
- Used in `04-theory.tex`: Conclusions follow the version with $\hat\gamma_0$, as in [lago2021forecasting].
- Used in `07-models.tex`: Differences from [lago2021forecasting].
- Used in `08-backtest.tex`: [lago2021forecasting] report an rMAE of 0.420 for their LEAR ensemble on prices from Nord Pool, which I take to be the Nordic system price.
- Supports: Recommended practice: several markets, a test period of at least one year, comparison with open state-of-the-art benchmarks, open data, rMAE as main metric, statistical tests, daily recalibration, hyperparameters fixed on a validation set, a test set that is the last segment of the data, full reporting of data split and inputs, and reported computation time. (Section 5 and checklist in section 7 (item 5 for the markets))
- Supports: Nord Pool, ensembles (rMAE): LEAR ensemble 0.420 in both versions; DNN ensemble 0.407 in the published article and 0.403 in arXiv v2. The DNN ensemble has the lower rMAE in all five markets. (Table 3; published version p. 15)
- Supports: In Table 3 the ensembles have a lower rMAE than the single models of Table 2 that they consist of. (Tables 2 and 3)
- Supports: In the multivariate GW test the DNN ensemble is significantly better than the other models, with one exception: against the LEAR ensemble on Nord Pool the difference is not statistically significant. (arXiv v2 did not make this exception.) (published version, p. 16)
- Supports: LEAR is 24 separate linear models, one per delivery hour, each with 247 inputs: 96 lagged prices (all 24 hours of days d-1, d-2, d-3 and d-7), 144 exogenous inputs (two series, 24 hours, days d, d-1 and d-7) and 7 weekday dummies. The coefficients are estimated with the lasso. (Section 4.2, eqs (2) and (3))
- Supports: LEAR is recalibrated every day on four window lengths: 8 weeks, 12 weeks, 3 years and 4 years (56, 84, 1092 and 1456 days). The ensemble is the arithmetic mean of the four forecasts. (Sections 4.2 and 4.4)
- Supports: The Nord Pool data run from 1 Jan 2013 to 24 Dec 2018 and carry two exogenous series: day-ahead load forecast and wind generation forecast. In this period the prices are always positive, zero prices are rare and spikes seldom occur. (Section 3.2)

### `laio2007verification`

- Link: <https://hess.copernicus.org/articles/11/1267/2007/>
- Read: relevant sections. Published open-access article. Read section 2 with the derivation.
- Used in `04-theory.tex`: The identity is given by [laio2007verification]; a proof that needs no density is in Appendix \ref{app:proofs}.
- Supports: Integrated over all levels it equals integral (P(y) - H(y - x))^2 dy, the CRPS. Hence CRPS = 2 x integral_0^1 pinball_a da. (eqs (11)-(14), p. 1271)

### `lazarus2018har`

- Link: <https://discovery.ucl.ac.uk/10160486/1/har_JBES_v8.pdf>
- Read: relevant sections. Accepted version in the open repository of University College London, 48 pp. Read the introduction and the summary of results (pp. 1-9).
- Used in `04-theory.tex`: Its direct use as a lag is a textbook simplification, and with so few lags the test can still reject too often [lazarus2018har].
- Supports: Textbook practice: Stock and Watson (2015) use S = 0.75 T^(1/3); Wooldridge (2012, section 12.5) names S = 4(T/100)^(2/9) or S = T^(1/4). Both give about 4-5 lags for T = 100-200. (footnote 1, p. 3 (accepted version))
- Supports: With such small S and normal critical values the test rejects a true null too often: in their benchmark figure the textbook Newey-West test rejects at nearly 0.14 instead of 0.05. (introduction and Figure 1 (accepted version))

### `lightgbm2026parameters`

- Link: <https://raw.githubusercontent.com/microsoft/LightGBM/v4.7.0/src/objective/regression_objective.hpp>
- Read: relevant sections. Files at tag v4.7.0 (base https://raw.githubusercontent.com/microsoft/LightGBM/v4.7.0/): docs/Parameters.rst, docs/Features.rst, src/objective/regression_objective.hpp, src/boosting/gbdt.cpp, src/treelearner/serial_tree_learner.cpp, src/treelearner/feature_histogram.hpp. The quantile class was compared with tags 4.5.0 and 4.6.0: identical.
- Used in `04-theory.tex`: [friedman2001greedy] does this for the median, and LightGBM, the software library used here, for any quantile [lightgbm2026parameters].
- Used in `04-theory.tex`: LightGBM [ke2017lightgbm] makes the search for splits fast by sorting each input into bins, at most 255 by default [lightgbm2026parameters], and grows trees leaf by leaf: it always splits the leaf with the largest gain, where a leaf with $n_\ell$ rows contributes $(\sum g_i)^2/n_\ell$, the amount by which the squared error in the leaf falls when the leaf predicts the mean of its $g_i$ instead of zero.
- Supports: num_leaves (default 31) is the maximum number of leaves of one tree; growth is leaf-wise (best-first): split the leaf with the largest loss reduction. This can overfit small data sets. (Parameters.rst l. 227; Features.rst)
- Supports: Quantile objective at level a: gradient = 1 - a if prediction >= label, else -a; hessian = 1 (both multiplied by the row weight if weights are given). This is the (sub)gradient of the pinball loss with a constant in place of the second derivative. (regression_objective.hpp l. 494-519)
- Supports: The start value is the a-quantile of the labels. (regression_objective.hpp l. 525-537)

### `lin2026spikes`

- Link: <https://arxiv.org/abs/2611.04354>
- Read: relevant sections. arXiv 2611.04354v1 (3 November 2026): abstract, sections 1 and 2, the parts on the protocol, the hypotheses and the held-out period, the limitations, and parts of appendix A.
- Used in `03-related-work.tex`: [lin2026spikes] report that they found no pre-registered study of price forecasting in the literature they reviewed. Their own three hypotheses, about price spikes in Australia, were fixed before a held-out period of past data was opened, but the plan was not deposited publicly.
- Supports: Three hypotheses, H1 to H3, in a protocol that was frozen and hashed locally before the held-out period (15 August to 17 October 2026) was opened once. It was not deposited in a public registry. (abstract; section 1, table 3)
- Supports: The language model reads market notices and turns them into inputs for a boosted-tree model. It does not make the forecast itself. (abstract)
- Supports: The authors found no preregistered study of price forecasting in the literature they reviewed. (section 2.2)

### `lipiecki2024postprocessing`

- Link: <https://arxiv.org/abs/2404.02270>
- Read: relevant sections. arXiv v2 (6 Oct 2024): abstract, sections 1, 2, 3, 4.2, 5.1, 5.1.3 and 6, Tables 1 and 2.
- Used in `03-related-work.tex`: [kath2021conformal] brought them to power prices, and [lipiecki2024postprocessing] compared them with other ways of turning point forecasts into distributions for Germany and Spain.
- Supports: Three ways of turning point forecasts into distributions are compared for Germany and Spain over 4.5 years (27 Jun 2019 to 31 Dec 2023): quantile regression averaging, conformal prediction and isotonic distributional regression. (Abstract, sections 2 and 4)
- Supports: CRPS for Germany, LEAR with conformal prediction against LEAR with quantile regression: 1.369 against 1.350 (mid-2019 to 2020), 4.399 against 4.189 (2021), 10.864 against 10.651 (2022), 4.582 against 4.422 (2023). (Table 2)
- Supports: The average of the methods has the lowest CRPS in all four German periods and in three of the four Spanish ones. (Table 2)

### `lipiecki2026foundation`

- Link: <https://arxiv.org/abs/2609.00089>
- Read: full text. arXiv 2609.00089v1 (31 August 2026).
- Used in `03-related-work.tex`: [lipiecki2026foundation] test five families on Germany, Poland and Spain.
- Supports: Compares nine variants from five families of foundation models, used without training, with a conformalized LEAR and a distributional neural network on day-ahead prices in Germany, Poland and Spain, 2021 to 2025. (abstract; sections 3 to 5)
- Supports: Germany, MAE: TabPFN-3 12.59, neural network 14.58, LEAR with conformal calibration 15.93, Chronos-2 16.13, TimesFM-2.5 18.79, Moirai-2 21.84. CRPS: 9.15 for TabPFN-3, 10.70 for the neural network. (table 3)

### `lopezlira2025memorization`

- Link: <https://arxiv.org/abs/2504.14765>
- Read: relevant sections. arXiv 2504.14765v2 (15 December 2025): abstract, introduction, section 2 and main results.
- Used in `03-related-work.tex`: [sarkar2024lookahead] and [lopezlira2025memorization] show how strong the effect can be and that instructions do not remove it.
- Used in `04-theory.tex`: Instructing the model to ignore what it knows does not solve the problem [sarkar2024lookahead], and for a period covered by the training data, skill and memory cannot be told apart from the answers alone [lopezlira2025memorization].
- Supports: Proposition 1: for a period covered by the training data, skill and recall cannot be told apart from the model's answers (non-identification). (section 2.2, proposition 1)
- Supports: GPT-4o told to ignore everything after 2010 still got the direction of quarterly GDP growth right in 97.6% of cases before and 98.0% after that pretended cutoff. (introduction)

### `maciejowska2023forecasting`

- Link: <https://arxiv.org/abs/2204.11735>
- Read: relevant sections. arXiv v1 (April 2022, 25 pages): sections 1, 2, 4.1 to 4.3, 5.1 and 5.2. Published version not opened.
- Used in `04-theory.tex`: Electricity prices have daily, weekly and often yearly seasons, short spikes that are mostly unforeseen, and in some markets negative values [maciejowska2023forecasting].
- Used in `04-theory.tex`: Percentages do not help, because the price in the denominator can be close to zero [maciejowska2023forecasting].
- Supports: Stylised facts: electricity prices show seasonality at daily, weekly and in many markets annual level, short-lived and mostly unanticipated spikes of up to two orders of magnitude, and in some markets negative values. (Section 1)
- Supports: Percentage errors (MAPE, sMAPE) are problematic for electricity prices; the relative MAE is an alternative. The naive forecast with the price one week earlier is common in the field. (Section 5.1.1 and footnote 6)

### `marchesi2025assessing`

- Link: <https://www.mdpi.com/1996-1073/18/23/6269>
- Read: relevant sections. Abstract in full (OpenAlex). The article page was read only through an automated page reader that answered questions; the table 4 values come from that reader. Check them by eye before quoting.
- Used in `03-related-work.tex`: [marchesi2025assessing] compare a pretrained model for time series with a specialised network on several markets including SE3, and find the specialised network ahead.
- Supports: Tests the foundation model Moirai against a distributional neural network (Johnson's SU output) on day-ahead prices in Belgium, Germany, Spain and the Swedish zone SE3, October 2023 to September 2024. (abstract; data section; table 4)
- Supports: Moirai's forecasts without training were promising but less accurate than the specialised network; fine-tuning gave mixed results and the model did not fully use external variables. (abstract; section 3)
- Supports: SE3: CRPS 4.151 and MAE 11.183 for the network, against 5.090 and 13.514 for the largest Moirai model. (table 4 (via page reader))

### `marcjasz2018selection`

- Link: <https://www.mdpi.com/1996-1073/11/9/2364>
- Read: relevant sections. Published open-access PDF: sections 1, 2, 3.1 (Table 1) and 4.
- Used in `03-related-work.tex`: The number of past days used for estimation, called the calibration window in this literature, matters, and averaging over short and long windows is safer than picking one [marcjasz2018selection].
- Used in `04-theory.tex`: Averaging forecasts from a few short and a few long windows avoids having to pick one and has worked well for electricity prices, in studies that include the Nordic system price [marcjasz2018selection].
- Supports: Calibration windows from 28 to 1092 days are compared on the Nord Pool system price, PJM and the German-Austrian EPEX market. For Nord Pool the data run from 1 Jan 2013 to 31 Jul 2018, with a 945-day test period. (Section 2)
- Supports: Nord Pool, MAE of an autoregressive expert model on asinh-transformed prices: 2.052 (56 days), 2.052 (364 days), 2.002 (728 days), 1.960 (1092 days). Averaging three short and three long windows gives 1.838. (Table 1)
- Supports: Long windows give precise estimates and short windows adapt faster to change; averaging a few short and a few long windows is robust, while choosing one window in advance is risky. (Sections 1 and 4)

### `mascarenhas2026leveraging`

- Link: <https://arxiv.org/abs/2507.13250>
- Read: relevant sections. arXiv v1 (July 2025): abstract, sections 2.2.4, 3.1.2 to 3.2, 4 and 5 in full, parts of 1 and 2, Tables 1, 5, 7 and 9.
- Used in `03-related-work.tex`: [mascarenhas2026leveraging] forecast SE3 in 2024 with an average of LEAR and neural networks and report a mean absolute error of 11.79 EUR/MWh, 0.45 relative to the weekly naive forecast.
- Used in `08-backtest.tex`: For SE3 in 2024, [mascarenhas2026leveraging] report 0.45, and LEAR in SE3 reached \BtRmaeLearSEthree{} in my backtest of a later period.
- Supports: Directly relevant to Sweden: bidding zone SE3 (and Belgium), test year 2024, forecasts from an average of LEAR and DNN models over windows of 56, 112, 365 and 730 days with daily recalibration. (Section 2, in particular 2.2.4)
- Supports: SE3 in 2024: weekly naive MAE 26.41 EUR/MWh; ensemble without foreign prices 11.79 (rMAE 0.45); with the German-Luxembourg price of the earlier 10:15 auction 10.89 (rMAE 0.41), the best result. A later version (September 2026) prints 10.98 and 0.42 for the last pair in its Table 5 and 10.89 in the text, so the report says "about 11". (Table 5)
- Supports: The inputs for SE3 include day-ahead forecasts of demand and onshore wind power. (Table 1)

### `meyer2026tsarena`

- Link: <https://arxiv.org/abs/2512.20761>
- Read: relevant sections. arXiv 2512.20761v3 (24 April 2026): sections 1 to 7, appendices A and B and the start of C; venue, pages and DOI from Crossref.
- Used in `03-related-work.tex`: TS-Arena [meyer2026tsarena] and Energy-Arena [kleinebrahm2026energyarena] collect forecasts before the outcome is known.
- Used in `03-related-work.tex`: TS-Arena calls this pre-registration, but it registers forecasts and not analyses.
- Used in `03-related-work.tex`: Neither is described in the papers on the other three.
- Supports: Under the "forecast pre-registration protocol", forecasts must be handed in before the first true value exists. (abstract; section 2)
- Supports: Foundation models for time series and statistical baselines on German, American and Finnish series, among them prices. No chat model, and no hypothesis or analysis fixed in advance. (sections 3 to 6)

### `nemo2025euphemia`

- Link: <https://www.nemo-committee.eu/assets/files/euphemia-public-description.pdf>
- Read: relevant sections. PDF dated 18 December 2025 (90 pp.): chapters 1 to 3, sections 4.4, 5.4, 7.3 to 7.5 and 7.11, the glossary and parts of Annex C.5.
- Used in `02-market.tex`: The algorithm, called EUPHEMIA, looks for the set of accepted bids with the largest total surplus: what the accepted buyers were willing to pay minus what the accepted sellers asked for, subject to the limits of the grid [nemo2025euphemia].
- Supports: EUPHEMIA is the algorithm that solves the European day-ahead coupling; it has been used since 4 February 2014. (pp. 9-10)
- Supports: The objective is to maximise economic surplus: consumer surplus plus producer surplus plus congestion rent, subject to network limits. (pp. 5-7, 9 and 45)
- Supports: In the sum, payments between parties cancel, so the objective equals accepted buyers' valuation minus accepted sellers' cost. (pp. 6-7)

### `nemo2025quarter`

- Link: <https://nemo-committee.eu/assets/files/15-minute-mtu-in-sdac-was-implemented.pdf>
- Read: full text. The press release. Nord Pool's own information page on quarter-hour products was read as well and agrees.
- Used in `02-market.tex`: From delivery day 1 October 2025 the auction sets 96 prices per day instead of 24 [nemo2025quarter].
- Supports: The day-ahead auction moved to 15-minute market time units with trading day 30 September 2025; the first delivery day was 1 October 2025. (press release, first paragraph)

### `nemo2026final`

- Link: <https://www.nemo-committee.eu/assets/files/sdacnor02-final-confirmation-of-the-results-publicclean-redacted-6cb06ce78a61de9bdc5ecf604e1baaea.pdf>
- Read: relevant sections. Public version for first trading day 18 December 2026: introduction, procedure text (p. 7) and Table 2 (p. 10).
- Used in `02-market.tex`: Preliminary results are normally published at 12:55 and final ones at 13:05 [nemo2026final].
- Supports: On a normal day the preliminary coupling results are published at 12:55 with a note that they are preliminary. (p. 7 and Table 2, p. 10)
- Supports: The final confirmation, after which results are firm for all power exchanges, normally comes at 13:05. (p. 7 and Table 2, p. 10)

### `nemo2026harmonised`

- Link: <https://www.nemo-committee.eu/assets/files/harmonised-minimum-clearing-price-for-sdac-to-be-set-to-600-eur-per-mwh-starting-from-the-28th-may-2026-(trading-date).pdf>
- Read: full text. The one-page note; the Q2 2026 summary of NEMO Committee minutes; and the committee's news list (latest item 23 October 2026) to look for later changes.
- Used in `02-market.tex`: The lower one moved from $-500$ to $-600$ EUR/MWh{} from delivery day 29 May 2026, after very low prices in several European countries [nemo2026harmonised].
- Supports: The harmonised minimum clearing price went from -500 to -600 EUR/MWh from trading day 28 May 2026, that is delivery day 29 May 2026. (communication note, p. 1; confirmed in the Q2 2026 minutes summary, section Methodologies)
- Supports: The change was triggered automatically by very low prices in several European countries on the trading days 25 and 30 April 2026. (communication note, p. 1)

### `newey1987simple`

- Link: <https://users.ssc.wisc.edu/~kwest/publications/1980/A%20Simple%20PSD%20HAC%20Covariance%20Matrix.pdf>
- Read: full text. Author copy (scan) of the published article, pp. 703-706 read closely.
- Used in `04-theory.tex`: The estimator of [newey1987simple] adds the first $K$ autocovariances with falling weights, (equation)
- Supports: Estimator: S = Omega_0 + sum_{j=1}^m w(j,m) [Omega_j + Omega_j'], with weights w(j,m) = 1 - j/(m+1). (eq. (5), p. 704)
- Supports: Theorem 1: the estimate is positive semi-definite. (Theorem 1)

### `newey1994automatic`

- Link: <https://users.ssc.wisc.edu/~kwest/publications/1990/Automatic%20Lag%20Selection%20in%20Covariance%20Matrix%20Estimation.pdf>
- Read: relevant sections. Author copy (scan) of the published article. Read pp. 631-642 and 645-646.
- Used in `04-theory.tex`: The rule is often attributed to Newey and West, but in [newey1994automatic] the expression is a preliminary parameter in a longer procedure.
- Supports: [4(T/100)^(2/9)] does appear here, for the Bartlett kernel, but as the 'lag selection parameter' n: the number of autocovariances used in a FIRST step to estimate how persistent the series is. (eq. (2.2), p. 634; Table II.C line (6), p. 641)
- Supports: The bandwidth actually used is m = [gamma_hat T^(1/3)] with gamma_hat = 1.1447 (s1/s0)^(2/3), where s0 and s1 are computed from those n autocovariances. (pp. 634-635)

### `nordpool2024successful`

- Link: <https://www.nordpoolgroup.com/en/message-center-container/newsroom/exchange-message-list/2024/q4/successful-go-live-of-the-nordic-flow-based-market-coupling-project/>
- Read: full text. Nord Pool's message and the identical announcement on svk.se.
- Used in `02-market.tex`: In the flow-based method, used in the Nordic countries since delivery day 30 October 2024 [nordpool2024successful], the auction itself receives a simplified model of the grid: how much each trade loads each critical line, and how much room each line has.
- Supports: Nordic flow-based market coupling went live on 29 October 2024, for first delivery on 30 October 2024. (first paragraph)

### `nosek2018preregistration`

- Link: <https://osf.io/2dxu5>
- Read: working paper version. OSF preprint 2dxu5, pages 1 to 12. The published version is free on PMC (PMC5856500) but could not be opened by machine; wording was not compared.
- Used in `03-related-work.tex`: Pre-registration means writing down the hypotheses and the analysis before the outcomes are seen, so that a reader can tell a test from an explanation found afterwards [nosek2018preregistration].
- Supports: Preregistration means fixing the analysis plan before seeing the outcomes; it separates prediction (testing) from postdiction (explaining afterwards). (introduction, preprint pp. 1-5)

### `nowotarski2018recent`

- Link: <https://ideas.repec.org/p/wuu/wpaper/hsc1607.html>
- Read: working paper version. Working paper HSC/16/07 (Internet Archive): abstract and section 1. The published version is behind a paywall.
- Used in `03-related-work.tex`: A point forecast hides how sure the model is, and research on price forecasting was slow to change that [nowotarski2018recent].
- Supports: Tutorial review of probabilistic electricity price forecasting, with guidelines on methods, measures and tests, built on the principle of maximising sharpness subject to reliability. (Abstract)
- Supports: Research had concentrated mostly on point forecasts; probabilistic forecasting of electricity prices got little attention for about a decade before 2014. (abstract; section 1)

### `paleka2025pitfalls`

- Link: <https://arxiv.org/abs/2506.00723>
- Read: relevant sections. arXiv 2506.00723v1 (31 May 2025), sections 1 to 3.1.
- Used in `03-related-work.tex`: [paleka2025pitfalls] describe asking about open questions and waiting for the answers as the most reliable test, though a slow one.
- Used in `04-theory.tex`: The release date can, and it is an upper bound: a model cannot contain what happened after it was published, as long as it is not changed [paleka2025pitfalls].
- Supports: Asking about open questions and waiting for the outcome is called the gold standard, but it is too slow for quick evaluation; tests on past events are quicker but can leak in several ways. (section 1, introduction; section 2)
- Supports: A model's release date is a strict upper bound on its knowledge cutoff, provided weights and system prompt do not change afterwards. (section 2, possible solutions)

### `regeringen2026andring`

- Link: <https://regeringen.se/contentassets/dceecfa5b9b84eea87c9fc89ec775443/andring-av-uppdraget-till-affarsverket-svenska-kraftnat-om-att-analysera-forutsattningarna-for-att-andra-den-svenska-elomradesindelningen.pdf>
- Read: full text. The decision (pp. 1-2 hold the substance).
- Used in `02-market.tex`: Svenska kraftnät is to report on structural bottlenecks by 29 January 2027, and the government has said that it wants to make it easier to reduce the number of zones [regeringen2026andring].
- Supports: Svenska kraftnat shall report on structural congestion under Article 14(7) of Regulation 2019/943 by 29 January 2027, as an extension of its assignment from May 2025. (p. 1)
- Supports: The government's stated aim is to make a possible change to fewer zones easier. (pp. 1-2)

### `romano2019conformalized`

- Link: <https://proceedings.neurips.cc/paper_files/paper/2019/file/5103c3584b063c431bd1268e9b5e76fb-Paper.pdf>
- Read: full text. arXiv 1905.03222 in full; NeurIPS version sections 4 and 6; NeurIPS supplement appendices B and C (lemmas and proofs).
- Used in `03-related-work.tex`: The version used in this project, conformalised quantile regression, comes from [romano2019conformalized].
- Used in `04-theory.tex`: The version used here is conformalised quantile regression, CQR [romano2019conformalized].
- Used in `04-theory.tex`: [romano2019conformalized] also give a version with one adjustment per side, which gives wider intervals.
- Supports: Interval [qlo(x) - Q, qhi(x) + Q], with Q the (1-alpha)(1+1/|I2|)-th empirical quantile of the scores on the calibration set I2, i.e. the ceil((|I2|+1)(1-alpha))-th smallest. (section 4, eqs. (7)-(8) in NeurIPS, (10)-(11) in arXiv; lemma 2)
- Supports: The symmetric version may spread its errors unevenly between the tails; the price of controlling each tail is somewhat longer intervals. (section 4, text around theorem 2)
- Supports: In the experiments the asymmetric version raised the average length from 1.40 to 1.58 for neural networks (coverage about the same) and from 1.40 to 1.57 for random forests (coverage 90.34 to 90.94). (section 6, NeurIPS version (arXiv prints 1.41 to 1.57 and 90.33 to 90.99))

### `sarkar2024lookahead`

- Link: <https://conference.nber.org/conf_papers/f205530/f205530.pdf>
- Read: working paper version. Version of 28 June 2024 on the NBER conference site.
- Used in `03-related-work.tex`: [sarkar2024lookahead] and [lopezlira2025memorization] show how strong the effect can be and that instructions do not remove it.
- Used in `04-theory.tex`: Instructing the model to ignore what it knows does not solve the problem [sarkar2024lookahead], and for a period covered by the training data, skill and memory cannot be told apart from the answers alone [lopezlira2025memorization].
- Supports: Llama 2 (70B), asked to list risks for 2020 from earnings calls of September to November 2019, named COVID-19 in 6.8% of its answers although told to use only information up to the call; without that instruction in 12.2%. (section 2.1; section 3.1)
- Supports: Neither prompting nor masking names removes the problem reliably; masked firms were identified in 70% of cases. The proposed remedy is a model trained only on text from before the period. (section 3)

### `scb2026electricity`

- Link: <https://api.scb.se/OV0104/v1/doris/en/ssd/START/EN/EN0105/>
- Read: relevant sections. Database tables queried through SCB's open API for 2024 and 2025 and the documentation of the statistics (en0105_staf_2025a_261008.pdf, pp. 7-8).
- Used in `02-market.tex`: Most of the hydropower and more than half of the wind power are in the two northern zones, SE1 and SE2, and all nuclear power is in SE3, where most of the electricity is used [scb2026electricity].
- Used in `02-market.tex`: SE4 in the far south produces little [scb2026electricity] and has cables to Denmark, Germany, Poland and Lithuania [svk2026network], so it is the zone most exposed to prices on the continent.
- Supports: SE1 and SE2 together have 83 percent of the hydro and 59 percent of the wind generation; all nuclear is in SE3. (computed from table AnlInstEffBrProd; nuclear also stated in the documentation, pp. 7-8)
- Supports: SE1: hydro 19.4 and wind 6.8 TWh. SE2: hydro 36.8 and wind 16.4. SE3: nuclear 46.4, wind 10.5, hydro 10.3, thermal 6.2, solar 2.9. SE4: wind 5.5, thermal 2.7, solar 1.3, hydro 0.9. (table AnlInstEffBrProd, year 2025)
- Supports: Final use without losses 2025: 123.1 TWh, of which SE1 8.6, SE2 11.6, SE3 62.8 and SE4 17.0 percent. (table ElAnvSNI2007ArN, year 2025)

### `sensfuss2008merit`

- Link: <https://www.isi.fraunhofer.de/content/dam/isi/dokumente/sustainability-innovation/2007/WP7-2007_merit-order-effect.pdf>
- Read: working paper version. Fraunhofer ISI Working Paper Sustainability and Innovation S 7/2007, sections 1 to 4.2 (pp. 1-11), Figures 1 and 2, Tables 1 to 3. Metadata of the journal article checked in Crossref.
- Used in `02-market.tex`: This merit-order effect of renewable power is well documented: [sensfuss2008merit] describe it in their simulations of the German market.
- Supports: Definition: renewable generation lowers the demand left for conventional plants, and since the supply curve slopes upwards the market price falls along the merit order. This is the merit-order effect. (working paper, section 1 and Fig. 1, pp. 2-3)

### `sklearn2026lassolarsic`

- Link: <https://raw.githubusercontent.com/scikit-learn/scikit-learn/1.9.0/sklearn/linear_model/_least_angle.py>
- Read: relevant sections. Source file at tag 1.9.0 (class LassoLarsIC, lines 2033-2353), user guide https://raw.githubusercontent.com/scikit-learn/scikit-learn/1.9.0/doc/modules/linear_model.rst (lines 398-497), and the same class at tags 1.0.1, 1.0.2, 1.1.0, 1.7.2, 1.8.0, 1.9.1, 1.10.0 (compared by diff), plus the 1.0 and 1.1 change logs.
- Used in `04-theory.tex`: This project uses the variance of the transformed target itself, $\tilde\sigma^2=\var(y)$, as scikit-learn did for years, up to version 1.0.1, without documenting it [sklearn2026lassolarsic].
- Supports: Default noise_variance = None: sigma2 is the residual variance of an OLS fit on ALL features, RSS_ols/(n - p - 1) with an intercept. (l. 2300-2305 and 2319-2353)
- Supports: Up to 1.0.1 the criterion used var(y) as noise variance, which the documentation did not say. The corrected criterion came with pull request 21481, in version 1.0.2. (tag 1.0.1 l. 2188-2204; change log)

### `svk2026network`

- Link: <https://www.svk.se/49011f/contentassets/d92ea45b663f4e1f839d025479182f13/svk_natutveckling_nup_2026-2035_eng.pdf>
- Read: relevant sections. Pages 27-29 with Table 3, and pp. 60 and 62 on the cables (106 pp. in all).
- Used in `02-market.tex`: SE4 in the far south produces little [scb2026electricity] and has cables to Denmark, Germany, Poland and Lithuania [svk2026network], so it is the zone most exposed to prices on the continent.
- Supports: Sweden has been divided into four bidding zones since 2011, based on bottlenecks in the grid. SE1 and SE2 have a surplus, mostly hydro and wind; SE3 and SE4 usually have a deficit. (p. 27)
- Supports: SE4 has cables to Lithuania (from Nybro), to Denmark and Germany (from Skåne) and to Poland (from Karlshamn). (pp. 28, 60 and 62)

### `tan2024language`

- Link: <https://arxiv.org/abs/2406.16964>
- Read: relevant sections. arXiv 2406.16964v2 (26 October 2024): main text and tables 3, 6, 7 and 8; venue data from the NeurIPS page.
- Used in `03-related-work.tex`: [tan2024language] took three published methods that contain a language model, and removed it or replaced it with a single layer trained from scratch.
- Supports: Takes three methods built on a pretrained language model (OneFitsAll, Time-LLM, CALF) and removes or replaces the language model, on 13 data sets with two error measures. (sections 3 and 4)
- Supports: Three simpler versions were tested: without the language model, or with one attention layer or one transformer block in its place. The original method was beaten by at least one of them in 26 of 26 cases for Time-LLM, 22 of 26 for CALF and 19 of 26 for OneFitsAll. (section 3.2; table 3)

### `tangeras2018real`

- Link: <https://www.ifn.se/media/vafk2pgi/wp1009.pdf>
- Read: working paper version. IFN Working Paper No. 1009, 27 June 2014: abstract, introduction (pp. 2-4) and the set-up of the model. Metadata of the journal article checked in Crossref.
- Used in `02-market.tex`: This is called the water value [tangeras2018real].
- Supports: The marginal cost of reservoir hydro is mainly the opportunity cost of water, the water value: water used today cannot be used later. (working paper, section 1, p. 2)
- Supports: The water value depends on the producer's expectations about future prices and conditions, so outsiders cannot observe it. (working paper, section 1, p. 2)

### `tibshirani1996regression`

- Link: <https://doi.org/10.1111/j.2517-6161.1996.tb02080.x>
- Read: relevant sections. Published version, in a copy on a university course page. This entry linked to the copy until 25 December 2026; the link was replaced because it is not clear that the copy may be shared. Read sections 1 and 2 (pp. 267-272).
- Used in `04-theory.tex`: [tibshirani1996regression] adds a cost for the size of the coefficients.
- Supports: Definition in bound form: minimise sum_i (y_i - a - sum_j b_j x_ij)^2 subject to sum_j |b_j| <= t, with standardised predictors. (eq. (1), p. 268)
- Supports: Orthonormal design (X'X = I): lasso estimate = sign(b_ols_j) * (|b_ols_j| - gamma)_+, with gamma fixed by sum|b_j| = t (soft thresholding). Ridge gives b_ols/(1+gamma); best-subset selection is hard thresholding. (eq. (3) and section 2.2, p. 269; Fig. 1)

### `tibshirani2012degrees`

- Link: <https://arxiv.org/abs/1111.0653>
- Read: relevant sections. arXiv v4. Read sections 1-3 (statements, remarks and special cases).
- Used in `04-theory.tex`: This holds even when there are more inputs than observations, provided the kept columns are linearly independent, and the reason is that the search adds degrees of freedom while the shrinkage removes as many [tibshirani2012degrees].
- Supports: For any X (also p > n) and fixed lambda, with y ~ N(mu, sigma^2 I): df(X beta_hat) = E[rank(X_E)], E the equicorrelation set. (Theorem 1)
- Supports: Intuition: searching for variables adds df, shrinkage removes df, and for the lasso the two offset exactly in expectation. (sections 3.5-3.6)

### `timmermann2006forecast`

- Link: <https://rady.ucsd.edu/_files/faculty-research/timmermann/forecast-combinations.pdf>
- Read: working paper version. Author version dated 27 August 2005, 78 pp. Read sections 2.3, 2.4, 7.1 and parts of 7.5.
- Used in `03-related-work.tex`: Averages of different models are hard to beat in many fields [timmermann2006forecast], and in the benchmark of [lago2021forecasting] averages did better than the single models they consist of.
- Used in `04-theory.tex`: The best weight on the first forecast is $(\sigma_2^2-\sigma_{12})/(\sigma_1^2+\sigma_2^2-2\sigma_{12})$ [timmermann2006forecast].
- Supports: Two unbiased forecasts, error variances s1^2, s2^2, covariance s12: optimal weight on the first is (s2^2 - s12)/(s1^2 + s2^2 - 2 s12); the resulting variance s1^2 s2^2 (1 - rho^2)/(s1^2 + s2^2 - 2 rho s1 s2) is never larger than the smaller of the two variances. (eqs (10)-(13), section 2.3 (2005 version))
- Supports: Empirically, simple combinations often beat schemes that estimate optimal weights; reasons given are estimation error in the weights and instability of the models. The case for equal weights weakens when error variances differ much. (section 7.1)

### `uniejewski2016automated`

- Link: <https://www.mdpi.com/1996-1073/9/8/621>
- Read: full text. Published open-access PDF, sections 1 to 5 with Table 1.
- Used in `03-related-work.tex`: For linear models, letting the lasso choose among many inputs tends to do better than a short list chosen by experts, though not everywhere: on Nordic data the best expert model of [uniejewski2016automated] was slightly ahead of the lasso, though not of the best elastic net, a relative of the lasso that also penalises squared coefficients.
- Supports: Nord Pool, weekly weighted MAE in percent: naive 11.14, simplest expert model 9.74, best expert model 8.21, full regression with all 107 parameters by least squares 10.13, lasso 8.42, elastic net (mixing parameter 0.75) 8.06. (Table 1)
- Supports: Selection and shrinkage methods generally do better than expert-built models, and the elastic net is best on the whole. Ridge and stepwise regression are not recommended, and least squares on all inputs does poorly. (Sections 4 and 5)

### `uniejewski2018variance`

- Link: <https://ideas.repec.org/p/wuu/wpaper/hsc1701.html>
- Read: working paper version. Working paper HSC/17/01 (Internet Archive): abstract, introduction and Table II. The published version is behind a paywall.
- Used in `03-related-work.tex`: Prices are transformed to tame the spikes [uniejewski2018variance,ziel2018dayahead].
- Used in `04-theory.tex`: [uniejewski2018variance] compare sixteen alternatives for this reason.
- Supports: The logarithm cannot be used when prices are close to zero or negative, which motivates other variance stabilising transformations. (Abstract)
- Supports: Sixteen variance stabilising transformations are compared on 12 datasets; the plain logarithm is not feasible with prices close to zero or negative. (abstract; introduction; Table II)

### `vovk2005algorithmic`

- Link: <https://link.springer.com/content/pdf/bfm:978-0-387-25061-8/1>
- Read: relevant sections. Only the free front matter from Springer (title page, contents, preface, list of principal results) and the publisher's book page. No chapter was read.
- Used in `04-theory.tex`: It goes back to Vovk and co-authors [vovk2005algorithmic].
- Supports: The book develops conformal predictors and presents their validity as a main result; most of it assumes that examples are drawn independently from one distribution (randomness), relaxed in later chapters to on-line compression models. (preface, p. XIII; list of principal results, p. XV)

### `weron2014electricity`

- Link: <https://doi.org/10.1016/j.ijforecast.2014.08.008>
- Read: working paper version. Working paper HSC/14/07: abstract and section 4.5.1. The article is open access on ScienceDirect, but the site refuses automated downloads.
- Used in `03-related-work.tex`: [weron2014electricity] reviewed the field and called for common datasets, common evaluation and tests of significance.
- Supports: Review of about 15 years of electricity price forecasting: it explains the available approaches, their strengths and weaknesses, and discusses directions for the future. (Abstract)
- Supports: It calls for comparative studies that use the same datasets, the same robust error evaluation procedures and statistical tests of significance. (abstract; section 4.5.1)

### `zaffran2022adaptive`

- Link: <https://arxiv.org/abs/2202.07282>
- Read: relevant sections. arXiv 2202.07282v1 (15 February 2022): sections 1, 3 (theorems), 6 and 7; venue, pages and author order from the PMLR page.
- Used in `04-theory.tex`: [gibbs2021adaptive] adjust the level after every outcome so that the long-run miss rate is right whatever the data do, and [zaffran2022adaptive] apply the idea to French electricity prices.
- Supports: Applied to French day-ahead prices 2016 to 2019 (35,064 hours; forecasts for 2019), with one random forest per hour, a three-year window, and load forecast, weekday and the 24 prices of D-1 and D-7 as inputs. (section 6)

### `ziel2018dayahead`

- Link: <https://arxiv.org/abs/1805.06649>
- Read: working paper version. arXiv 1805.06649v1: sections 2, 3, 4.2, 4.3.4, 5.1, 5.2 and 6, Table 2.
- Used in `03-related-work.tex`: Prices are transformed to tame the spikes [uniejewski2018variance,ziel2018dayahead].
- Used in `04-theory.tex`: The choice follows [ziel2018dayahead].
- Used in `04-theory.tex`: The multivariate version of the Diebold--Mariano test [ziel2018dayahead,lago2021forecasting] reduces each day to one number, the loss differential (formula) where $L_t$ is the mean absolute error over the hours of day $t$.
- Supports: Prices are transformed as asinh((P - a)/b), with a the median and b the median absolute deviation of the calibration sample, multiplied by 1/z(0.75), about 1.4826, so that b is consistent with the standard deviation under normality. Forecasts are transformed back with b sinh(Y) + a. (Section 3.2, eqs (5) to (7))
- Supports: A multivariate DM test is introduced: the loss of a day is the sum of the 24 absolute errors (L1 norm), and one series of daily loss differentials is tested with two one-sided tests, assuming covariance stationarity. (Section 5.2.1, eq. (22))

### `zippenfenig2023open`

- Link: <https://open-meteo.com/en/licence>
- Read: relevant sections. Open-Meteo's licence and citation page, the documentation of the ECMWF, Single Runs and Previous Runs APIs and of model updates; the DOI record in DataCite.
- Used in `05-data.tex`: Weather forecasts come from the European Centre for Medium-Range Weather Forecasts (ECMWF) through the free service Open-Meteo [zippenfenig2023open].
- Supports: The Single Runs API returns one model run by its start time; ECMWF IFS runs are archived from March 2024. (Single Runs API documentation)
- Supports: Open-Meteo provides the ECMWF IFS at its native 9 km resolution. (ECMWF API documentation)

### `zou2007degrees`

- Link: <https://arxiv.org/abs/0712.0881>
- Read: relevant sections. arXiv v1 (reprint of the published article). Read sections 1, 2, 3 and 5. That the search adds and the shrinkage removes degrees of freedom is said by Tibshirani and Taylor (2012), not here.
- Used in `04-theory.tex`: For a fixed $\lambda$ it is right on average: the expected number of non-zero coefficients equals the degrees of freedom [zou2007degrees].
- Supports: THEOREM 1 (exact): for every fixed lambda, df(lambda) = E|B_lambda|, where B_lambda is the set of nonzero lasso coefficients. So the number of nonzeros is an exactly unbiased estimate of df in finite samples. (Theorem 1 and eq. (2.2), section 2)
