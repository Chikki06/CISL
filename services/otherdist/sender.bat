@echo off
echo File Transfer Sender
echo.
echo This script will send files from a folder to another computer.
echo Only specific file types will be sent, subfolders are ignored.
echo.

REM Check if folder path is provided as argument
if "%~1"=="" (
    set /p FOLDER_PATH="Enter the full path to the folder containing files to send: "
) else (
    set FOLDER_PATH=%~1
)

REM Set target IP - CHANGE THIS to your receiver's IP address
set TARGET_IP=YOUR_TARGET_IP_HERE


echo.
echo Folder to send: %FOLDER_PATH%
echo Target computer: %TARGET_IP%
echo.
echo Default file types: .hdr .bsq .dat .bil .bip .img
echo.
echo.
echo Starting transfer...
echo Using script from: %~dp0sender.py
call conda.bat activate base
python -u "%~dp0sender.py" "%FOLDER_PATH%" %TARGET_IP%


echo.
pause