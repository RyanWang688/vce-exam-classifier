# OMNIVISION: RV1-dev round 1 (development only)

Date: 2026-12-18. Production status: **HOLD**. This is a development run. It is not the independent acceptance test, and none of its numbers may be quoted as acceptance results.

## 1. What ran

**Benchmark.** RV1-dev: 35 real VCE papers from CC1 Dev, read through `project('TITAN')` with SHA checks.
- 20 native PDFs, 8 Word files and 7 scans.
- 491 source pages; 672 rendered pages once the Word files are converted to PDF.
- Split file sha256 `40fc4001…88ce1`.

**Systems (7)**, all run serially on one RTX 3070 Laptop GPU (8 GB):
- original TITAN (`T`);
- official PaddleOCR-VL pipeline;
- MinerU 2.5 Pro;
- Docling;
- Pix2Text;
- ABSOLUTE reader P\*;
- ABSOLUTE fused output F.

**Network isolation.** Every third-party run used `netguard`. Apart from the guard's own self-test (93.184.216.34:80), the only blocked connections were Pix2Text's DNS probes (1.1.1.1, 8.8.8.8, 223.5.5.5). Nothing was uploaded.

**Code hashes** are in `out-rv1dev/code-sha.txt` (paddle_reader v5 `3a99dc59…`, fuse `cc07ae2e…`).

**Failures stay in the denominator.** TITAN produced no output for 1 of 35 papers (`277b487d`); it counts as 0. All other systems returned output for 35 of 35.

**Protocol deviations, recorded as required:**
1. **Scorer hung on long lines.** The first scoring run stalled on outputs with single lines of 60k+ characters (large HTML tables):
   - `rv1_truth.FURN` was rewritten as a linear matcher; on all 73,554 output lines it gives the same result as v1 (0 differences);
   - `score_t1.HEADWRAP` now uses possessive quantifiers; on all 109,789 lines it gives the same result (0 differences).

   The scoring rules are unchanged.
2. **Memory peak above the earlier ceiling.** System RAM peaked at **28.4 GB** during the TITAN stage, higher than the 23.4 GB recorded earlier. No other agent's heavy job was running at the same time. Later runs must stay serial and watch this.

## 2. Main finding: the tier-1 content truth cannot measure maths

The charter's T1 rule compares each question's text with the PDF text layer or the Word XML, as alnum trigrams. This round shows that **this truth leaves out most of the maths**:

- **Native PDFs.** The text layer scatters or drops maths glyphs: superscripts, subscripts, fractions and piecewise braces.
  - Truth example: `solve2log1log1322xxforx`.
  - Printed question: "solve 2 log₂(x−1) − log₂(x+1) = 3 for x".
  - A system that reads the maths correctly is penalised on both recall and precision.
- **Word files.** In 7 of the 8 files the equations are MathType OLE objects, with 0 OMML apart from 3 instances in one file. The XML truth therefore holds **no maths at all**.
  - Docling reads the same XML and drops the same equations, so it scores 135/140 "agreement" on Word.
  - That is the charter's forbidden case: two readings with a shared failure mode agreeing with each other.

**Conclusion.** On this benchmark, T1 content agreement measures how closely a system resembles the truth source, not how accurate it is. **It cannot rank systems, and it cannot serve as the whole-question accuracy criterion (a) in the charter.** The table below is kept for the record only and must not be read as accuracy.

## 3. Results for the record

**Questions located.** A question counts as located if its `Question N` header is found under the same section rule as the truth. This metric stays valid.

| System | Native located (of 295) | Word located (of 154) | Extra ids (native) | Scan headers found (7 docs) | T1 content "agreement" (record only, invalid) native / Word | Time | Peak GPU |
|---|---|---|---|---|---|---|---|
| TITAN | 272 | 154 | 34 | 178 | 44/286 · 33/140 | 202 s total | — |
| Paddle official | **295** | 149 | 22 | 180 | 55 · 34 | 18,380 s (27 s/page) | 6.3 GB |
| MinerU | 294 | **154** | 17 | 178 | 49 · 51 | **1,864 s** | not measured (llama.cpp) |
| Docling | 293 | **154** | 20 | 176 | 72 · 135\* | 5,498 s | 3.9 GB |
| Pix2Text | 6 | 38 | 2 | 88 | 0 · 1 | 13,154 s | not measured (ORT) |
| ABSOLUTE P\* | 286 | **154** | 24 | 130 | 58 · 30 | about 5 h for both passes, shared with F | 6.3 GB |
| ABSOLUTE F | 288 | **154** | 75 | 230 | 60 · 30 | as above | as above |

