@echo off
rem BabelChat training data: translate the real chat into every language with the 12B teacher.
rem Run when WoW is closed (the teacher needs about 8 GB of video memory). Stop any time: it resumes.
cd /d "%~dp0"
python datagen.py seeds
python datagen.py translate
pause
