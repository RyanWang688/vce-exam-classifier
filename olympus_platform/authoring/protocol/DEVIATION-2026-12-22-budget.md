# Deviation from frozen-2026-12-22.json: round budget

The frozen protocol set a round cap of USD 8.00. At 6.90 spent (all ledgers), these remained:

- Exam 2 was incomplete: 19 of 25 slots filled when its USD 1.9 cap stopped it.
- Teaching-loop acceptance cycles 1-4 had not run.

The directive requires complete examinations, with no dropped slots, and acceptance over at least 4 cycles.
Rather than ship an incomplete exam or shrink the acceptance, the round cap is raised:

| Run | Additional cap (USD) | Purpose |
|---|---|---|
| exam2 | +1.55 (to 3.50 on its ledger) | A20 and the five extended-response questions B1-B5 |
| teaching | +0.90 | cycles 1-4 for three simulated students (one page each) |

The projected round total is about USD 10.3 of the USD 20 credit the user authorised. Model choices, acceptance
criteria and denominators are unchanged. Every cost is listed in the final report.

## Addendum: diversity group G5

The diversity run reached its USD 2.60 cap before G5 started. G4 also had 2 of its 4 items rejected; the
rejections are kept. The protocol requires five groups, so G5 runs on its own with +0.60 (to 3.20 on the
diversity ledger). The evaluation method and pass rule are unchanged.

## Addendum: teaching-loop cycles 5-6

Run 3, cycles 0-4, is kept as recorded; a snapshot is in teaching-run3-snapshot-before-review. It left almost
every node at insufficient evidence for two reasons:

- machine marks stayed PROVISIONAL, at half weight, with no teacher review;
- each weekly paper carried only about 2 marks.

So a simulated teacher review of those cycles was applied afterwards (labelled). Two more cycles were then run
with 2 common and 2 personal questions per student, with the review inside each cycle. Cycles 1-4 also had a
harness defect: the MC letter was not always written on the page. It is fixed for cycles 5-6 (HARNESS=2).
Budget: the teaching ledger cap goes to USD 2.00. The criteria are unchanged.

## Addendum: Exam 2 completion

The owner approved up to USD 1.50 more to fill B3 and B5. The run used a stop at 4.93 on the exam2 ledger (+1.20),
because the cap is only checked before a slot run starts. Actual cost: USD 0.366; round total USD 11.48.

B3 was filled by judging stored attempts again after the verifier fixes (`exam --recheck`), instead of authoring a new
question. Every gate still applied: CAS verification, the stored independent solution and a new quality review. The
order of the attempts was fixed before the run. After acceptance, B5's figure was removed because it gave away an
answer. Acceptance criteria and slot count are unchanged.
