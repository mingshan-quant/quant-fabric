@echo off
setlocal
set "QF_PY=C:\quant-fabric\freqtrade\freqtrade\.venv\Scripts\python.exe"
set "QF_LOG=D:\qf_thin\logs\loop_last.txt"
"%QF_PY%" -u "D:\qf_thin\producer\loop.py" --resident >> "%QF_LOG%" 2>&1
set "QF_RC=%ERRORLEVEL%"
echo exit=%QF_RC% >> "%QF_LOG%"
exit /b %QF_RC%
