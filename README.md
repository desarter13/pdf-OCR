# PDF OCR

A Windows desktop application for recognizing text in scanned PDF documents with Tesseract OCR.

[![Build Windows application](https://github.com/desarter13/pdf-OCR/actions/workflows/build-windows.yml/badge.svg)](https://github.com/desarter13/pdf-OCR/actions/workflows/build-windows.yml)

## Features

- Simple graphical interface (Tkinter).
- Russian, English, or Russian + English OCR.
- Export to TXT, Markdown, and DOCX.
- Adjustable scan resolution (DPI).
- Progress bar, activity log, and stop control.
- Install Python packages from the application.
- Opens the official Windows Tesseract installer page.
- GitHub Actions builds a Windows executable.

## Download

1. Open the **Actions** tab of this repository.
2. Select the latest successful **Build Windows application** run.
3. Download the `PDF_OCR-Windows` artifact.
4. Extract and run `PDF_OCR.exe`.

Python is not required to run the built executable. Tesseract OCR is a separate application and must be installed on the computer. Use the app's setup button to open the Windows installer page. Install the Russian and/or English language data during setup.

Tesseract Windows builds: [UB Mannheim Tesseract wiki](https://github.com/UB-Mannheim/tesseract/wiki).

## Run from source

Requirements: Windows 10/11 and Python 3.10+.

```powershell
git clone https://github.com/desarter13/pdf-OCR.git
cd pdf-OCR
python -m pip install -r requirements.txt
python src/pdf_ocr_gui.py
```

## Build locally

Double-click `СОБРАТЬ_EXE.bat`, or run:

```powershell
python -m pip install -r requirements-dev.txt
python -m PyInstaller --noconfirm --clean --onefile --windowed --name PDF_OCR src/pdf_ocr_gui.py
```

The executable will be created at `dist/PDF_OCR.exe`.

## Notes

- OCR quality depends on scan quality, page orientation, DPI, and installed Tesseract language data.
- Higher DPI may improve recognition but requires more memory and processing time.
- The app extracts text; it does not reproduce the original PDF layout.
- DOCX export uses `python-docx`, included in `requirements.txt`.

## License

MIT. See [LICENSE](LICENSE).
