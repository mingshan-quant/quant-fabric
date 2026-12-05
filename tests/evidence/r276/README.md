# R276 offline overlay bound comparison

The three variants ran concurrently in isolated, network-disabled Freqtrade
2026.11 image 0aca0d03bcdd, with Python 3.14.10 and uid 0 for protected
ownership checks. The test and same source input are in this checkout.
R276_VARIANT_RUNNER.py changes only a temporary extracted supervisor: A uses
100000 for every overlay; B uses the scoped bound; C uses 200000 for every
overlay. It runs the actual overlay binding test. A rejects the real ordinary
artifact. B passes. C fails the required early rejection of an oversized
non-target artifact; the unchanged manifest hash independently rejects that
particular changed file.

Run only in a disposable copy: set QF_VARIANT to A, B or C, set PYTHONPATH to
.:tests:/freqtrade:/home/ftuser/.local/lib/python3.14/site-packages, then run
python tests/evidence/r276/R276_VARIANT_RUNNER.py. The runner edits the
supervisor in its current directory. The original outputs include failures and
container tar metadata warnings. No live account or exchange is accessed.
