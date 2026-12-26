@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === PDF OCR: Windows build ===
py -m pip install --upgrade pip
py -m pip install -r requirements-dev.txt
py -m PyInstaller --noconfirm --clean --onefile --windowed --name PDF_OCR src\pdf_ocr_gui.py
echo.
if exist dist\PDF_OCR.exe (
  echo Build complete: dist\PDF_OCR.exe
) else (
  echo Build failed. Review the messages above.
)
pause
