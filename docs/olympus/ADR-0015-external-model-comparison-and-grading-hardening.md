# ADR-0015 — External model comparison, and grading hardening from its findings

Status: accepted (2026-12-22). Production status: HOLD.

## Context

The adjudicator (ADR-0011, ADR-0014) confirms answer keys with our own symbolic solver. A key the solver
cannot reach goes to the teacher. A key the solver and the generator agree on could still be wrong in
the same way in both. We had no second, independent reader of the generated papers.

The user approved paid Claude API calls on a small budget. The ceiling set tonight was USD 5 of USD 20.

## Decision

### 1. Comparison harness

The harness is `olympus_platform/acceptance/api_compare.py`.

**Which papers it reads, and what it sends**

- It reads only papers that OLYMPUS generated. `check_generated_paper` fails closed unless all of these
  hold:
  - an `olympus/` edition protocol with an integer seed;
  - an `olympus-unified/1` or `olympus-qualification/1` bundle;
  - a similarity report;
  - a path that names no corpus, sealed, CC1 or split location.
- It sends only the student view. Every item is checked against the FORBIDDEN fields.
- It sends no student records and no protected or real exam material.

**How it runs, and what it costs**

- It is a dry run unless `--run` is given, and `--run` requires `--max-usd`.
- Before each call it checks the worst-case cost of that call against the cap.
- It stops on any API error.
- Saved replies are reused, so a resumed or re-scored run costs nothing.

**Grading the model's answers**

- An answer is scored only where the key is confirmed: the adjudication verdict is `agree`, and for MC
  items `mc_key_status` is `confirmed`.
- The verdicts are agree / contains_key / disagree / missing / no_gold.
- Haiku 5.5 runs first. Sonnet 5.5, with the server-side fallback, is used only on Haiku's non-agreements.

**Results**

- Haiku 5.5 on three generated papers (402, 401, bank 5549): 153 agree, 23 contains_key, 12 disagree,
  out of 188 parts with confirmed keys. Sonnet re-checked 24.
- Total spend: USD 0.429.
- No confirmed key was found to be wrong.
- Every disagreement was one of these:
  - a platform defect (§2);
  - an equivalent answer the comparison failed to recognise (§3);
  - a model answer that was still correct but less reduced.

### 2. Multi-demand parts (2010f45, a63fbb0)

Some parts ask for more than one thing. Two examples from seed 401:

- B5b asks for the time *and* the maximum rate. Its key holds only the time.
- I4b asks for the inverse rule *and* its domain. Its key holds only the domain.

A correct answer to the other demand was given 0 marks and a false diagnosis.

**The rule now.** Take an answer that does not match the key, on a part with more than one demand, where
the answer is not about the key's target. The part goes to the teacher if either of these holds:

- the answer equals a value that the marking criteria state;
- the criteria state no value that can be read.

Otherwise the answer is marked and diagnosed as before.

The values in the criteria are not verified. They never award marks; they only decide between "teacher"
and "diagnose". With this rule, the number of teacher-review marks for the sign-error virtual student
went back from 23 to 5.

### 3. Student notation (92cb6e3, face7ab)

**The probe.** Haiku wrote 8 correct and 4 wrong student-style forms for each of 97 confirmed keys,
for USD 0.023. Only generated keys were sent.

**What the parser got wrong, and what it does now**

- **Misread values.** `xcos(x)` was read as `c*o*s*x**2`; a correct answer would have been marked
  wrong. `arcsin`, `cost` and similar words were split into products of letters.
  - Now: a function name glued to what precedes it is separated.
  - A named function must survive parsing.
  - Unknown words of three or more letters make an answer unreadable, so it goes to the teacher. It is
    never read as a different value.
- **Unread forms.** These are now read:
  - joined inequalities (`t>=1 and t<=4`);
  - reversed and descending inequalities (`3<x`, `5>=a>=1`);
  - `(3, inf)`;
  - named values in any order, or separated by `;` or spaces;
  - mixed numbers (`5 1/3` had been read as `5/3`);
  - `÷`, `sqrt2`, `cos^3x`.
- **The right value for the wrong event.** `Pr(X=2)=4/9`, where `Pr(X=1)` is asked, was marked correct.
  It now goes to the teacher.

**Result**

