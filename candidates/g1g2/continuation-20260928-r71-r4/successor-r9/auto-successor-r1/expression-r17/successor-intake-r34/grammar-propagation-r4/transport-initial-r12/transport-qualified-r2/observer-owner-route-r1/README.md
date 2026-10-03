# Observer owner route candidate

The held Source24 supply has pin `35cb0f…`, but the frozen bridge `c6e06a…`
loads adapter `84a4b5…`, whose exact verified-module guard expects the previous
supply pin. In the non-hot, non-dry supply branch it fails before the observer
runs, and the existing exception handler records a fail-closed event. Healthy
services alone do not exercise this branch.

`build_candidate.build(bridge_bytes, frozen_owner_bytes, existing_new_adapter_bytes)`
checks the three exact source hashes and changes only the bridge's two adapter
path/hash literals. It returns candidate bytes and an unsigned owner-scope
proposal. Whole-source AST comparison proves all remaining semantics unchanged.
It never imports or executes the bridge, observer, settlement or a production
deployment entrypoint. It has no CLI, network or production-write operation.

The regression uses the real frozen bridge fragment and real adapter guard/AST
derivation with explicitly synthetic module objects. It stops before executing
the derived observer. Its sentinel candidate is fixture data, not a research
request or runtime proof. Run only `python -B test_owner_route.py` in this directory.

This is a separately identified candidate, not a change to the published seven
preparation members or the original 51 payload. The Source24 closure and its
three implementation replacements remain unchanged. Adoption requires original
independent owner-scope qualification, matching launcher owner references and
an applicable separately qualified CAS/recovery transition. Existing frozen
owner hashes cannot silently authorize the new bridge bytes. No adoption,
runtime qualification, request002 release or resource allocation is supplied.
