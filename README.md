# PDF OCR

A Windows desktop application for extracting text from scanned PDF documents using Tesseract OCR.

[![Build Windows application](https://github.com/desarter13/pdf-OCR/actions/workflows/build-windows.yml/badge.svg)](https://github.com/desarter13/pdf-OCR/actions/workflows/build-windows.yml)

## Features
- Desktop GUI built with Python and Tkinter.
- OCR in Russian, English, or both languages.
- Export to TXT, Markdown, and DOCX.
- Adjustable rendering resolution (DPI).
- Progress indicator, log, and stop button.
- Install Python dependencies from the app.
- Opens the Tesseract Windows installer page.
- GitHub Actions builds a Windows executable.

## Download
Open the **Actions** tab, choose the latest successful **Build Windows application** run, and download the `PDF_OCR-Windows` artifact. Extract `PDF_OCR.exe` from the downloaded ZIP.

Python is not required to run the packaged EXE. Tesseract OCR is a separate application and must be installed on the target computer. Use the setup button in the app to open the [UB Mannheim Windows installer page](https://github.com/UB-Mannheim/tesseract/wiki). Install the Russian and/or English language data during setup.

## Run from source
Requires Windows 10/11 and Python 3.10+.

```powershell
git clone https://github.com/desarter13/pdf-OCR.git
cd pdf-OCR
python -m pip install -r requirements.txt
python src/pdf_ocr_gui.py
```

## Build manually
```powershell
python -m pip install -r requirements-dev.txt
python -m PyInstaller --noconfirm --clean --onefile --windowed --name PDF_OCR src/pdf_ocr_gui.py
```
The executable is created at `dist/PDF_OCR.exe`. You can also double-click `СОБРАТЬ_EXE.bat`.

## Notes
- OCR quality depends on scan quality, orientation, resolution, and installed Tesseract language data.
- Higher DPI can improve recognition but uses more memory and takes longer.
- The app extracts text; it does not preserve the original PDF layout.

## License
MIT. See [LICENSE](LICENSE).
