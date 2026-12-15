@echo off
rem Builds the Mytishchi map mod. Arguments are passed to build_windows.ps1, e.g.
rem   map\build_windows.cmd -Studio "C:\Tools\ReSkate Studio" -Game "D:\Steam\steamapps\common\skate" -Mini
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_windows.ps1" %*
exit /b %ERRORLEVEL%
