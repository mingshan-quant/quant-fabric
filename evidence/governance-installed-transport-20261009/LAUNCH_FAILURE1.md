# Launcher preflight failure, preserved

The first host launcher was invoked with the host's default python3 instead of the requested installed Python3.11.15. It failed at str.removeprefix while checking the fixed manifest, before any bwrap child or SDK initialization. Original LAUNCH_INTENT.json remains on Hub. Candidate sources and business state were untouched.

Tool-reported exception: AttributeError: 'str' object has no attribute 'removeprefix'. This note transcribes the tool result, not a captured original stderr file.

The R2 launcher uses a separate local-review intent, and Main's installed Python3.11.15 with -I -S -B. No governance session, approval or budget is renewed.
