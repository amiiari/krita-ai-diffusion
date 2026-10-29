@echo off
rem Copy this fork's plugin code into the copy Krita actually loads. Close Krita first.
rem styles\ is skipped on purpose: the installed copy keeps no built-in styles
rem (yours live in %APPDATA%\krita\ai_diffusion\styles). Nothing is ever deleted.
robocopy "%~dp0ai_diffusion" "%APPDATA%\krita\pykrita\ai_diffusion" /E /XD __pycache__ styles .github /XF *.pyc /NFL /NDL /NJH /NP
if %errorlevel% geq 8 (echo deploy FAILED & pause & exit /b 1)
echo deployed to Krita.
