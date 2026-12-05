# R287 isolated success and error body limits

Run: python3 tests/evidence/r284/R284_TLS_RUN.py tests/evidence/r287/R287_LENGTH.py

All TLS traffic is local, with a temporary test certificate and verified
hostname. Three alternatives run concurrently against fixed synthetic bodies.
B distinguishes the existing 2000000-byte success limit from the 65536-byte
error limit and checks complete length. C applies 65536 to all responses; A
reproduces truncation. The original Linux JSON used network-disabled
Freqtrade 2026.11 image 0aca0d03bcdd. This is a prototype only; it does not
prove real market inputs, profits, integration, or recovery.
