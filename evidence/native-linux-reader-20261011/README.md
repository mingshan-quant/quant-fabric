# Native Linux Reader Result

Observed 2026-10-11 05:57:53 Asia/Shanghai (2026-10-10 21:57:53 UTC).

Main executed one fixed, independently reviewed synthetic diagnostic on Hub.
The original reader ran with the existing physical CPython 3.11.15 and SQLite
3.53.1 through readonly virtual runtime mounts and an empty site-packages mount.
The service exited 0 in 788 ms. No production database, SDK or Provider was used.

Four SQL/WAL expectations passed: two bounded reads and two expected fail-closed
results. Eight prohibited OS operations were denied and the readonly positive
control succeeded. This is not four successful business reads or a production
database performance qualification. Scratch fixture writes were intentional.

`RESULT_QUALIFICATION.json` is Laplace's independent reception of the exact native
artifacts, not a rerun. Both earlier before-Python failures remain preserved in
the original local evidence index; this result does not replace them.

Scope excludes governance/issuer/grant acceptance, production database
suitability, Worker Host identity, D writes, Freqtrade switching and economics.
The R3 interpreter-size incompatibility remains assigned to the original Cloud
writer and Popper reviewer. The one-shot diagnostic permission is consumed.

Files here preserve the actual Main receipt, runtime check, native results and
independent result qualification. Their internal source paths point to the
original custody locations; they are not dependencies to execute from a clone.
