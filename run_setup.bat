@echo off
cd /d "D:\AI_Studios\ComfyUI_Batch_GUI"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_studio.ps1" -ComfyModelsRoot "E:\ComfyUI\models"
pause