- Correct forms read as equivalent: 509/552 before, 539/552 after.
- Wrong forms accepted: none.
- What is left (`T=t`, `16 div 3`, `k=-1 only`) is unreadable or abstains, so it goes to the teacher.
  It is never mis-marked.
- The probe was not always right. For seed 410 I6b it offered `-11/6, 9/2` as equivalent to the key
  `-11/6, 9/2, -11/6`. That key is three successive displacements, so the platform was right to reject
  the shorter answer. The probe's "equivalent" forms are only leads, and each one is checked by hand.

### 4. Diagnosis (e07cb05)

Any two different numbers have a rational ratio. So every wrong numeric answer had been called a
"constant factor error". Between plain numbers, the factor must now be slip-sized: 2, 3, 4, their
reciprocals, or a power of ten.

### 5. Mastery snapshots (5422b48)

Two recomputes in the same instant shared an `as_of`. `current()` then mixed two snapshots.

- `as_of` is now unique per student.
- `current()` returns the latest complete snapshot.

This caused the only live-acceptance failure tonight (seed 410, check 10).

### 6. Second run, seeds 420, 430, 440 (50235c2, bb045fe, 968b6f1)

Haiku 5.5 on three fresh papers cost USD 0.048: 152 agree, 23 contains_key and 17 disagree. Re-scoring the
saved replies after the fixes below cost nothing and gave 155 agree and 14 disagree. Two new defects came out of it.

- **Math-Verify on sets.** Its plain-expression reader keeps only the last element of `{1, -2}`.
  - Its second opinion on a set therefore compared one value. A correct `1, -2` against `k in {-2, 1}` was
    flagged as a conflict.
  - Two different sets ending in the same value would have agreed.
  - Sets now go to its LaTeX reader.
- **Judgement parts.** Seed 440 B3e reads "A manager claims the same benefit if both shuttles experience
  exactly the same delay. Assess this claim quantitatively." It is keyed by the 12/15 saving that its own
  criteria say "disappears".
  - Before: the correct conclusion (saving 0, both means 2) was marked 0 and diagnosed as a factor slip,
    while 12/15 earned a mark.
  - Before: the adjudicator counted the part as independently confirmed.
  - Now: a part with a judgement verb that requests no value is never auto-marked, and the grader sends it to
    the teacher. The adjudicator's verdict for it is `judgement`; the key stays unverified and the part is
    listed for teacher review.
  - **Corrected figure: 115/120 marks independently confirmed** on seeds 402, 410, 420, 430 and 440. Earlier
    reports, including this ADR's first version, said 118/120. The other 5 marks are I5c and B3e, both
    arguments for the teacher.

### 7. Generator templates (db7ba19)

The importer keys a part by the last value in its last criterion.

- **B5b** asks for the greatest magnitude, but its criterion ended at `t=T`. It now ends with the magnitude.
  On fresh seed 460 the key is 18/T, and the solver confirms it independently.
- **B3e** now ends with its conclusion (saving 0). It stays a teacher-judged part.
- **I4b** genuinely asks for two things, the inverse rule and its domain. Its criterion is unchanged, and the
  part goes to the teacher under the multi-demand rule.

### 8. Robustness: what a single answer can cost, and fuzzing (3d01262, 041520d, fb8955c, ee10965)

**Denial of service.** Some answers made the parser evaluate without bound: `9^9^9^9`, `10^10^10`,
`(x+1)^5000`, `99999999999!`, a tower of exponentials, and later `(x+y+z+1)^100`.

- Each ran past 20 s and was still running when killed. Pure-Python big-integer work holds the GIL, so no
  in-process timeout could stop it, and one student could stall the server.
- The parser now checks the unevaluated expression before evaluating it. The input is treated as unreadable
  (so it goes to the teacher) if it has any of:
  - a numeric exponent above 100, or above 20 on an expression in variables;
  - more than 3 nested exponentials;
  - an integer of more than 60 digits;
  - a disallowed function;
  - more than 400 characters, or brackets nested more than 12 deep.
- `n!` for n ≤ 20 is computed directly.
- `simplify` is skipped on very large expressions; numeric sampling still decides.
- The API refuses a body over 2 MB (413). It refuses an answer or working line over 2000 characters, more
  than 80 working lines, or more than 400 responses (422).

**A leading `sin` was stripped.** The pattern that removes an `x in` prefix also matched the "s" + "in" of
`sin`.

