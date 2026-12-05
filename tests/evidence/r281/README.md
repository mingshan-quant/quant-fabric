# R281 image regression evidence

The runner was executed in a disposable, network-disabled Freqtrade 2026.11
image 0aca0d03bcdd with Python 3.14.10 and uid 0. Source was copied into a
temporary directory; PYTHONPATH included the checkout, tests, /freqtrade and
the image's ftuser site-packages. The test modules and precise file hashes are
in R276_RUNNER.py and R281_IMAGE.json. Output is preserved without deleting
tar warnings or test diagnostics. The code under test matches commit 3a38bee9
for the eight named files. No account, exchange or actual order was touched.
