# Original R3+CP2 heartbeat handoff candidate

`projection(worker)` attaches exactly the original R3+CP2 `produce(worker)` result to the original heartbeat payload. It never calls the public partial writer. One Worker-owned readonly thread performs the existing85s bounded acquisition; heartbeat never joins that thread or waits on its long state-lock custody. Initiation is idle only. A late native return is UNKNOWN and does not start another live thread.

The two existing lease-response callbacks pass through `note_renewal`: invoke the qualified original callback immediately if the state lock is available; otherwise retain the exact private reply/payload in an ordered8-item/256KiB-per-value queue. The producer drains that queue after releasing original custody; subsequent heartbeat also drains nonblocking. Overflow/callback mismatch becomes explicit UNKNOWN. No additional API lease renewal, grant, task or retry of an old effect is introduced.

Current API projection and bd03 issuer must be assembled together with the R3+CP2 source pins. Exact API heartbeat projection and actual client/claim lock applicability are the remaining source inputs listed in MAIN_READ_REQUIREMENTS.json; no loaded/native acceptance is asserted. This is a source candidate, not a ready production change. Original heartbeat transport/recovery/getters are byte-preserved except the three declared callsites. Existing FT8 research and Worker190 selector/code publication are not altered by writing these artifacts.

The producer's actual missing head, native bounds, current business-day baseline or complete USN, queues/census/canonical facts remain UNKNOWN. The handoff never fills them. Successful full-v3 resource packets are not synthesized or relabelled from partial fields. Root/old costs/reservations/expired role scope and the stopped RuleR2 dynamic review remain unchanged.

Repair revision2: acquisition/callback faults are first-only; every renewal enters the same FIFO before a nonblocking drain; pending queue suppresses full-v3 publication. The256KiB per-value metric is now actual canonical JSON UTF8 length, with conservative pre-allocation counting. Original R1 NO_GO and three counterexamples are retained separately.

Revision3 additionally latches bounded reply/payload clone failure before propagating the finite refusal. A rejected reply cannot leave cached full resources eligible. R1/R2 source counterexamples stay preserved.

R5 follows the actual190 method packet: acquisition only while original _running=true and its instance handle remains nonclosed. The unchanged original lease callback is also accepted on the exact source-qualified private TypedResearchDIO. The claim-context assignment remains outside the original state RLock, so the before/after checks remain mandatory. Actual client fallback/shutdown and latest projection definitions named in MAIN_READ_REQUIREMENTS are source applicability gaps, not Owner/grant prerequisites.