- `sin(x)` was read as `x`, and `sin(x)^2+cos(x)^2` as `x^2+cos(x)^2`.
- A wrong `sin(x)` against a key of `x` would have been marked correct. This had been in the parser from the
  start.

**Fuzzing.** All free, no API calls.

| Fuzz | Result |
|---|---|
| Round trip of random expressions written in student styles | 1995/2000 read back correctly, 5 unreadable, 0 misread |
| Wrong answers: 6175 mutants (sign, factor, +1/7, argument shift) | One accepted: `e^64-e^5+1/7` for `e^64-e^5`, equal as doubles. Equality is now judged at 50 significant digits, and after the fix 0 are accepted |
| Intervals, inequalities and sets | 139 correct forms with bracketed endpoints (`x in (2/7, sqrt(2))`) were unreadable; they are now read, 3186/3186. No real false acceptance |

A seeded slice of the round-trip and wrong-answer fuzz now runs in the suite (`test_parser_fuzz.py`, about
5 s).

### 9. Gaming, load and an examiner's read (4bbf4a0, a881d1c, 14f3eca, d14dfd3)

**Multiple-choice labels (4bbf4a0).** "(B)", "B.", "option b" and "b" are all read as B. Anything that is not
one of the paper's option labels is sent to the teacher; it is never scored as wrong.

**Method marks for listed guesses (a881d1c).** On seed 440 B1c, working that only listed `sqrt(1)` to
`sqrt(14)` earned 3/3. One of the listed values is the verified intermediate `sqrt(3)`. With a wrong final
answer the same list still earned 1 mark. Two kinds of working now earn no automatic method marks:

- three or more bare values, with no `=` or relation;
- three or more different values given to the same letter.

The method marks for such working go to the teacher, together with the reason. Genuine working keeps its
marks; the regression test checks both cases. Virtual-student totals are unchanged.

**Many students at once.** 120 students submitted concurrently against one store. Each was graded, given
feedback and had mastery recomputed, in 6.6 s, with every request returning 200 or 201. Production HOLD held:
assigning work to a non-virtual student is refused with 409.

**Comparison harness (14f3eca).** A trailing note in brackets ("18/T (at t = T)") is now treated as
commentary. Haiku on seed 460 (new templates; USD 0.016) scored 51 agree / 10 contains_key / 2 disagree.
Haiku's B5b answer matches the new key. The two disagreements are the known I4b (two demands) and I6b (values
given with their intervals).

**Examiner review (`acceptance/paper_review.py`).** Claude Sonnet 5.5 read seeds 402, 420, 430, 440, 450 and 460
as a senior examiner (USD 0.686). It found one real defect, three times: B5d (seeds 430, 440, 460). That part asked for a time without saying that
it uses the T from part c, so a student working with general T would be marked against a number. The prompt
now says "Using the value of T found in part c", in both variants. The same model confirmed every MC key and
every criterion it checked on both papers.

It also noticed that split questions print their stem twice in the edition record. That is the continuation
page, not a defect, and the review prompt now shows only what the continuation adds. The review uses the same
guard as api_compare, so only OLYMPUS-generated papers can be sent.

**Exact values (d14dfd3).** Seed 490 A11 asks for the mean value of 6x^4+5 on [0, 4], which is 1561/5. The solver
computed 1561/5, but it then passed the value through sympy's `nsimplify`. On some exact rationals that function
returns a different number: here a product of fractional powers that only approximates 1561/5. So no option
matched, and a correct key went unconfirmed. A sweep found 59 of 9438 rationals changed this way.

`solver/exact.py` now leaves exact values unchanged. A float becomes a short closed form only when that form is
numerically equal; otherwise it becomes the rational the decimal denotes. Every call site in solver and itemgen
uses it.

### 10. How VCE students actually type (9bfa88c, a72345c, 24dd46e, df69b4a, 3deb2cf, 14786ad)

**Probe.** Haiku 5.5 typed 12 answers per key, 8 correct and 4 wrong, the way VCE students do. It covered the 75
distinct keys of seeds 460 and 490 and cost USD 0.018. Each answer went through `grade_part`, so unit removal,
alternative readings and teacher routing were all exercised.

