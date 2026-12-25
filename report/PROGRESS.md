# Progress on the report (Part B)

For a new session: read this file, then `report/DECISIONS.md`, then `docs/AUDIT_AND_REPORT_SPEC.md` sections 5 to 13. Work happens on the branch `report`. Emil has authorised pushing, the pull request, the merge and the deployment, if the merge gate at the end of this file holds. STOP C, D and E are replaced by the four reviews.

## Plan

| Step | What | State |
|---|---|---|
| 1 | Full replay on GitHub (`audit.yml`, `replay=all`) for appendix F | done: [run 51409667428](https://github.com/EmilDavidzzon/sweden-power-forecast/actions/runs/51409667428), 120 of 120 forecasts exact, stored in `reports/audit/2026-12-23-replay-all.*` |
| 2 | Infrastructure: `report` dependency group, `src/spf/report/`, linter, build, figures, tables, simulated data for five phases | done; `spf report build --simulate PHASE --out DIR` |
| 3 | Amendments 4 and 8 (`spf.eval`), tested on simulated data | done |
| 4 | Dashboard: test checkpoints, link to the report with the draft label | done; the link appears when the site has a `report.json` |
| 5 | Sources verified, `report/citation_audit.md` | done: 79 sources |
| 6 | Chapters 1 to 11, appendices A to I | done; corrected after review round 1 |
| 7 | First dated note (draft), `docs/report-checkpoints.md` | done |
| 8 | Publishing in its own workflow, last good PDF as fallback, proof with a broken `.tex` | done; proof below |
| 9 | Reviews: mathematics, numbers, sources, reader | three rounds done, no serious finding open |
| 10 | Merge gate, merge, check the live addresses and the next live runs | gate passed for a0acb3f on 23 December, 20:32 UTC; merged through [pull request 4](https://github.com/EmilDavidzzon/sweden-power-forecast/pull/4) |

## Merge gate

- [x] CI green; `spf verify`, `spf audit`, tests and the report linter pass
- [x] The diff against `main` touches no frozen file, forecast, ledger row or stored score; `uv.lock` changes no existing package
- [x] Two past days, one with and one without AVX-512, replay with no "mismatch" ([run 51430963661](https://github.com/EmilDavidzzon/sweden-power-forecast/actions/runs/51430963661) on a0acb3f: 22 December without, 23 and 24 December with, 18 of 18 forecasts exact)
- [x] Dry runs of `forecast.yml` (free models) and `score.yml` succeed on the branch ([forecast](https://github.com/EmilDavidzzon/sweden-power-forecast/actions/runs/51430872525), [score](https://github.com/EmilDavidzzon/sweden-power-forecast/actions/runs/51430889020), both with the code of a0acb3f)
- [x] No serious finding open in any review
- [x] Merge outside 06:30 to 09:00 and 12:20 to 13:00 UTC

## Log

- 2026-12-23: branch created, `matplotlib` added in the group `report` (no existing package changed version).
- 2026-12-23: report builds in all five phases from simulated data; pages looked at as images. Local TinyTeX was updated for this (`tlmgr update --self`, plus the packages the preamble needs).
- 2026-12-23: review round 1. Mathematics: no error in a theorem or proof, 7 serious findings in the text that applies them. Numbers: 9 serious, all in sentences and captions. Sources: 4 serious. Reader: about a dozen serious. All corrected; the most important are listed in the commit message of 62c2a5b.

- 2026-12-23: review round 2, with new reviewers. Mathematics: the proofs hold; 5 serious findings in the text about the program and in sentences that would only have appeared from day 90. Numbers: 1 serious (what the processor column of the replay table means). Sources: 1 serious (gaps against the recommended practices were undercounted). Reader: 2 serious ("rejected" said of the hypothesis instead of its null, and one comparison before day 30). All corrected, with tests for those in code.
- 2026-12-23: review round 3, the last, with new reviewers. Mathematics, numbers and sources: no serious finding. Reader: 2 serious. The note for day 20 explained the worst day by the lack of a comparable day, although dearer days had occurred ten days earlier, and Section 6.5 promised an error rate of 5% that Section 4.9 says does not hold. Both corrected, with about fifty minor points. The two corrections were checked against the price data and Section 4.9, not by a fourth round of reviewers.

- 2026-12-23, after the merge: the price check rejects a day below -1000 instead of -500 (decision D9), and the text on how AI was used says that the design was drafted with Claude and approved by Emil.
- 2026-12-24: related work corrected. Live comparisons of electricity forecasts exist (EnergyBench, Energy-Arena, TS-Arena), so Section 3.6 no longer claims a gap; seven sources added and logged. The draft note for day 20 replaced by a text from Emil, every number in it checked against the stored files. It is still marked as a draft.
- 2026-12-24: Emil revised the note for day 20 and approved it, so its draft mark is removed and it is not changed again. The numbers were recomputed from the stored forecasts, scores and raw prices. The draft label on the whole report stays.
- 2026-12-25: `draft: false`, after Emil had read the whole report and approved it on 24 December. The main parts are now called sections ("4  Theory", "Section 4", "Appendix A"). Numbers, labels and file names are unchanged, and the linter stops the old word.
- 2026-12-25: five sources read in the published version (Armitage et al. 1969, Holm 1979, Koenker and Bassett 1978, Tibshirani 1996, Marchesi et al. 2025) and their audit entries updated. Four works that could not be read (Akaike 1974, Harvey et al. 1997, Kish 1965, Vovk et al. 2005) are named in the text but no longer cited; Section 4 cites what was read instead. 84 sources. Decided by Emil.

## Proof that a broken `.tex` file stops nothing

Done on the temporary branch `gate-test`, where the workflows read that branch instead of `main`, the forecast and score jobs could not push, and nothing was deployed. An unfinished list was added to `chapters/11-conclusion.tex` (commit 205e428).

| Workflow | Result with the broken file |
|---|---|
| Forecast, dry run, six free models | [success](https://github.com/EmilDavidzzon/sweden-power-forecast/actions/runs/51423657984) |
| Score, dry run | [success](https://github.com/EmilDavidzzon/sweden-power-forecast/actions/runs/51423663405) |
| Site | [success](https://github.com/EmilDavidzzon/sweden-power-forecast/actions/runs/51423652156); the built site contains the last good PDF (101 pages, from the commit before) |
| Report | [failure](https://github.com/EmilDavidzzon/sweden-power-forecast/actions/runs/51423653152), as intended: this is the only workflow that runs LaTeX |

Before a good PDF had ever been stored, the site was also [built without a report](https://github.com/EmilDavidzzon/sweden-power-forecast/actions/runs/51421584363).
