@echo off
cd /d "%~dp0"
if not exist venv (
  echo Premiere execution : installation, quelques minutes...
  python -m venv venv || (echo Python est introuvable. Installez-le depuis python.org & pause & exit /b 1)
)
venv\Scripts\python -m pip install -q -r requirements.txt || (echo Installation impossible : verifiez Internet. & pause & exit /b 1)
venv\Scripts\python -m streamlit run app.py
pause
