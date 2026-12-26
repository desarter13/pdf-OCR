# PDF OCR

A Windows desktop application for recognizing text in scanned PDF documents with Tesseract OCR.

[![Build Windows application](https://github.com/desarter13/pdf-OCR/actions/workflows/build-windows.yml/badge.svg)](https://github.com/desarter13/pdf-OCR/actions/workflows/build-windows.yml)

## Download for Windows (recommended)

**You do not need Python, Git, or a terminal to use the application.**

1. Open the [Releases page](https://github.com/desarter13/pdf-OCR/releases/latest).
2. Under **Assets**, download `PDF_OCR.exe`.
3. Save it to your computer and double-click it to run.

If Windows SmartScreen displays a warning for an unrecognized app, verify that you downloaded the EXE from this repository's Releases page before choosing whether to run it.

### One separate requirement: Tesseract

Tesseract OCR is the recognition engine and is installed separately from the application.

1. Open the app.
2. Click **Install / find Tesseract**.
3. Download and run the Windows installer from the linked [UB Mannheim Tesseract page](https://github.com/UB-Mannheim/tesseract/wiki).
4. During installation, include the Russian and/or English language data you need.
5. Return to PDF OCR and click **Check components**.

Python is bundled into the PDF OCR executable by PyInstaller. Tesseract language data is not bundled.

## Features

- Simple graphical interface (Tkinter).
- Russian, English, or Russian + English OCR.
- Export to TXT, Markdown, and DOCX.
- Adjustable scan resolution (DPI).
- Separate Book and Document OCR profiles.
- Book profile: automatic page layout detection, paragraph reconstruction, contrast enhancement, denoising, sharpening, and optional automatic deskewing.
- Progress bar, activity log, and stop control.
- Install Python packages from the application when running from source.
- Opens the Windows Tesseract installer page.
- GitHub Actions builds Windows executables and attaches them to tagged Releases.

## Run from source (developers)

Requirements: Windows 10/11 and Python 3.10+.

```powershell
git clone https://github.com/desarter13/pdf-OCR.git
cd pdf-OCR
python -m pip install -r requirements.txt
python src/pdf_ocr_gui.py
```

## Build locally (developers)

Double-click `СОБРАТЬ_EXE.bat`, or run:

```powershell
python -m pip install -r requirements-dev.txt
python -m PyInstaller --noconfirm --clean --onefile --windowed --name PDF_OCR src/pdf_ocr_gui.py
```

The executable will be created at `dist/PDF_OCR.exe`.

## Publish a new downloadable version

Push a version tag (for example, `v1.0.0`). GitHub Actions will build the Windows executable and attach `PDF_OCR.exe` to a GitHub Release automatically.

```powershell
git tag v1.0.0
git push origin v1.0.0
```

## Notes

- OCR quality depends on scan quality, page orientation, DPI, and installed Tesseract language data.
- For book scans, start with the Book profile at 400 DPI. If pages are clean and text is large, 300 DPI may be sufficient.
- The Book profile improves contrast, reduces small specks, sharpens text, and estimates small page rotations. Preprocessing can be disabled if it makes a particular scan worse.
- Higher DPI may improve recognition but requires more memory and processing time.
- The app extracts text; it does not reproduce the original PDF layout.
- DOCX export uses `python-docx`, included in `requirements.txt`.

## License

MIT. See [LICENSE](LICENSE).
