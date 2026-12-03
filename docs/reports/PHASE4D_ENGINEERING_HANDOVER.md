# Phase IV-D engineering handover

## Recovery

Codex resumed the Mathematical Intelligence Engine in its existing worktree on `feature/mathematical-intelligence-engine`. HEAD at takeover was `cf4dd28b9b6412d409f051194874fac678af35af` and its parent was `ad4768189c374321265418b714da2ceba7936582`. The branch tracked `origin/main`. The initial remote query returned main at `a25fd875960c685c419c777185216ada0e9cb624` and no matching feature branch. Main continued advancing independently.

The index was empty. Thirteen tracked files differed by 1,681 insertions and 202 deletions. Two untracked files contained the stage-two reranker and ADR-013. A local binary patch and copies of both files were saved before edits. The interrupted UI had undercounted the work. There was no running inherited Python experiment or IV-D checkpoint in the benchmark directories inspected. The five IV-C JSON checkpoints and older IV-B results were preserved. The IV-C P0 checkpoint records the prior HEAD `ad47681`, so the original checkpoints cannot authenticate the interrupted source.

| Inherited area | Evidence at takeover | Action |
|---|---|---|
| MathIR, parser and verifier | Constraint records, binding extraction and four equivalence modes existed. Operator constraints could disappear when the CAS cancelled the last variable. | Recovered the variable from the ledger and compared effective domains. Introduced exact support comparisons for branches and pole sets. |
| Contract | Minor-version fields, revocation and supersession ingestion existed. Formula metadata could disagree with a verified question verdict. | Added a formula-level veto to admission and evaluation. A successful parse preserves the producer's semantic review status. |
| Retrieval | Candidate pool and new reranker implemented. The reranker was enabled by default even for nominal single-channel ablations. | Kept stage two opt-in. Replayed the same queries with separate standard and historical metrics. |
| Quality and evidence | All 73 inherited test functions completed on the initial run. Ruff passed. Coverage was 92.29%. ADR estimates had no IV-D checkpoint. | Reproduced failures with hand-derived examples and ran versioned dev replays. |
| External integration | Producer handoff describes v1.2 as proposed. No identified genuine v1.2 producer dev export. | Consumer verification is local. End-to-end acceptance requires a versioned dev export with occurrence anchors, conflicting candidates and a corrected or revoked occurrence. |

## Mathematical adjudication

The IV-C condition proxy examined only the left operand and accepted any domain string, constraint node or bound variable. Replaying the historical source identified 14 misses among 58 tagged cases. Five were inequalities, four piecewise expressions, two intervals, one grouped complex membership, one set builder and one ordinary equation. The last case (G_trap12) carries its proposition in the equation itself. Failure of the proxy does not by itself demonstrate a lost condition.

B_trap07 compares the real logarithm of x minus one with x strictly greater than one on one side and x greater than or equal to one on the other. Both expressions require x strictly greater than one. The historical negative label disagrees with effective-domain equivalence. The original label and its mismatch remain in the frozen results. A developer-reviewed reading is recorded separately from independent teacher adjudication.

A newly authored set of 15 cases first exposed one false equivalence and two false refutations, then became development regression evidence. A separate 16-case set was scored after its expectations were fixed. It covers radicals, cancelled poles, branch endpoints, completeness of solutions, complex arithmetic and polynomial identities. A predicate audit separately checks each expected IR obligation against a hand-derived real set and the returned constraint trace. The benchmark distinguishes these results from the much weaker constraint-presence proxy.

## Data governance and evidence

A read-only count on the existing Split v4 snapshot returned 9,350 dev questions and 1,543 validation questions. Formula evidence counts were 78,857 and 12,079 respectively. The persisted formal generation admission sum was zero in both splits. Validation was used only for aggregate bookkeeping. All corpus diagnostics and retrieval fits used dev. External model calls were zero. No final or blind exam was opened.

The frozen 64-query retrieval benchmark has eight families of paraphrases. Relevant items are detected by text predicates on real dev questions. Its historical score divides relevant top-ten hits by the smaller of ten and the number relevant. The reported historical pool score caps at one against that same denominator. A separate top-sixty search can have different candidate depth from a top-ten search. Neither measure establishes true stage-one pool recall for the top-ten request.

The supplementary closed-pool review used six new solve-target queries, with relevance assigned from the visible question and parts before evaluating the ranking. Two repeated versions were removed from twenty dev candidates. Four modes tied at macro Recall@3 of 0.5833. This exercise includes an integration-versus-area-optimisation hard negative and proportion-interval construction versus interpretation. It has no teacher adjudication, small keyword-selected pools and incomplete publisher metadata. A generalization gain on new verified paper families remains unestablished.

The formula handoff is generated locally by `bench_phase4d_first_fault.py`. It compares all 5,600 fixed occurrences to the archived IV-C parser, preserves regressions and recoveries separately, and records the occurrence, paper, page, diagnostic owner, certainty and source evidence requested. Estimated fault attribution is not proof of an upstream error. Raw stems, formula content, question identifiers and the local database are excluded from this report.

## Verified checkpoint results