\* This is the shared-failure-mode effect from §2. It is not accuracy.

**About "extra ids".** Most of them are **defects in the truth, not in the systems**:
- 5 native papers have no question structure in their text layer.
- `fcbb009e`'s text layer is missing Q1, Q10 and others, so several systems correctly report questions that the truth lacks.

The extra-ids column is only meaningful on papers whose truth chain is contiguous.

## 4. Defects found (real, from inspected examples)

1. **Pix2Text fails outright on real papers.**
   - Text is garbled, e.g. "Coscr therelaion" and "Anangntntenreredan".
   - On one 21-page paper it found 1 `Question` header.
   - This is not a scorer artefact. It drops out of the main competition.
2. **ABSOLUTE F swallows sections on 2 papers (`f2e98bc5`, `87a79d6c`).**
   - The bank has 22 questions. Q9 (`f2e98bc5`) or Q6 (`87a79d6c`) contains, as one text blob, the rest of Section A *and the whole of Section B*. Section B has no question entries of its own.
   - The scorer re-reads the headers inside that text, which flatters F's located count. Whole-paper completeness on these two papers really is missing Section B.
   - All the affected questions were quarantined, so **this did not cause a silent error**.
   - In `87a79d6c`, questions 7–22 also have string `question_number` values where questions 1–6 have integers (an inconsistent type).
3. **Official Paddle merges Word questions.** On one Word paper (`b8e41340`), Q5 swallowed the questions after it. It located 149 of 154 Word questions.
4. **TITAN.** No output on 1 paper; fewer native questions located (272 of 295).

## 5. ABSOLUTE F auto-accept on RV1-dev

F auto-accepted **15 questions**: 0 scans, 5 native, 10 Word. **Scan auto-accept is 0 of 7 papers.**

Ten of the 15 match the truth at recall ≥ 0.94. The other 5 have recall 0.52–0.84:
- `6aafdc0b` Q2;
- `c73330b8` Q2 and Q4;
- `f46185c5` Q3;
- `125118c9` Q5.

All 5 low scores come from the text-layer maths scattering described in §2. F's text reads plausibly and fits the question. **However, none of these 5 has yet been checked against the original page image.** Until that check is done they count as "unverified". They must not be counted as "correct", and they must not be described as verified question by question.

## 6. Consequences for OMNIVISION

1. **Fix the truth before going further.** Tier-1 content truth may only be used for a question when the source verifiably contains all of that question's printed content. Two candidate criteria, to be pre-registered before use:
   - **Native PDFs (ink-complete):** render the page, mask the text-layer glyph boxes, and require near-zero leftover ink in the question region, excluding figures detected by layout.
   - **Word files:** all equations are OMML, with no OLE or image equations.

   Questions that fail these criteria need T2 truth (adjudicated against the page, with user audit) or do not count as truth. Either way they stay in the denominator as "no truth".
2. **Pix2Text drops out.** The remaining competitors for the A and B paths are official Paddle, MinerU and Docling.
   - MinerU is about 10× faster than official Paddle and locates as many questions, which makes it the strongest candidate for an independent second reader.
   - Its independence from Paddle (different VLM, different layout weights) still has to be measured from how often the two fail together.
3. **Fix F's section-swallow defect** (structure, not content). Pre-register the fix before validation.
4. **Scans remain the open problem.** Auto-accept is 0 of 7, and there is no objective scan truth yet. T2 adjudication of the 7 dev scans is the next measurement.

## 7. Evidence

