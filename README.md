# PDF OCR & Book Converter

A Windows desktop application for recognizing scanned PDF books and converting digital EPUB/TXT books into Markdown.

[![Build Windows application](https://github.com/desarter13/pdf-OCR/actions/workflows/build-windows.yml/badge.svg)](https://github.com/desarter13/pdf-OCR/actions/workflows/build-windows.yml)

## Download for Windows (recommended)

**You do not need Python, Git, or a terminal to use the application.**

1. Open the [Releases page](https://github.com/desarter13/pdf-OCR/releases/latest).
2. Under **Assets**, download `PDF_OCR.exe`.
3. Save it to your computer and double-click it to run.

If Windows SmartScreen displays a warning for an unrecognized app, verify that you downloaded the EXE from this repository's Releases page before choosing whether to run it.

### Tesseract is needed only for scanned PDFs

Tesseract OCR is the recognition engine for scanned PDF documents and is installed separately from the application. EPUB and TXT conversion works without Tesseract.

1. Open the app.
2. Click **Install / find Tesseract**.
3. Download and run the Windows installer from the linked [UB Mannheim Tesseract page](https://github.com/UB-Mannheim/tesseract/wiki).
4. Return to PDF OCR and click **Check components**.

Install Tesseract OCR 4 or newer. The application checks the version and prefers the newest supported Windows installation if more than one copy is present.

The first time you start OCR, the application automatically downloads the required language models (Russian, English, Modern Greek, Ancient Greek, Hebrew, and orientation detection) into `%LOCALAPPDATA%\\PDF_OCR\\tessdata`. It passes the exact `tessdata` directory containing the `.traineddata` files to Tesseract through `--tessdata-dir` and `TESSDATA_PREFIX`, verifies the models by running an actual OCR self-test with all languages, and replaces cached files if the test fails. An internet connection is required for the first download. Python is bundled into the PDF OCR executable by PyInstaller; Tesseract itself remains a separate installation.

## Features

- Simple graphical interface (Tkinter).
- Imports PDF, EPUB, and TXT source files.
- Converts EPUB directly into a Markdown book package, preserving chapter order, headings, paragraphs, lists, block quotes, tables, hyperlinks, and referenced images. Extracted images are stored in the book's `images/` folder.
- Converts TXT into Markdown with UTF-8, UTF-16, and Windows-1251 encoding support, paragraph reconstruction, and conservative heading/list detection. No OCR is run on digital text.
- Automatic recognition of Russian, English, Modern Greek, Ancient Greek, and Hebrew, including mixed-language pages.
- Automatic dominant-script detection and page orientation correction.
- Selects a compatible Tesseract 4+ executable and verifies language-model loading with a real OCR self-test before processing a PDF.
- Language models are downloaded from the official Tesseract tessdata_best repository, checked by the installed Tesseract engine, and repaired automatically if a cached model is unreadable.
- Opens the resulting Markdown, TXT, or DOCX file automatically when processing finishes.
- Opens ChatGPT with a ready-made editorial prompt for an existing OCR result (the user attaches the local TXT, Markdown, or DOCX file in the browser).
- PDF OCR exports to TXT, Markdown, and DOCX; EPUB/TXT sources are converted to Markdown. Hebrew-dominant DOCX paragraphs are formatted right-to-left.
- Optional preservation of every original PDF page as a 180 DPI image, keeping photos, diagrams, tables, charts, captions, and other visual elements.
- Adjustable scan resolution (DPI), contrast enhancement, denoising, sharpening, and automatic deskewing.
- Progress bar, activity log, and stop control, with per-page processing times, average page time, total run time, and a continuously updated estimated remaining time.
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

- OCR quality depends on scan quality, page orientation, DPI, and installed Tesseract language data. EPUB/TXT conversion extracts existing digital text and does not perform OCR.
- For ordinary book scans, start at 400 DPI. If pages are clean and text is large, 300 DPI may be sufficient.
- Preprocessing improves contrast, reduces small specks, sharpens text, and estimates small page rotations. It can be disabled if it makes a particular scan worse.
- Automatic script detection identifies the dominant script on each page. The OCR pass keeps all supported language models available so shorter Greek or Hebrew passages can still be recognized on pages dominated by Russian or English.
- The app passes the exact folder containing the `.traineddata` files to each Tesseract process. It does not rely on a machine-wide environment variable.
- Higher DPI may improve recognition but requires more memory and processing time. Preserving page visuals adds rendering time and disk usage; it uses a separate 180 DPI image so it does not depend on the OCR DPI setting.
- OCR is processor-intensive and may noticeably slow other applications while running. The application processes pages sequentially rather than loading the entire PDF into memory at once.
- There is no reliable universal time estimate before processing starts: speed depends on page count, scan resolution and quality, text density, preprocessing, language models, and computer performance. After the first page, the application estimates the remaining time from the measured average page-processing speed and updates it after each page. This estimate is approximate; the first page may take longer because of initialization and orientation detection.
- The app does not reconstruct the original page layout as editable Word objects. When **Preserve original pages** is enabled (on by default), the complete visual appearance of each page is retained as a 180 DPI JPEG: in a dedicated appendix in DOCX, inline in Markdown, and in a companion `<filename>_assets` folder referenced by TXT. Keep that assets folder beside the TXT or Markdown file. Existing assets folders are never overwritten; a numbered folder name is used when needed. Page images are raster pictures, not editable charts or tables.
- EPUB import uses EbookLib and BeautifulSoup, included in `requirements.txt`.
- DOCX export uses `python-docx`, included in `requirements.txt`.

## License

MIT. See [LICENSE](LICENSE).