| Population | Result | Interpretation |
|---|---|---|
| 1,200 real dev self-comparisons | 1,194 proved, 6 incomplete fragments abstained | Reflexivity and completeness checks |
| 151 frozen proof pairs | 142 decisions, 141 matching frozen labels, 9 abstentions | Coverage 94.04%, decided accuracy 99.30%, one FP, zero FN against historical labels |
| Domain-sensitive frozen decisions | 63/64 match | B_trap07 is the single disputed label |
| Frozen wrong-proof and severe-error rates | 1/151 each | Under the historical labels. Each error is counted once |
| 16 separately authored mathematical pairs | 16 decided correctly, zero FP, FN or abstentions | Domain subset 6/6; wrong-proof and severe-error rates 0/16 |
| Condition fidelity | 12/12 individually specified predicates | Exact predicate set, typed obligation and returned trace on the six separately authored domain pairs |
| 58 historically tagged conditions | Legacy indicator 46/58; ledger-aware presence 57/58 | Both are presence measures. Neither tests the entire mathematical pipeline |
| Deterministic mathematical regression | 2,100/2,100 correct decisions; 14/14 security cases blocked | Full existing offline suite |
| Frozen formula parsing | 3,733/5,600 (66.66%), up from 3,682 | Stable development regression |
| Previous paper-disjoint dev sample | 2,016/3,000 (67.20%), up from 1,988 | Previously exposed sample from 347 papers |

Of 1,918 prior failures, 59 now parse and 1,859 still fail. Among the prior successes, 8 now abstain or fail. The first-fault categories for the still-failing historical subset are A_document_extraction_error (1,118), B_structure_format_conversion_error (501), D_math_semantic_error (142), G_evaluation_error (98). Categories with no assignments have count zero.

### Retrieval on the frozen 64 queries

The table uses per-query macro averages. The pool column is ordinary recall of the first sixty fused IDs captured inside the top-ten request. The oracle column caps at ten distinct relevant content hashes in that same pool.

| Configuration | Historical @10 | Standard Recall@10 | Actual pool recall | Pool oracle @10 | nDCG@10 | P50 ms |
|---|---:|---:|---:|---:|---:|---:|
| BM25 | 0.3635 | 0.2303 | 0.5369 | 0.4179 | 0.3183 | 7.93 |
| Dense-SVD | 0.5563 | 0.3131 | 0.7513 | 0.5429 | 0.5123 | 3.94 |
| Typed-MathIR-Only | 0.426 | 0.2713 | 0.4935 | 0.4048 | 0.4116 | 4.21 |
| BM25+Dense | 0.4781 | 0.2827 | 0.6706 | 0.5032 | 0.4376 | 7.83 |
| BM25+Typed-MathIR | 0.4604 | 0.2828 | 0.7515 | 0.5835 | 0.4011 | 9.73 |
| Static-Hybrid-MMR | 0.5333 | 0.3193 | 0.7279 | 0.5666 | 0.5027 | 9.17 |
| Phase4C-Typed-Hybrid-NoMMR | 0.587 | 0.354 | 0.8248 | 0.5999 | 0.5177 | 10.2 |
| Phase4C-Typed-Hybrid+MMR | 0.5839 | 0.3528 | 0.8248 | 0.5999 | 0.5154 | 9.94 |
| Phase4D-Reranker-MMR-False | 0.6307 | 0.3915 | 0.8248 | 0.5999 | 0.5517 | 7.5 |
| Phase4D-Reranker-MMR-True | 0.6307 | 0.3915 | 0.8248 | 0.5999 | 0.5517 | 11.04 |

On the reranker without MMR, the overall ceiling was 0.6071. Pool and distinct-content constraints cost 0.0072 recall points, and ranking within the pool cost 0.2084. MMR's effect is shown in the paired rows. These results use lexical judgments on eight query families.

### Reproducibility and release state

Fresh engine suite: 133 tests passed, 95.17% core coverage. Ruff passed for src, tests and benchmarks. Scientific Python workers used single-threaded BLAS for the heavy replays. A retrieval worker reached about 0.96 GiB resident peak. Sampled available physical memory remained above 11 GiB. These observations are not continuous machine-wide resource measurements.

Parser and proof replay source fingerprint: `9670cf340533d5b519f10343e8ad0fd53caec989cf95246c5d13c76179116b0b`. The only subsequent engine change exposed the IDs of the already-ranked pool for observation. The final ranking replay used `ec55f22a095a308fbd0017ea40dd6f244cf8f21e00790be66d040cdbf013a343`. The local occurrence-level first-fault directory is named `a9db2770513f9b794bb893c3e99631653f26e9ed59ddda479fa61c1d5e287ba2`. All are under the ignored phase4d_checkpoints directory.

Run the IV-C benchmark entry point with stages proofs-ivd, parsing-ivd and p2-ivd. The driver records the source fingerprint and resumes a completed matching stage. Run bench_phase4d_first_fault.py for the row-level handoff, bench_phase4d_proofs.py for the separate proof set and bench_phase4d_judged_retrieval.py with the dev snapshot and local judgments for the closed-pool check.

Engineering checkpoint verified. Production remains HOLD. Unresolved acceptance evidence includes a genuine producer v1.2 lifecycle fixture, independent teacher judgments on fresh paper families, and a larger oracle for end-to-end predicate fidelity. The frozen historical proof-label disagreement remains visible.