Stored in `D:\workshop\vce-evidence\omnivision-2026-12-17\rv1dev-r1\`, registered as research asset `omnivision-rv1dev-r1`. Outputs contain protected text and are never committed.
- `score-rv1dev.json`;
- `rv1dev.log`;
- `code-sha.txt`;
- all 7 systems' outputs;
- the ABSOLUTE banks.

## 8. Follow-up the same day: fixing the truth (amendments A1–A3)

Full record: charter §8–§13 and the evidence directories `a1-audit/` and `a3-audit/`.

| Amendment | Change | Result |
|---|---|---|
| A1 | Eligibility = ink-complete (native) / no embedded objects (Word); order-free char-multiset metric | **Failed audit.** Truth text was still cut by text-layer stream order, so maths landed in other questions (2 confirmed on page images, 8 evident from the truth text) |
| A2 | Assign characters to questions by position; single-char-box coverage rule | **Unusable.** Its uncalibrated 4× area rule left 0/295 native questions eligible |
| A3 | A2 with the A1 coverage rule | **Failed audit.** 4 audited questions matched the page exactly; 2 included footers that carry page numbers and the side-bar text "DO NOT WRITE IN THIS AREA" |

**Outcome.** As pre-committed, the tier-1 content truth is no longer amended on RV1-dev, and content accuracy is measured only by T2. All A1, A2 and A3 content numbers are void.

**Findings that remain valid:**
- **Geometric assignment works.** Truth built by assigning characters to questions by position matched the page character for character wherever no furniture was present.
- **ABSOLUTE F has a silent-error class on real papers.** Of its 15 auto-accepted questions:
  - 4 of the 5 page-checked ones carry footer or page-number text inside the question (their maths is correct in all 5);
  - an objective scan finds header/footer strings in 6 of the 15, and a trailing lone digit, probably a page number, in 6 more.

## 9. T2-dev: adjudicated scan results (charter §14)

**Status.** These are Claude-adjudicated references, not a human gold standard. This is a development measurement, not acceptance. The user audit is pending.

### Design
- **Sample.** 7 dev scans, 2 seeded pages each, 14 pages in total. Two draws had no question header (a formula sheet and a continuation page); each was replaced by the next page in the seeded order, as §14.1 requires.
- **References.** 25 questions, 8 of them with figures, transcribed blind. None was marked uncertain.
- **Freeze.** The references hold protected text, so the SHA-256 manifest was committed instead of the references themselves (`5139135`), before any system output for these scans was opened. This is a deviation from the wording of §14.2.
  - The commit message says 24 questions; the correct count is 25.

### Results

All 25 questions stay in every denominator.

| System | Located | Whole-question agreement | With figure | Marks correct | Auto-accepted (errors) |
|---|---|---|---|---|---|
| MinerU | 25 | **19/25** | 6/8 | — | — |
| Paddle official | 22 | 15/25 | 7/8 | — | — |
| Docling | 25 | 13/25 | 6/8 | — | — |
| ABSOLUTE F | 19 | 8/25 | 1/8 | 4/4 | 0 |
| ABSOLUTE P\* | 11 | 7/25 | 1/8 | — | 0 |
| TITAN | 25 | 1/25 | 0/8 | 8/9 | 0 |
| Pix2Text | 14 | 0/25 | 0/8 | — | — |

### Checking the disagreements

Every disagreement was inspected as a character difference. Most are genuine reading errors:

- **MinerU**
  - Leaked its own instruction/reasoning text into a question: "…according to rule 2 such lines must be ignored by the ocr… the corrected ocr text is…". This is invented content that is not on the page, a silent-hallucination risk.
  - Garbled one question (`83e87c` Q6).
- **Paddle official**
  - Duplicated lines in 3 questions.
  - Missed 3 question headers.
- **Docling**
  - Dropped fraction-valued options (`f0057b` Q7–9).
- **TITAN (Tesseract)** loses most of the maths.
- **ABSOLUTE P\* and F**
  - Many scan questions are missing.
  - Two questions were merged with neighbours (P = 0.06–0.17).

**Scorer-segmentation artefacts.** Two questions are the last of their numbering sequence: `a0ac5e` Q5 and `16d9ad` Q5. Every system that transcribed the following formula sheet or answer sheet gets that text attributed to the question, so P is about 0.1–0.5 for all of them. Under the pre-registered rule these still count as disagreements. For any system, at most 23 of the 25 questions can therefore agree.

### Implications
- **MinerU and official Paddle have different failure patterns on scans.** That makes them the candidate pair for the A and B readers: 13 questions are correct for both, 6 only for MinerU, 2 only for Paddle, and 4 for neither.
- **Neither output may be auto-accepted on its own.** The MinerU prompt leak is exactly the kind of fluent, invented text that a [V] ink-verifier must catch.
- **Scan auto-accept remains 0** for every bank system.

**User audit.** Three questions were drawn with seed `t2dev-audit`; the packet is `t2dev/user-audit.html` in the evidence directory. The result will be reported separately.

**User audit status: `PENDING_HUMAN_REVIEW`** (2026-12-18). On the user's instruction, the 3 audit items are deferred so that development is not blocked. Until the audit is done, T2-dev is a **provisional development reference only**. It is not a human gold standard and is not independent evidence for production admission. Production status: HOLD.
