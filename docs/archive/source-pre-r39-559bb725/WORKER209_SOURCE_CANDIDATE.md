# Worker209 claimed capture lifecycle

A settled failed initialization kept its capture error on the Worker object,
so later claims in the same generation could only repeat that old error.
This forward records the original authenticated result ACK and retires the
temporary capture only after exact task/claim/generation/token matching,
empty outbox, successful original active-state removal and proved closure.
Unknown or failed cleanup remains held. Original promises, reservations,
failed results and unsettled accounts remain unchanged.

Six existing modules contain the functional change. The actual208 parent,
354-member inventory, full Source hash graph, bootstrap pins, both indexes
and exact CPython3.11.15 facts are forward-bound. The original actor census
and Guard remain unchanged. The former failed claim is not submitted again.

The author checked53 required pure cases; an independent reviewer checked29
actual-class AST cases and the fixed errors. These are finite functional
Source checks. Production loading, new initialization, first cost result,
consumer and executed successor require their own actual receipts in02.
Real-money operation stays closed. Backend model/build/cost remain UNKNOWN.