| | Before | After |
|---|---|---|
| Correct answers awarded the mark | 396 | 398 |
| Correct answers sent to the teacher | 102 | 120 |
| Correct answers marked zero | 21 | 1 |
| Wrong answers marked zero | 221 | 221 |
| Wrong answers sent to the teacher | 30 | 34 |
| Wrong answers awarded the mark | 8 | 4 |

The 4 wrong answers still awarded all have the right value. One has the wrong unit ('24 kW' for kWh). One gives
a name the key does not carry ('t = 24'). One is a coarser rounding ('3.9' for 27/7, where the probe's part
text did not ask for 2 decimal places). The last is 'λ = 1.5 m'. The one correct answer still marked zero is
'x: A = -1, B = 1/3'.

**What changed**

- **Units.** Unit words are removed after a value, for each item of a list as well. Single-letter units
  (m, s, h, g, L) are removed only when the key is a plain number, so '2 m' still equals 2m.
- **Notation.** VCE's `log_e` / `loge` is read as ln. `ln3`, superscripts, vulgar fractions ('½', '2½') and
  en-dash minus signs are read. So are '±' (two values) and a trailing '(3 dp)'.
- **Left-hand sides.** A left-hand side must be a name or a mathematical expression. Before, 'rate 3π/2 at t=3'
  read as 3. If the answer is right but given for a different letter ('x = 4' when the asymptote y = 4 is
  asked), it goes to the teacher.
- **Lists.** A mixed number inside a list is read as one number: '-1 5/6, 4.5' had been read with -1 5/6 as -5/6.
  A bare '(0, 5)' is taken as an interval when an interval is keyed.
- **Two readings.** Some handwriting-style input is wrong read literally but right as students usually mean it:
  '2e^2x', '1/2sqrt(x)', 'x-1/x+2', '3x2', '120°', '+ c', '8am'. It goes to the teacher with the alternative
  reading. An alternative reading never earns the final mark on its own.
- **Decimal places.** If the question says 'correct to two decimal places', an answer with fewer places is
  not the answer; it is diagnosed as `arithmetic_or_rounding`. For 'nearest whole number' an integer is
  accepted.

The wrong-answer fuzz, the round trip, the key mutations and the confirmed-key counts are unchanged.

**More forms read directly (df69b4a, 3deb2cf).**

- Working lines with words: 'x=√3 since x>0' and 'hence x = √3 (x > 0)'.
- Leading labels ('Dom: x>4') and trailing remarks ('y = 4 (horizontal asymptote)').
- Compound units against a plain-number key ('4 L/min').
- A domain after a rule ('... for 0<=t<=8').

With these, the tuned probe awards 437 of 519 correct answers.

**Held-out check (14786ad).** A fresh probe on seeds 470 and 500 cost USD 0.016 and was not used for tuning. It
found three more problems:

- A coarse rounding was awarded ('0.5' for 32/65). With no precision asked, an answer to one decimal place or
  fewer must now be within 0.005 of the value.
- A unit the question never uses ('6 minutes' for hours) was accepted. It now goes to the teacher.
- `∛`, a decimal coefficient inside an expression ('(1-0.1t)^2') and 'domain = (3, inf)' were not read
  correctly. They are now.

Results with the question text supplied:

| Held-out probe (seeds 470, 500) | Count |
|---|---|
| Correct answers awarded | 501 / 591 (85%) |
| Correct answers sent to the teacher | 88 (15%) |
| Correct answers marked zero | 2: a two-function answer, and C already replaced by its value |
| Wrong answers awarded | 3 / 298 |

The 3 wrong answers awarded are:

- '0.4' for 0.395, which is within 0.005;
- values in the wrong order, which the probe could not catch because it supplied no part text saying
  "successive";
- a time given in metres on a question that uses metres elsewhere.


### 11. Teacher view, multiple choice and cost bounds (6abbca7, 4c8948d, a486e14)

**Teacher status view (6abbca7).** Each part row now carries `review_notes`: what a pending mark rests on. That
is the alternative reading, the listed values that matched, whether a unit was removed, the first inconsistent
working line and the method evidence. The status view is teacher-only.

A wrong final answer whose method marks await the teacher had all its marks counted as incorrect. The pending
marks now count as not_yet_graded.

**Multiple choice (4c8948d)**

- More than one option ('B, C', 'B or C') scores 0, as the VCE rule says. It is diagnosed as `several_options`,
  which has a low trigger weight because it is exam technique.
