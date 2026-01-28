@echo off
echo Starting File Receiver...
echo.
echo This computer will receive files from another computer.
echo Make sure both computers are connected via ethernet cable.
echo.
echo Files will be saved to: D:/MAYO
echo.
echo Press Ctrl+C to stop the receiver.
echo.

REM Check if Python is available
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo ERROR: Python is not installed or not in PATH
    echo Please install Python or add it to your system PATH
    pause
    exit /b 1
)

REM Check if the Python script exists
if not exist "%~dp0receiver.py" (
    echo ERROR: receiver.py not found in the same directory as this batch file
    echo Expected location: %~dp0receiver.py
    pause
    exit /b 1
)

REM Run the Python script
echo Running Python script...
python -u "%~dp0receiver.py" --dir "D:/MAYO"

REM Check if the script ran successfully
if %errorlevel% neq 0 (
    echo.
    echo ERROR: Python script exited with error code %errorlevel%
    echo Check the error messages above for details.
)

echo.
echo Script execution completed.
pause