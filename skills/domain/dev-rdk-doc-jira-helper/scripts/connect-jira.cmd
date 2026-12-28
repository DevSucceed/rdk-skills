@echo off
setlocal
echo RDK Docs Jira - Windows setup
echo Confirm your trusted Jira HTTPS address before continuing.
echo Create a personal access token in your browser only if needed.
echo Only enter the PAT at the hidden prompt in this window. Ctrl+C cancels.
python -B -X utf8 "%~dp0rdk_jira.py" login --open-browser
set "status=%errorlevel%"
if not "%status%"=="0" echo Setup failed. Check Python 3.10+, the server, VPN and project permissions.
pause
exit /b %status%