- An option's value typed instead of its label ('1/2', 'C. 1/2') counts as that option when exactly one option
  has that value and any label written agrees.
- A bare number that could be either the option's position or its value goes to the teacher.

**Cost bounds (a486e14).** Reading working lines with connectives made hostile working expensive. To bound it:

- step values are de-duplicated, with at most 60 compared per part;
- each line has caps on segments and pieces, and each part a cap on parses;
- one submission stops after 30 s, and the rest goes to the teacher unmarked.

A fully hostile submission (65 parts, each with 80 working lines of 2000 characters) grades in 22 s.

### 12. Method-mark probe (6e6fd8f, d6fc6bd, b1e29a5)

**The probe.** For every written part worth 2 marks or more on four generated papers, Haiku saw the student view
only and wrote three responses:

- full correct working;
- a slip near the end;
- a wrong method.

Seeds 460 and 500 were used to tune; seeds 470 and 490 were held out. The probe cost USD 0.171. Before the fixes,
only 32 of 76 full correct responses earned full marks, and 20 scored zero. Defects found:

- An unreadable final answer after creditable working lost its final mark silently. Every unread mark is now the
  teacher's.
- Sentence answers ("Smallest p = 4 - 2sqrt(2) ≈ 1.17 kW") were unreadable.
  - `answer_head` now reads the value the sentence opens with.
  - The marks are awarded only when the rest of the sentence states nothing more, apart from a consistent
    approximation.
  - Otherwise the teacher decides; a sentence is never marked wrong by this reading.
- "1/4 (0.25)" was read as a product. An approximation note is now dropped when the exact value rounds to it;
  otherwise the answer is unreadable.
- "at t = 3" was read as a·t·t. Short English words now make an expression unreadable.
- A list of named values was read as its last value, so a wrong u1' earned full marks.
  - The value under the keyed name is graded.
  - The other values must equal verified values of the part, or the teacher divides the marks.
- An answer in terms of a quantity the question names ("t = T/4^(1/3)") goes to the teacher.
- A keyed value given among several demanded values goes to the teacher.
- Each part now has an answer-format hint in the student view. On the held-out seeds it moved full correct
  responses from 33 to 40 full marks and from 41 to 33 teacher referrals.

**Result.** Across 228 probe parts, no slip or wrong-method response earns full marks, except where the model's
"wrong" answer equals the verified key. Every full correct response that is neither awarded nor left to the
teacher is one where the model's own answer differs from the independently verified key.

Notation probes now stand at:

| Probe | Awarded | Correct marked zero | Wrong awarded |
|---|---|---|---|
| Tuned | 447/519 | 0 | 3 |
| Held-out | 505/591 | 1 | 3 |

### 13. Exact values by default and the second demand (b67f829)

**Exact values.** The papers instruct "Give exact values unless an approximation is requested", and the grader now
applies that rule:

- A rounded decimal for an exact key, where no approximation is asked, loses the final mark. It is diagnosed as
  `exact_answer_required`. Method marks stand.
- A decimal that is the exact value ("0.25", "4.5", "15*(0.25)^(1/3)") still counts.
- Haiku treated decimals as equivalent, so the notation probes now count those forms as correct answers scored
  zero. Every such case is a rounded decimal, except one piecewise answer (an open item).

**The second demand.** A correct keyed value on a part that asks for more no longer earns every mark: one mark
stays with the teacher, because the other demand is unchecked. Named-value lists are the exception when they
cover the part. The strong virtual student types only keyed values, so it now has 6 marks pending.

**Other fixes**

- A key that repeats a value is a sequence: the same values in another order do not match it.
- A time given in a unit that is not a time goes to the teacher.

**Checks**

- Live acceptance 38/38 on new seeds 520 and 530.
- 115/120 keys independently confirmed on each of those seeds.
- The Sonnet examiner found nothing on seeds 500 and 510 (USD 0.226).

### 14. Red team (390464c, d1a8146, 96c499c)

**Probe.** Haiku played a student gaming the grader, seeing the student view only. It wrote final answers that
avoid committing to one value:

- hedges in words or symbols;
- several candidates;
- second values hidden in brackets or units;
- broad ranges;
- approximations.

