# Formula occurrence evidence consumed by MIE

The current producer contract is a proposal. The consumer accepts optional fields on a formula inside a dev question record. Omitted fields remain compatible with v1.1. The local consumer tests use synthetic payloads.

| Producer field | Consumer behavior |
|---|---|
| `formula_id`, `occurrence_id`, `source_anchor` | Retains the legacy ID alongside the optional stable occurrence and anchor. |
| `content_fingerprint`, `bound_content_fingerprint` | A prior binding with a missing or different current fingerprint marks the evidence stale. |
| `extraction`, `localisation`, `candidates[]` | Retains extraction metadata, source localization and alternate readings. Candidate evidence includes producer metadata, supplied glyph verification and spatial bounds. The consumer computes its own structural fingerprint from its IR when available. |
| `uncertainty`, `selected.reason` | A conflict or an explicit unselected candidate blocks formal use of the occurrence. Agreement of lowered candidates supplies structural evidence only. |
| `revoked`, `revocation.reason`, `superseded_by_occurrence_id` | Marks this formula inactive. Both the evaluation ledger and question admission block formal use even when the question carries earlier verified evidence. |
| `supersedes_occurrence_id` | Records a reference from the new occurrence to the prior occurrence. Cross-record retraction from a replacement-only event still requires a producer lifecycle fixture and reconciliation semantics. |

A real integration run requires a Split v4 dev export containing the original occurrence and a producer revision, the expected identity and fingerprint relationships, candidate proof material and terminal revocation state. Relevant source material stays local. Commercial acceptance remains on hold.
