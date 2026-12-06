@echo off
chcp 936 >nul
title STEINS;GATE LBP 简体中文补丁 - 卸载
cd /d "%~dp0"

echo.
echo   STEINS;GATE: Linear Bounded Phenogram 简体中文补丁 - 卸载
echo.

echo 正在卸载...
if exist "dinput8.dll"   del /f /q "dinput8.dll"
if exist "VSFilter.dll"  del /f /q "VSFilter.dll"
if exist "log.txt"       del /f /q "log.txt"
if exist "languagebarrier\" rd /s /q "languagebarrier"
if exist "%LOCALAPPDATA%\sglbp-cn\" rd /s /q "%LOCALAPPDATA%\sglbp-cn"
echo 卸载完毕。

echo.
echo 游戏本体的 script.mpk / system.mpk 没有被修改，无需还原。
echo.
pause