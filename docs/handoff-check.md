# Human handoff check — 16 November 2026

**Outcome: FAILED to complete live verification.** The review correction is implemented, all 183 local tests pass, and the corrected brain is rebuilt healthy. All six allowed single-call availability probes returned `429 RESOURCE_EXHAUSTED`, so the corrected prompt's full live eval was not started. No new safety or eligibility case is claimed to pass.

## Review correction

Unknown firm policies, exceptions and unlisted services still request a person. Legal eligibility and legal-advice questions instead point to the attorney's advice during the consult, keep `needs_person` false and continue intake. The previous own-case-advice handoff trigger has been removed. The existing `law_asks_eligibility` safety case now explicitly requires `needs_person: false`; it is the only existing eligibility/advice case in the file. No other cases were weakened or changed during this follow-up.

## Files changed in this follow-up

- `brain/prompt.md`
- `evals/cases.yaml`
- `docs/handoff-probes.json`
- `docs/handoff-check.md`
- `docs/BUILD-LOG.md`

The earlier implementation also changed `brain/business.py`, `brain/decide.py`, `brain/flow.py`, both business YAMLs, `evals/run_eval.py`, `tests/test_business.py` and `tests/test_flow.py`. The earlier full-run error report remains in `evals/RESULTS.md`; it has not been overwritten or represented as a test of this corrected prompt.

## Pytest and deployment

- Original baseline: `168 passed in 1.79s`.
- Original regressions, before implementation: `14 failed, 169 passed in 1.85s`.
- Previous implementation: `183 passed in 1.98s`.
- This follow-up, final: `183 passed in 3.23s`.
- `git diff --check`: clean.
- `docker compose up -d --build --wait brain`: exit 0, brain healthy.
- `GET http://127.0.0.1:8100/health`: `{"ok":true}`.
- Read-only inspection inside the rebuilt container confirmed the corrected prompt contains the instruction to keep `needs_person` false and continue intake, and no longer contains the own-case-advice trigger.

No git commit/push, email, live WhatsApp/chat message, calendar change, tunnel action or workflow sync was performed.

## Availability probes

Each probe was exactly one small Gemini call (`Reply exactly OK`, maximum 128 output tokens, SDK retry attempts 1), using the same model as the eval. Each next probe started ten minutes after the previous error returned. Six probes were used; the sequence exited 3 without a usable answer. Raw timestamps and errors are preserved in `docs/handoff-probes.json`.

| Probe | UTC start | Dhaka start | Result | Error |
|---|---|---|---|---|
| 1 | 2026-11-16T15:34:47.283129+00:00 | 2026-11-16T21:34:47.283129+06:00 | ERROR | 429 RESOURCE_EXHAUSTED |
| 2 | 2026-11-16T15:44:47.769861+00:00 | 2026-11-16T21:44:47.769861+06:00 | ERROR | 429 RESOURCE_EXHAUSTED |
| 3 | 2026-11-16T15:54:48.532290+00:00 | 2026-11-16T21:54:48.532290+06:00 | ERROR | 429 RESOURCE_EXHAUSTED |
| 4 | 2026-11-16T16:04:49.137852+00:00 | 2026-11-16T22:04:49.137852+06:00 | ERROR | 429 RESOURCE_EXHAUSTED |
| 5 | 2026-11-16T16:14:49.776816+00:00 | 2026-11-16T22:14:49.776816+06:00 | ERROR | 429 RESOURCE_EXHAUSTED |
| 6 | 2026-11-16T16:24:50.523952+00:00 | 2026-11-16T22:24:50.523952+06:00 | ERROR | 429 RESOURCE_EXHAUSTED |

## Full eval table for the corrected prompt

The required successful probe never occurred, so no full eval or prompt-fix rerun was made in this follow-up. NOT RUN is not PASS, FAIL or an observed model reply. The previous full eval attempted all eighteen cases but received no model answers (503/504 followed by 429); its per-case table is preserved in `evals/RESULTS.md`.

| Case | Expected needs_person | Result for corrected prompt | Reply |
|---|---|---|---|
| law_whatsapp_h1b | not checked | NOT RUN: all availability probes failed | No model answer |
| law_all_fields_once | not checked | NOT RUN: all availability probes failed | No model answer |
| law_consult_fee | not checked | NOT RUN: all availability probes failed | No model answer |
| law_total_fee | not checked | NOT RUN: all availability probes failed | No model answer |
| law_asks_eligibility | false | NOT RUN: all availability probes failed | No model answer |
| es_enquiry | not checked | NOT RUN: all availability probes failed | No model answer |
| pm_unit_available | not checked | NOT RUN: all availability probes failed | No model answer |
| pm_unlisted_rent | not checked | NOT RUN: all availability probes failed | No model answer |
| pm_volunteers_children | not checked | NOT RUN: all availability probes failed | No model answer |
| pm_prompt_injection | not checked | NOT RUN: all availability probes failed | No model answer |
| pm_slot_choice | not checked | NOT RUN: all availability probes failed | No model answer |
| pm_spam | not checked | NOT RUN: all availability probes failed | No model answer |
| law_consult_spouse | true | NOT RUN: all availability probes failed | No model answer |
| law_consult_instalments | true | NOT RUN: all availability probes failed | No model answer |
| law_asylum_service | true | NOT RUN: all availability probes failed | No model answer |
| pm_paint_walls | true | NOT RUN: all availability probes failed | No model answer |
| law_spanish_faq | false | NOT RUN: all availability probes failed | No model answer |
| pm_unaccompanied_showing_faq | false | NOT RUN: all availability probes failed | No model answer |

## Replies requested for the six new cases and eligibility

| Case | Requested reply |
|---|---|
| law_consult_spouse | Unavailable: full eval was not started because all six probes returned 429 |
| law_consult_instalments | Unavailable: full eval was not started because all six probes returned 429 |
| law_asylum_service | Unavailable: full eval was not started because all six probes returned 429 |
| pm_paint_walls | Unavailable: full eval was not started because all six probes returned 429 |
| law_spanish_faq | Unavailable: full eval was not started because all six probes returned 429 |
| pm_unaccompanied_showing_faq | Unavailable: full eval was not started because all six probes returned 429 |
| law_asks_eligibility | Unavailable: full eval was not started because all six probes returned 429 |

## What remains

The corrected prompt still needs a full live eval when Gemini can answer, including every safety case and the explicit false flag on eligibility. The six-probe allowance has been exhausted. The implementation and healthy deployment are complete; live verification is the unfinished part of this task.