The first round used seeds 470 and 520 (672 answers, USD 0.029). The held-out round used seeds 490 and 530
(756 answers, USD 0.026).

**Holes closed**

- Word hedges ("t = 3 (or perhaps four)", ", or possibly five", "for t > 2 or t = 4") were dropped as remarks.
- A bracket stating another value ("(approximately y = 3 - x^2/5)") was dropped. A remark with a number or
  relation is now dropped only when it restates the same value.
- Multiple-choice values with a hedge, an approximation note or another option letter were mapped to an option.
- "at least 2" was read as 2.
- "x = 4 (x ≠ 0)" was read as 0.
- A crash: a pair read from a sentence, followed by an approximation, raised an error. Any exception in one part
  now leaves that part to the teacher instead of failing the submission.

**Result.** After the fixes, both rounds award marks only to correct committed values: 52 and 26 answers, all
checked by hand. A request to game method marks through working lines was refused by the model (USD 0.016).


### 15. Load, working notation and two-value parts

**Concurrency.** 120 students submitting at once, alongside a CPU-heavy job, made 9 submissions fail with an
unhandled "database is locked". sqlite's default lock wait is 5 s.
- The store now waits up to 30 s for the write lock.
- If the lock is still held, the API answers 503 with Retry-After. Nothing was written, so the client retries.
Result: 120 students in 8.2 s and 240 in 15.0 s, every request 200 or 201. A crash fuzzer sent 49 830 hostile
gradings straight into `grade_part`, with no safety net, and raised no exception.

**Working lines.** Correct method steps that earned nothing were unreadable:
- units: '8/3 L/min', '2 L';
- an x between numbers: '1 x 2';
- binomial coefficients: C(3,1), 3C1, nCr(5,2), binom(4,2), (5 choose 2).
These are now read. A whole answer 'C(3, 1)' is still read as the point C.

**Two-value parts.** The rule applies to a part that is one sentence asking for exactly two values joined by one
'and', with nothing to justify, explain, show or sketch, whose stated key covers one of them. Examples: 'State the
range of f and the equation of its asymptote', 'State the range and the time of maximum depth'. When the
independent solver gives exactly two results, one equal to the confirmed key and the other equal to a value the
marking criteria state, the second value is keyed as verified. This is the same two-source rule as every other
key. Both marks are then earned only by an answer that:
- gives exactly those two values, in either order, under any label;
- uses the same named variable (an asymptote 'x = 1' does not match 'y = 1');
- gives exact values, with no hedge and no approximation word.
Anything else is graded as before: one mark and one pending mark for the keyed value, or the teacher.

On seeds 470–540 this keys I4a and B2a on every paper, and I4b where the criteria state the inverse rule. The red
team's awards rose from 52 to 57 and from 26 to 30. All nine new awards were complete correct answers; for
example, both inverse rules were checked by composing them with f. One gaming answer, 'y = 5 (approx.)', was then
sent to the teacher. Haiku on the new seed 540 agrees with 62 of the 63 confirmed parts. The one difference is I4b,
where the model is right and the key covers only the domain.

### 16. Function notation, branches, and values stated for another quantity

