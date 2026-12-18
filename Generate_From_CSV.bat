@echo off
cd /d "%~dp0"
if "%~1"=="" (
  echo Drag and drop a CSV file onto this script, or running on sample_data...
  python batch_generate.py sample_data
) else (
  python batch_generate.py %*
)
echo.
echo Done! Opening output folder...
start "" "%~dp0output"
pause
