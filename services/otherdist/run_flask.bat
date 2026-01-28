@echo off
set PYTHON_EXE="C:\ProgramData\miniconda3\python.exe"
set PATH="C:\ProgramData\miniconda3\Scripts";"C:\ProgramData\miniconda3\Library\bin";%PATH%
call "C:\ProgramData\miniconda3\Scripts\activate.bat" torchenv
cd /d "C:\Users\labuser\SocketInference\viewer"
waitress-serve --listen=0.0.0.0:8000 wsgi:app
