@echo off
chcp 65001 >nul
title FMEA AgentOS
echo ============================================================
echo   FMEA AgentOS — 失效模式与影响分析智能体
echo ============================================================
echo   配置来源: .env 文件
echo ============================================================

REM 自动杀掉旧进程释放端口
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":7777" ^| findstr "LISTENING"') do (
    echo   释放端口 7777 ^(PID=%%a^)
    taskkill /PID %%a /F >nul 2>&1
)

echo   启动中...
echo ============================================================
echo.
D:\agent-fmea\agno\.venv\Scripts\python.exe main.py
pause
