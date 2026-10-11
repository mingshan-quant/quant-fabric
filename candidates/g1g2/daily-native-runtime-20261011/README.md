# Daily Runtime: Adopted R3 Binding

Fixed source snapshots for the 2026-10-11 08:45 Asia/Shanghai deployment.
These are not a second scheduler or a live-state backup.

- `closure-candidate-r2` preserves the five report members, original publisher,
  old/new shell images and the failed R2 target assumption as provenance.
- `closure-candidate-r3` is the accepted target/prepare/pair implementation.
  Do not invoke the obsolete R2 `prepare_publication.py` or `shell_pair.py`.
- R3 `RETURN_TO_MAIN.md` defines the original publication and recovery sequence.
  Commands require fresh exact production identities and the affected-job window;
  they are not permission to replay deployment automatically from a clone.
- The actual shell is in `09_configs/hermes/scripts`, not `10_scripts`.
- Main used the original locked five-member publisher, then R3 shell CAS, then
  read back both identities. The independent deployment review accepted this
  bounded installation; natural delivery is a separate pending observation.

Source pins and actual site observations are under
`evidence/daily-native-runtime-20261011`. The Google01 receipt is
[Main site receipt](https://drive.google.com/file/d/1FJQ73eQvyXb_i3SXKEbrZ9YabR8atoW1/view).
It is 12,344 bytes, SHA256
`02402400099aaca1a404509191ca2358dabdde23306cbc0efd35f888f97b67d4`.

Do not resend the historical report, rewrite its seal, reset a delivery intent,
copy a live database, or infer research/financial authorization from this package.
The original 06:00 seal / 06:05 delivery schedule and old failures remain intact.