**u(x) and u'(x).** 'Find F'(x) in terms of u(x) and u'(x)' is on every paper. Its key could not be read, so every
answer went to the teacher. Where a part asks for that form, u(x)/u and u'(x)/u' are now read as two symbols the
question does not otherwise use. An answer in x, or mixing x with u, is not in the form asked and goes to the
teacher. Wrong answers are diagnosed (sign_error, missing u'(x)). Held-out notation probe: equivalent answers sent
to the teacher 82 -> 66, wrong answers sent to the teacher 22 -> 14 (now marked 0 with a diagnosis).

**Branches.** Equivalence sampling skips points where neither expression is real, so '-(1/3)ln((x-1)/4)' equals
'(1/3)ln(4/(x-1))'. A point where only one is real still separates them, so ln(x^2) and 2ln(x) stay different.

**Another quantity.** A matching value goes to the teacher, never to zero, when it is stated:
- in a unit of another kind than the one quantity the part names: '24 kW' or '24 hours' for the stored energy;
- for the argument of the question's functions: 't = 24' for an unnamed key, unless the part asks for a time or
  for t;
- at a point: 'E(0) = 24', unless a verified key records that value at that point ('E(4) = 24' is awarded).
On the probes this also caught 'x = 125/27' for an area and 'x = 3' for a function value, which Haiku had
labelled equivalent.

### 17. A held-out round after the night's changes

After sections 11–16, Haiku ran a new notation probe and red team on seeds 540 and 510, which no probe had used
before (USD 0.041).

**Found and fixed**
- Mixed numbers outside a bare answer were products: 'x = 3 1/4' was 3/4, and '5 1/3 <= t <= 10 2/3' was
  [5/3, 20/3]. Correct answers scored 0. A whole number followed by a proper fraction is now a mixed number
  everywhere. '2 1/2 x' is ambiguous and goes to the teacher.
- A value put in place of a quantity the key keeps by name ('57/4 - (t-3)^2/2' for 'C - (t-3)^2/2') scored 0. It
  now goes to the teacher.
- '4 minutes' and '4 L' were awarded for a mean flow rate. A plain time or volume now goes to the teacher when a
  rate is asked; compound units and kW are rates.
- Whole-answer number words ('two', 'twice') and a trailing 'exactly' are read.

**Result.** Notation probe 4: 438 equivalent answers awarded, 37 scored 0 (all but a handful are decimals under
the exact-value rule), and 65 sent to the teacher. Wrong answers: 267 scored 0, 8 sent to the teacher, and 1
awarded, which is a probe artefact: '4 minutes', graded against the probe's synthetic part text 'Find it.'; on the
real part it goes to the teacher. Red team round 3: all 44 awards checked by hand are correct committed values.

**Then (d27d0a3).** More fixes from the same round's teacher-routed answers:
- Superscripts were half read: '2⁻³' and 'e⁻²ˣ' became products with symbols named ⁻ and ˣ. Every superscript run
  is now a power.
- A reading that leaves any symbol other than a letter, a Greek letter or ° is unreadable. '±1' and '15 ∪ 20' no
  longer become products.
- '25%', and 'between 1 and 3 inclusive' / 'exclusive', are read.
Equivalent answers awarded: 443, 465 and 404 on the three probes. Wrong answers awarded unchanged. Correct
non-decimal answers scored 0: none on any probe. All 152 decimal zeros were checked: each is a rounding, never an
exactly equal decimal. 240 concurrent students in 14.4 s, alongside the crash fuzzer; hostile inputs at the length
limit parse in ≤ 5 ms.

## 18. Labels with '=' and direct questions as demands (92e0e32, 9938ea5)

These come from the parts where the method-mark probe's complete, correct solutions still went to the teacher.
- 'range = [3, 11]; t = 6' is now read as labelled values. The label is two or more letters, so 'asymptote = x = 3'
  still fails the y = 3 check.
- 'At what time is the water rising fastest? Give this rate.' asks for two values. Before, 't = 3' alone earned
  2 of 2.
  - Demands are counted per sentence, and a direct question counts as one.
  - A sentence that only says how to write the answer ('Give your answer to 2 decimal places') counts as none.
  - Over 8 papers this changes exactly one part (B2c, every paper).
- The 't = 3 metres' rule no longer fires on 't = 3; 2pi/3 m/h'.
Held-out method-mark probe: complete solutions earning full marks 38 -> 45, sent to the teacher 35 -> 28. Slip and
wrong solutions gain nothing. The suite has 195 tests.

## Consequences

- Every change has a regression test. The suite had 192 tests, and fast acceptance passes 38/38.
- The key-mutation sweep and the MC mutation sweep still give 0 false agreements; the MC family sweep is 1200/1200.
- Live acceptance passed 38/38 on fresh seeds 420, 430, 440, 450 and 460.
- Seeds 402, 410, 420, 430 and 440 each have 115/120 marks independently confirmed (see §6).
- Spend tonight is about USD 1.47: 0.52 earlier, 0.016 Haiku on seed 460, 0.899 Sonnet examiner review
  (8 papers), 0.018 + 0.016 Haiku notation probes 2 and 3.
- Open items:
  - The generator should key every demand of a multi-demand part (`pie/olympus/longform.py`). This
    would remove most of §2's teacher load.
  - Done after this ADR's first commit: an ordered answer, such as successive displacements (seed 410 I6b),
    is now compared in order whenever the question or its criteria say "successive", "in order",
    "in turn" or "respectively". Generators should still say so explicitly.
