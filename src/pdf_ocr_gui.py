import os
import json
import queue
import shutil
import subprocess
import sys
import threading
import tempfile
import time
import webbrowser
from pathlib import Path
import math
import re
import urllib.request
from urllib.parse import quote
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

try:
    import fitz
    import pytesseract
    from PIL import Image
except ImportError:
    fitz = pytesseract = Image = None

APP_NAME = "PDF OCR"
TESSERACT_DOWNLOAD = "https://github.com/UB-Mannheim/tesseract/wiki"
DEFAULT_TESSERACT = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
OCR_LANGUAGES = ("rus", "eng", "grc", "ell", "heb")
LANGUAGE_DATA_FILES = (*OCR_LANGUAGES, "osd")
LANGUAGE_DATA_URL = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/main/{}.traineddata"


def _tesseract_version(executable):
    try:
        result = subprocess.run(
            [executable, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
        output = (result.stdout or "") + "\n" + (result.stderr or "")
        match = re.search(r"tesseract\s+v?(\d+)\.(\d+)(?:\.(\d+))?", output, re.IGNORECASE)
        if not match:
            return None
        return tuple(int(part or 0) for part in match.groups())
    except (OSError, subprocess.SubprocessError):
        return None


def find_tesseract():
    """Prefer a modern installed Tesseract and avoid older copies earlier on PATH."""
    candidates = []
    for candidate in (
        DEFAULT_TESSERACT,
        str(Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tesseract-OCR" / "tesseract.exe"),
        str(Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Tesseract-OCR" / "tesseract.exe"),
        shutil.which("tesseract"),
    ):
        if candidate and os.path.isfile(candidate) and candidate not in candidates:
            candidates.append(candidate)

    supported = []
    for candidate in candidates:
        version = _tesseract_version(candidate)
        if version and version >= (4, 0, 0):
            supported.append((version, candidate))

    if not supported:
        return None
    # Highest version first; preserve candidate order when versions are equal.
    supported.sort(key=lambda item: item[0], reverse=True)
    return supported[0][1]


class PDFOCRApp:
    def __init__(self, root):
        self.root = root
        self.root.title("PDF OCR & Book Converter")
        self.root.geometry("800x720")
        self.root.minsize(680, 620)
        self.events = queue.Queue()
        self.stop_event = threading.Event()
        self.worker = None
        self.pdf_path = tk.StringVar()
        self.output_path = tk.StringVar()
        self.current_task = "ocr"
        self.output_format = tk.StringVar(value="txt")
        self.dpi = tk.IntVar(value=400)
        self.preprocess = tk.BooleanVar(value=True)
        self.deskew = tk.BooleanVar(value=True)
        self.keep_page_images = tk.BooleanVar(value=True)
        self.status = tk.StringVar(value="Ready")
        self._build_ui()
        self._check_dependencies()
        self.root.after(150, self._process_events)

    def _build_ui(self):
        main = ttk.Frame(self.root, padding=16)
        main.pack(fill="both", expand=True)
        ttk.Label(main, text="PDF OCR & Book Converter", font=("Segoe UI", 20, "bold")).pack(anchor="w")
        ttk.Label(main, text="Recognize scanned PDFs or convert EPUB and TXT books into Markdown.",
                  foreground="#666").pack(anchor="w", pady=(0, 14))

        file_frame = ttk.LabelFrame(main, text="1. Select source book (PDF / EPUB / TXT)", padding=10)
        file_frame.pack(fill="x", pady=5)
        row = ttk.Frame(file_frame)
        row.pack(fill="x")
        ttk.Entry(row, textvariable=self.pdf_path).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Browse…", command=self._choose_source).pack(side="left", padx=(8, 0))

        output_frame = ttk.LabelFrame(main, text="2. Output", padding=10)
        output_frame.pack(fill="x", pady=5)
        row = ttk.Frame(output_frame)
        row.pack(fill="x")
        ttk.Entry(row, textvariable=self.output_path).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Save as…", command=self._choose_output).pack(side="left", padx=(8, 0))
        ttk.Button(row, text="Send to ChatGPT", command=self._send_to_chatgpt).pack(side="left", padx=(8, 0))
        options = ttk.Frame(output_frame)
        options.pack(fill="x", pady=(10, 0))
        ttk.Label(options, text="Format:").pack(side="left")
        for label, value in (("TXT", "txt"), ("Markdown", "md"), ("DOCX", "docx")):
            ttk.Radiobutton(options, text=label, variable=self.output_format, value=value,
                            command=self._update_output_extension).pack(side="left", padx=7)
        ttk.Label(options, text="EPUB and TXT are always converted to Markdown.", foreground="#666").pack(side="left", padx=(16, 0))
        ttk.Label(options, text="DPI:").pack(side="left", padx=(22, 4))
        ttk.Spinbox(options, from_=150, to=600, increment=50, textvariable=self.dpi,
                    width=6).pack(side="left")

        quality = ttk.LabelFrame(main, text="3. Recognition", padding=10)
        quality.pack(fill="x", pady=5)
        quality_row = ttk.Frame(quality)
        quality_row.pack(fill="x")
        ttk.Checkbutton(quality_row, text="Improve scan (contrast / noise / sharpness)",
                        variable=self.preprocess).pack(side="left")
        ttk.Checkbutton(quality_row, text="Auto-straighten and detect page orientation",
                        variable=self.deskew).pack(side="left", padx=12)
        ttk.Label(
            quality,
            text="Languages are detected automatically: Russian, English, Modern and Ancient Greek, and Hebrew.",
            foreground="#666"
        ).pack(anchor="w", pady=(6, 0))
        ttk.Checkbutton(
            quality,
            text="Automatically preserve only pages with important visuals (photos, diagrams, tables, charts)",
            variable=self.keep_page_images
        ).pack(anchor="w", pady=(7, 0))
        ttk.Label(
            quality,
            text=(
                "DOCX: original page images are embedded in an appendix. "
                "TXT: an accompanying *_assets folder is created. Markdown: a book folder with book.md and images/. "
                "Images are saved at 180 DPI, add some rendering time, and increase output size.\n"
                "Time depends on PDF size, scan quality, DPI, and computer speed. "
                "An approximate remaining time appears after the first page. "
                "OCR uses the processor heavily and may slow other applications; "
                "pages are processed one at a time to limit memory use."
            ),
            foreground="#666",
            wraplength=740,
            justify="left"
        ).pack(anchor="w", pady=(5, 0))

        setup = ttk.LabelFrame(main, text="4. Setup", padding=10)
        setup.pack(fill="x", pady=5)
        self.dep_label = ttk.Label(setup, text="Checking Python libraries…")
        self.dep_label.pack(anchor="w")
        buttons = ttk.Frame(setup)
        buttons.pack(fill="x", pady=(8, 0))
        ttk.Button(buttons, text="Install Python libraries", command=self._install_dependencies).pack(side="left")
        ttk.Button(buttons, text="Install / find Tesseract", command=self._tesseract_help).pack(side="left", padx=8)
        ttk.Button(buttons, text="Check components", command=self._check_dependencies).pack(side="left")

        actions = ttk.Frame(main)
        actions.pack(fill="x", pady=12)
        self.start_btn = ttk.Button(actions, text="Start / Convert", command=self._start)
        self.start_btn.pack(side="left")
        self.stop_btn = ttk.Button(actions, text="Stop", command=self._stop, state="disabled")
        self.stop_btn.pack(side="left", padx=8)
        self.progress = ttk.Progressbar(actions, mode="determinate")
        self.progress.pack(side="left", fill="x", expand=True, padx=(12, 0))

        ttk.Label(main, textvariable=self.status).pack(anchor="w")
        log_frame = ttk.LabelFrame(main, text="Log", padding=8)
        log_frame.pack(fill="both", expand=True, pady=(8, 0))
        self.log = tk.Text(log_frame, height=10, wrap="word", state="disabled")
        self.log.pack(fill="both", expand=True)

    @staticmethod
    def _format_duration(seconds):
        seconds = max(0, int(round(seconds)))
        minutes, remaining_seconds = divmod(seconds, 60)
        hours, minutes = divmod(minutes, 60)
        if hours:
            return f"{hours} h {minutes} min {remaining_seconds} s"
        if minutes:
            return f"{minutes} min {remaining_seconds} s"
        return f"{remaining_seconds} s"

    def _log(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _choose_source(self):
        path = filedialog.askopenfilename(
            filetypes=[
                ("Supported books", "*.pdf *.epub *.txt"),
                ("PDF documents", "*.pdf"),
                ("EPUB books", "*.epub"),
                ("Text files", "*.txt"),
                ("All files", "*.*"),
            ]
        )
        if path:
            self.pdf_path.set(path)
            suffix = Path(path).suffix.lower()
            if suffix in {".epub", ".txt"}:
                self.output_format.set("md")
            stem = str(Path(path).with_suffix(""))
            self.output_path.set(stem + "." + self.output_format.get())

    def _choose_output(self):
        ext = self.output_format.get()
        path = filedialog.asksaveasfilename(
            defaultextension="." + ext,
            filetypes=[(ext.upper() + " files", "*." + ext), ("All files", "*.*")]
        )
        if path:
            self.output_path.set(path)

    def _send_to_chatgpt(self):
        """Open ChatGPT with an editorial prompt for a selected OCR result."""
        output_path = Path(self.output_path.get().strip()) if self.output_path.get().strip() else None

        if output_path is None or not output_path.is_file():
            selected = filedialog.askopenfilename(
                title="Select an OCR result to review in ChatGPT",
                filetypes=[
                    ("OCR result files", "*.txt *.md *.docx"),
                    ("Word documents", "*.docx"),
                    ("Text and Markdown", "*.txt *.md"),
                    ("All files", "*.*"),
                ],
            )
            if not selected:
                return
            output_path = Path(selected)
            self.output_path.set(str(output_path))

        if output_path.suffix.lower() not in {".txt", ".md", ".docx"}:
            messagebox.showwarning(
                "Unsupported file",
                "Choose an OCR result in TXT, Markdown, or DOCX format.",
            )
            return

        prompt = (
            "Я собираюсь прикрепить документ с результатом OCR книги. "
            "Когда файл будет загружен, отредактируй весь документ, сохранив его содержание и авторский стиль.\n\n"
            "Что нужно сделать:\n"
            "1. Исправить только очевидные ошибки распознавания: перепутанные символы, "
            "случайные пробелы, разрывы слов, лишние или пропущенные знаки. "
            "Не угадывай сомнительные места и не заменяй авторские формулировки.\n"
            "2. Восстановить читаемое форматирование: абзацы, списки, цитаты, "
            "названия глав и подразделов. Создать логичную иерархию заголовков.\n"
            "3. Составить содержание в начале документа на основании реально имеющихся "
            "в тексте глав и заголовков. Не выдумывать разделы и номера страниц.\n"
            "4. Удалить явный мусор OCR и случайные дубли, но не удалять повторения, "
            "которые могут быть частью оригинального текста.\n"
            "5. Сохранить все цитаты, сноски, ссылки, библиографию, номера стихов и страниц, "
            "а также исходную последовательность материала.\n"
            "6. Особенно бережно обращаться с греческим и древнегреческим текстом, "
            "еврейским текстом, диакритикой, ударениями, транслитерацией и письмом справа налево. "
            "Не переводить и не нормализовать оригинальные языковые формы.\n"
            "7. Не удалять и не пропускать фотографии, схемы, таблицы, диаграммы, графики и подписи к ним. "
            "Сохранять исходные изображения страниц и визуальные приложения, если они присутствуют в файле.\n\n"
            "Ограничения:\n"
            "- Не пересказывать, не сокращать и не переписывать содержание своими словами.\n"
            "- Не исправлять авторские идеи, богословские утверждения или фактические тезисы: "
            "задача — редактура OCR и структуры, а не критика содержания.\n"
            "- Если фрагмент нельзя уверенно восстановить, оставить его максимально близко к оригиналу "
            "и отметить [неразборчиво] либо перечислить сомнительные места отдельно.\n"
            "- Не пропускать страницы и разделы. Обработать документ целиком; если объём не позволяет "
            "сделать это за один проход, прямо сообщить об этом и продолжить последовательно по частям.\n\n"
            "Верни полный отредактированный документ отдельным файлом, предпочтительно DOCX "
            "с заголовками и содержанием. В конце кратко перечисли места, где OCR остался неоднозначным. "
            f"Имя исходного файла: {output_path.name}."
        )

        clipboard_ready = False
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(prompt)
            self.root.update()
            clipboard_ready = True
        except tk.TclError as exc:
            self._log(f"Could not copy the ChatGPT prompt to clipboard: {exc}")

        chat_url = "https://chatgpt.com/?q=" + quote(prompt, safe="")
        try:
            opened = webbrowser.open(chat_url, new=2)
        except Exception as exc:
            messagebox.showerror("ChatGPT", f"Could not open the browser:\n{exc}")
            return

        if not opened:
            messagebox.showwarning(
                "ChatGPT",
                "The browser could not be opened automatically. "
                "Open https://chatgpt.com/ and paste the prompt from the clipboard."
                if clipboard_ready
                else "The browser could not be opened automatically.",
            )
            return

        self._log(f"Prepared {output_path.name} for ChatGPT review.")
        visual_notice = ""
        if output_path.suffix.lower() in {".txt", ".md"}:
            assets_folders = (
                [output_path.parent / "images"]
                if (output_path.parent / "images").is_dir()
                else [
                    path for path in output_path.parent.glob(output_path.stem + "_assets*")
                    if path.is_dir()
                ]
            )
            if assets_folders:
                visual_notice = (
                    "\n\nThis TXT/Markdown file refers to original page images in a separate "
                    "assets folder. Attaching this text file alone will not include those images. "
                    "To send the text and visuals together, export as DOCX and attach that file; "
                    "the page images are embedded in the DOCX appendix."
                )
        clipboard_note = (
            "The prompt was also copied to the clipboard as a backup."
            if clipboard_ready
            else "The prompt could not be copied to the clipboard."
        )
        messagebox.showinfo(
            "ChatGPT",
            f"ChatGPT has been opened for the document:\n{output_path.name}\n\n"
            "Attach this file in the browser using the + or paperclip button. "
            "The file is not uploaded automatically.\n\n"
            "The prompt should appear in the chat. If it does not, paste it with Ctrl+V. "
            f"{clipboard_note}{visual_notice}\n\n"
            "If ChatGPT has already sent the prompt, attach the document in your next message.",
        )

    def _update_output_extension(self):
        current = self.output_path.get()
        if current:
            self.output_path.set(str(Path(current).with_suffix("." + self.output_format.get())))

    @staticmethod
    def _language_data_directory():
        local_app_data = os.environ.get("LOCALAPPDATA")
        base = Path(local_app_data) if local_app_data else Path.home() / ".local" / "share"
        return base / "PDF_OCR" / "tessdata"

    @staticmethod
    def _tessdata_directory(tessdata_dir):
        # Return the exact folder that contains *.traineddata files.
        # Passing its parent makes Tesseract search one level too high on
        # installations where --tessdata-dir is interpreted as the data folder.
        return Path(tessdata_dir).resolve()

    @classmethod
    def _tessdata_config(cls, tessdata_dir):
        normalized = str(cls._tessdata_directory(tessdata_dir)).replace("\\", "/")
        # pytesseract splits config strings on whitespace and passes quotes literally.
        # Rely on TESSDATA_PREFIX (set to this exact directory) instead of passing
        # a quoted --tessdata-dir argument that Tesseract interprets as part of the path.
        return ""

    @classmethod
    def _tessdata_environment(cls, tessdata_dir):
        environment = os.environ.copy()
        environment["TESSDATA_PREFIX"] = str(cls._tessdata_directory(tessdata_dir))
        return environment

    @staticmethod
    def _list_tesseract_languages(tesseract_exe, tessdata_dir):
        """Ask the actual Tesseract binary which models it can load from this folder."""
        command = [
            tesseract_exe,
            "--list-langs",
            "--tessdata-dir",
            str(PDFOCRApp._tessdata_directory(tessdata_dir)),
        ]
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            env=PDFOCRApp._tessdata_environment(tessdata_dir),
        )
        output = (result.stdout or "") + "\n" + (result.stderr or "")
        available = set()
        for raw_line in output.splitlines():
            # On Windows Tesseract may print relative paths such as
            # "tessdata\\eng" instead of the plain language code "eng".
            # Normalize separators and compare only the final filename.
            language = raw_line.strip().replace("\\", "/").rsplit("/", 1)[-1]
            if language.lower().endswith(".traineddata"):
                language = language[:-len(".traineddata")]
            if re.fullmatch(r"[a-z0-9_]+", language):
                available.add(language)
        return available, result.returncode, output

    @staticmethod
    def _download_language_model(language, target):
        temporary = target.with_suffix(".traineddata.download")
        url = LANGUAGE_DATA_URL.format(language)
        request = urllib.request.Request(
            url, headers={"User-Agent": "PDF-OCR/1.3"}
        )
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                with open(temporary, "wb") as output:
                    shutil.copyfileobj(response, output)

            if not temporary.exists() or temporary.stat().st_size < 1_000_000:
                raise RuntimeError(
                    f"The downloaded {language} model is too small to be valid."
                )

            with open(temporary, "rb") as downloaded:
                header = downloaded.read(256).lstrip().lower()

            if (
                header.startswith(b"version https://git-lfs.github.com/spec/v1")
                or header.startswith(b"<!doctype html")
                or header.startswith(b"<html")
            ):
                raise RuntimeError(
                    f"GitHub returned a web page or Git LFS pointer instead of {language}.traineddata."
                )

            os.replace(temporary, target)
        except Exception:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
            raise

    def _ensure_language_data(self, tesseract_exe):
        """Download models and verify that this installed Tesseract can actually load them."""
        tessdata_dir = self._language_data_directory()
        tessdata_dir.mkdir(parents=True, exist_ok=True)
        required = set(LANGUAGE_DATA_FILES)

        # A previous version only checked file size. Verify with Tesseract itself and
        # refresh every model once if any cached file is invalid or unreadable.
        for attempt in range(2):
            if attempt == 1:
                self.events.put((
                    "log",
                    "Tesseract could not load the cached models; downloading clean copies…"
                ))
                for language in LANGUAGE_DATA_FILES:
                    (tessdata_dir / f"{language}.traineddata").unlink(missing_ok=True)

            for language in LANGUAGE_DATA_FILES:
                if self.stop_event.is_set():
                    raise RuntimeError("OCR was cancelled while preparing language models.")

                target = tessdata_dir / f"{language}.traineddata"
                if target.is_file() and target.stat().st_size >= 1_000_000:
                    with open(target, "rb") as existing:
                        header = existing.read(256).lstrip().lower()
                    invalid_header = (
                        header.startswith(b"version https://git-lfs.github.com/spec/v1")
                        or header.startswith(b"<!doctype html")
                        or header.startswith(b"<html")
                    )
                    if not invalid_header:
                        continue

                self.events.put(("log", f"Downloading OCR language model: {language}…"))
                self._download_language_model(language, target)
                self.events.put((
                    "log",
                    f"Language model ready: {language} ({target.stat().st_size // 1_000_000} MB)"
                ))

            # Point Tesseract directly to the folder containing the .traineddata files.
            os.environ["TESSDATA_PREFIX"] = str(
                self._tessdata_directory(tessdata_dir)
            )
            available, return_code, diagnostics = self._list_tesseract_languages(
                tesseract_exe, tessdata_dir
            )
            missing = sorted(required - available)
            smoke_error = None

            if not missing and return_code == 0:
                try:
                    import pytesseract
                    from PIL import Image, ImageDraw

                    test_image = Image.new("RGB", (800, 180), "white")
                    draw = ImageDraw.Draw(test_image)
                    draw.text((20, 55), "PDF OCR language model test 123", fill="black")
                    self.events.put((
                        "log",
                        "Testing actual OCR initialization with all language models…"
                    ))
                    pytesseract.image_to_string(
                        test_image,
                        lang="+".join(OCR_LANGUAGES),
                        config=(
                            f'{self._tessdata_config(tessdata_dir)} '
                            '--oem 1 --psm 6'
                        ),
                    )
                except Exception as exc:
                    smoke_error = str(exc)
                else:
                    self.events.put((
                        "log",
                        "Tesseract successfully initialized and tested all language models."
                    ))
                    return tessdata_dir

            if attempt == 1:
                missing_text = ", ".join(missing) if missing else "none listed"
                details = smoke_error or diagnostics[-1200:]
                raise RuntimeError(
                    "Tesseract could not initialize its language models "
                    f"(missing: {missing_text}; exit code: {return_code}). "
                    "The cached models were downloaded again and tested, but the engine "
                    "still cannot open them. Check the selected Tesseract installation. "
                    f"Executable: {tesseract_exe}. "
                    f"Data folder: {tessdata_dir}. "
                    f"Diagnostic: {details[-1600:]}"
                )

            self.events.put((
                "log",
                "Tesseract language-model test failed; deleting and downloading clean model files again. "
                + (smoke_error or ", ".join(missing))
            ))

        raise RuntimeError("Could not prepare Tesseract language models.")

    @staticmethod
    def _auto_orient(image, tessdata_dir, apply_rotation=True):
        """Use Tesseract OSD to detect the main script and optionally correct page rotation."""
        import pytesseract

        config = PDFOCRApp._tessdata_config(tessdata_dir)
        try:
            result = pytesseract.image_to_osd(image, config=config)
            rotate_match = re.search(r"Rotate:\s*(\d+)", result)
            confidence_match = re.search(r"Orientation confidence:\s*([0-9.]+)", result)
            script_match = re.search(r"Script:\s*(.+)", result)
            script_confidence_match = re.search(r"Script confidence:\s*([0-9.]+)", result)
            rotate = int(rotate_match.group(1)) if rotate_match else 0
            confidence = float(confidence_match.group(1)) if confidence_match else 0.0
            script_confidence = (
                float(script_confidence_match.group(1)) if script_confidence_match else 0.0
            )
            script = script_match.group(1).strip() if script_match else "unknown"
            if script_confidence < 3.0:
                script = "unknown"
            if apply_rotation and rotate and confidence >= 10:
                from PIL import Image
                image = image.rotate(
                    -rotate, expand=True, resample=Image.Resampling.BICUBIC, fillcolor="white"
                )
            return image, script
        except Exception:
            # OSD may fail on sparse pages or pages with very little text.
            return image, "unknown"

    @staticmethod
    def _language_order_for_script(script):
        """Prioritize the dominant script while keeping every supported model available."""
        priorities = {
            "Cyrillic": ("rus", "eng", "grc", "ell", "heb"),
            "Latin": ("eng", "rus", "grc", "ell", "heb"),
            "Greek": ("grc", "ell", "rus", "eng", "heb"),
            "Hebrew": ("heb", "rus", "eng", "grc", "ell"),
        }
        return "+".join(priorities.get(script, OCR_LANGUAGES))

    @staticmethod
    def _contains_mostly_hebrew(text):
        hebrew = sum(1 for char in text if "\u0590" <= char <= "\u05ff")
        other_letters = sum(1 for char in text if char.isalpha() and not ("\u0590" <= char <= "\u05ff"))
        return hebrew > 0 and hebrew >= other_letters

    @staticmethod
    def _set_paragraph_rtl(paragraph):
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn

        paragraph_properties = paragraph._p.get_or_add_pPr()
        bidi = OxmlElement("w:bidi")
        bidi.set(qn("w:val"), "1")
        paragraph_properties.append(bidi)

        for run in paragraph.runs:
            run_properties = run._r.get_or_add_rPr()
            rtl = OxmlElement("w:rtl")
            rtl.set(qn("w:val"), "1")
            run_properties.append(rtl)

    def _check_dependencies(self):
        missing = []
        for module, package in (("fitz", "PyMuPDF"), ("pytesseract", "pytesseract"),
                                ("PIL", "Pillow"), ("docx", "python-docx"),
                                ("numpy", "NumPy"), ("ebooklib", "EbookLib"),
                                ("bs4", "BeautifulSoup4")):
            try:
                __import__(module)
            except ImportError:
                missing.append(package)
        tess = find_tesseract()
        if missing:
            self.dep_label.config(text="Missing Python libraries: " + ", ".join(missing))
        else:
            self.dep_label.config(text="Python libraries: OK")
        if tess:
            version = _tesseract_version(tess)
            self._log(f"Tesseract 4+ found: {tess} (version {version})")
        else:
            self._log("Tesseract 4+ not found. PDF OCR will be unavailable; EPUB/TXT conversion does not need it.")
        if tess and pytesseract:
            pytesseract.pytesseract.tesseract_cmd = tess
        source_suffix = Path(self.pdf_path.get()).suffix.lower() if self.pdf_path.get() else ".pdf"
        needs_tesseract = source_suffix == ".pdf"
        return not missing and (bool(tess) or not needs_tesseract)

    def _install_dependencies(self):
        packages = ["pymupdf", "pytesseract", "pillow", "python-docx", "numpy",
                    "ebooklib", "beautifulsoup4"]
        self._log("Installing: " + " ".join(packages))
        self.status.set("Installing Python libraries…")
        self.start_btn.config(state="disabled")

        def install():
            try:
                proc = subprocess.run(
                    [sys.executable, "-m", "pip", "install", *packages],
                    capture_output=True, text=True, check=True
                )
                self.events.put(("log", proc.stdout[-4000:]))
                self.events.put(("install_done", True))
            except Exception as exc:
                self.events.put(("log", str(exc)))
                self.events.put(("install_done", False))
        threading.Thread(target=install, daemon=True).start()

    def _tesseract_help(self):
        tess = find_tesseract()
        if tess:
            messagebox.showinfo("Tesseract found", "Tesseract is installed:\n" + tess)
            return
        if messagebox.askyesno(
            "Install Tesseract",
            "Tesseract OCR is a separate application.\n"
            "Open the Windows installer page? The application will download its Russian, English, Greek, Hebrew, and orientation models automatically when OCR starts."
        ):
            webbrowser.open(TESSERACT_DOWNLOAD)

    def _start(self):
        source = self.pdf_path.get().strip()
        if not source or not os.path.isfile(source):
            messagebox.showwarning("Select a book", "Please select an existing PDF, EPUB, or TXT file.")
            return
        suffix = Path(source).suffix.lower()
        if suffix not in {".pdf", ".epub", ".txt"}:
            messagebox.showwarning("Unsupported file", "Supported formats are PDF, EPUB, and TXT.")
            return
        is_digital_book = suffix in {".epub", ".txt"}
        if is_digital_book:
            self.output_format.set("md")
            if not self.output_path.get() or Path(self.output_path.get()).suffix.lower() != ".md":
                self.output_path.set(str(Path(source).with_suffix(".md")))
        if not self.output_path.get():
            self._choose_output()
            if not self.output_path.get():
                return
        if not self._check_dependencies():
            messagebox.showerror(
                "Setup required",
                "Install the Python libraries first. Tesseract is required only for PDF OCR.",
            )
            return
        if self.output_format.get() == "docx":
            try:
                import docx  # noqa: F401
            except ImportError:
                messagebox.showerror("Missing library", "Click Install Python libraries first.")
                return
        self.current_task = "conversion" if is_digital_book else "ocr"
        self.stop_event.clear()
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="disabled" if is_digital_book else "normal")
        self.progress["value"] = 0
        self.status.set("Converting book to Markdown…" if is_digital_book else "Starting OCR…")
        target = self._convert_book_worker if is_digital_book else self._ocr_worker
        self.worker = threading.Thread(target=target, daemon=True)
        self.worker.start()

    def _stop(self):
        self.stop_event.set()
        self.status.set("Stopping after current page…")

    @staticmethod
    def _available_assets_directory(output_path):
        """Choose a new sidecar directory without overwriting existing user files."""
        output_path = Path(output_path)
        base_name = output_path.stem + "_assets"
        candidate = output_path.parent / base_name
        suffix = 2
        while candidate.exists():
            candidate = output_path.parent / f"{base_name}_{suffix}"
            suffix += 1
        return candidate

    @staticmethod
    def _prepare_image(image, do_deskew=True):
        """Improve a scanned page without forcing aggressive black-and-white thresholding."""
        import numpy as np
        from PIL import Image, ImageEnhance, ImageFilter, ImageOps

        gray = ImageOps.grayscale(image)
        gray = ImageOps.autocontrast(gray, cutoff=1)
        gray = gray.filter(ImageFilter.MedianFilter(size=3))
        gray = ImageEnhance.Sharpness(gray).enhance(1.5)

        if do_deskew:
            # Estimate a small page rotation on a reduced preview to keep processing fast.
            preview = gray.copy()
            preview.thumbnail((1100, 1100))
            best_angle = 0.0
            best_score = -1.0
            zero_score = None
            for angle_step in range(-16, 17):
                angle = angle_step * 0.25
                rotated = preview.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=255)
                sample = rotated.point(lambda p: 0 if p < 170 else 255)
                # A horizontal projection is strongest when text baselines are level.
                row_sums = (255 - np.asarray(sample, dtype=np.uint8)).sum(axis=1)
                score = float(row_sums.var())
                if angle_step == 0:
                    zero_score = score
                if score > best_score:
                    best_score, best_angle = score, angle
            # Avoid rotating pages that are already level or whose estimate is uncertain.
            if abs(best_angle) >= 0.25 and zero_score and best_score > zero_score * 1.02:
                gray = gray.rotate(best_angle, resample=Image.Resampling.BICUBIC, expand=False, fillcolor=255)
        return gray

    @staticmethod
    def _data_to_paragraphs(data):
        """Rebuild paragraphs from Tesseract's block/paragraph/line coordinates."""
        paragraphs = []
        current_paragraph = None
        current_line = None
        line_words = []
        paragraph_lines = []

        count = len(data.get("text", []))
        for i in range(count):
            word = str(data["text"][i]).strip()
            if not word:
                continue
            try:
                confidence = float(data.get("conf", ["-1"] * count)[i])
            except (TypeError, ValueError):
                confidence = -1
            if confidence < 0:
                continue

            paragraph_key = (data["block_num"][i], data["par_num"][i])
            line_key = (*paragraph_key, data["line_num"][i])

            if current_paragraph is not None and paragraph_key != current_paragraph:
                if line_words:
                    paragraph_lines.append(" ".join(line_words))
                if paragraph_lines:
                    paragraphs.append(" ".join(paragraph_lines))
                line_words, paragraph_lines = [], []
                current_line = None

            if current_line is not None and line_key != current_line:
                if line_words:
                    paragraph_lines.append(" ".join(line_words))
                line_words = []

            current_paragraph = paragraph_key
            current_line = line_key
            line_words.append(word)

        if line_words:
            paragraph_lines.append(" ".join(line_words))
        if paragraph_lines:
            paragraphs.append(" ".join(paragraph_lines))
        return "\n\n".join(paragraphs)

    @staticmethod
    def _page_needs_visual_content(image, data):
        """Detect meaningful non-text marks on a scanned page."""
        import numpy as np
        gray = np.asarray(image.convert("L"))
        height, width = gray.shape
        if height < 10 or width < 10:
            return False
        text_mask = np.zeros((height, width), dtype=bool)
        count = len(data.get("text", []))
        for i in range(count):
            if not str(data["text"][i]).strip():
                continue
            try:
                confidence = float(data.get("conf", ["-1"] * count)[i])
                x, y = int(data["left"][i]), int(data["top"][i])
                w, h = int(data["width"][i]), int(data["height"][i])
            except (TypeError, ValueError, KeyError, IndexError):
                continue
            if confidence < 0 or w <= 0 or h <= 0:
                continue
            px, py = max(5, int(w * 0.12)), max(5, int(h * 0.30))
            text_mask[max(0, y-py):min(height, y+h+py),
                      max(0, x-px):min(width, x+w+px)] = True
        my, mx = int(height * 0.025), int(width * 0.025)
        text_mask[:my, :] = True
        text_mask[-my:, :] = True
        text_mask[:, :mx] = True
        text_mask[:, -mx:] = True
        non_text_ink = (gray < 185) & ~text_mask
        ink_ratio = float(non_text_ink.mean())
        if ink_ratio < 0.004:
            return False
        occupied_cells = 0
        for row in range(4):
            for col in range(4):
                y0, y1 = row * height // 4, (row + 1) * height // 4
                x0, x1 = col * width // 4, (col + 1) * width // 4
                if non_text_ink[y0:y1, x0:x1].mean() >= 0.008:
                    occupied_cells += 1
        return occupied_cells >= 2 or ink_ratio >= 0.012

    def _convert_book_worker(self):
        """Convert a digital EPUB/TXT book directly; no OCR engine is needed."""
        started = time.perf_counter()
        book_dir = None
        try:
            from book_import import convert_epub_to_markdown, convert_txt_to_markdown

            source = Path(self.pdf_path.get())
            output_path = Path(self.output_path.get())
            book_dir_base = output_path.with_suffix("")
            book_dir = book_dir_base
            suffix = 2
            while book_dir.exists():
                book_dir = book_dir_base.with_name(f"{book_dir_base.name}_{suffix}")
                suffix += 1
            book_dir.mkdir(parents=True, exist_ok=False)

            images_dir = book_dir / "images"
            if source.suffix.lower() == ".epub":
                self.events.put(("log", "Reading EPUB structure and extracting chapter text…"))
                title, author, body = convert_epub_to_markdown(source, images_dir)
                source_type = "EPUB"
            else:
                self.events.put(("log", "Reading TXT file and formatting paragraphs as Markdown…"))
                title, author, body = convert_txt_to_markdown(source)
                source_type = "TXT"

            if not body.strip():
                raise RuntimeError("The source file contains no readable text.")

            book_id = re.sub(r"[^\w-]+", "-", book_dir.name.lower(), flags=re.UNICODE).strip("-") or "book"
            markdown_path = book_dir / "book.md"
            with open(markdown_path, "w", encoding="utf-8", newline="\n") as file:
                file.write("---\n")
                file.write(f"id: {json.dumps(book_id, ensure_ascii=False)}\n")
                file.write(f"title: {json.dumps(title, ensure_ascii=False)}\n")
                file.write(f"author: {json.dumps(author, ensure_ascii=False)}\n")
                file.write('category: "Книга"\n')
                file.write("language: ru\n")
                file.write("published: true\n")
                file.write("---\n\n")
                file.write(f"# {title}\n\n")
                file.write(body.rstrip() + "\n")

            elapsed = time.perf_counter() - started
            image_count = len(list(images_dir.iterdir())) if images_dir.is_dir() else 0
            self.events.put(("log", f"{source_type} converted to Markdown."))
            self.events.put(("log", f"Images extracted: {image_count}."))
            self.events.put(("converted", str(markdown_path), elapsed, image_count))
        except Exception as exc:
            if book_dir is not None and book_dir.exists():
                shutil.rmtree(book_dir, ignore_errors=True)
            self.events.put(("error", str(exc)))

    def _ocr_worker(self):
        doc = None
        page_image_dir = None
        created_assets_dir = None
        run_started = time.perf_counter()
        page_durations = []
        try:
            import fitz
            import pytesseract
            from pytesseract import Output
            from PIL import Image
            tess = find_tesseract()
            pytesseract.pytesseract.tesseract_cmd = tess
            doc = fitz.open(self.pdf_path.get())
            total = len(doc)
            pages = []
            do_preprocess = self.preprocess.get()
            do_deskew = self.deskew.get()
            keep_page_images = self.keep_page_images.get()
            dpi = int(self.dpi.get())
            tessdata_dir = self._ensure_language_data(tess)
            if keep_page_images:
                page_image_dir = Path(tempfile.mkdtemp(prefix="pdf_ocr_original_pages_"))
                self.events.put(("log", "Checking pages for meaningful non-text visuals; text-only pages will have no image."))
            detected_visual_pages = []
            # Configure the exact folder containing the .traineddata files for every
            # Tesseract process launched by pytesseract.
            os.environ["TESSDATA_PREFIX"] = str(self._tessdata_directory(tessdata_dir))
            base_config = (
                f'{self._tessdata_config(tessdata_dir)} '
                '--oem 1 --psm 3 -c preserve_interword_spaces=1'
            )

            for index, page in enumerate(doc):
                if self.stop_event.is_set():
                    break
                page_started = time.perf_counter()
                pix = page.get_pixmap(dpi=dpi, alpha=False)
                image = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                if do_preprocess:
                    image = self._prepare_image(image, do_deskew=do_deskew)

                image, detected_script = self._auto_orient(
                    image, tessdata_dir, apply_rotation=do_deskew
                )
                language_order = self._language_order_for_script(detected_script)
                data = pytesseract.image_to_data(
                    image, lang=language_order, config=base_config, output_type=Output.DICT
                )
                text = self._data_to_paragraphs(data)
                pages.append(text.strip())
                has_visual = keep_page_images and self._page_needs_visual_content(image, data)
                detected_visual_pages.append(has_visual)
                if has_visual and page_image_dir is not None:
                    visual_pixmap = page.get_pixmap(dpi=180, alpha=False)
                    visual_image = Image.frombytes("RGB", [visual_pixmap.width, visual_pixmap.height], visual_pixmap.samples)
                    visual_path = page_image_dir / f"page_{index + 1:04d}.jpg"
                    visual_image.save(visual_path, format="JPEG", quality=92, optimize=True, progressive=True)
                    del visual_image, visual_pixmap
                page_elapsed = time.perf_counter() - page_started
                page_durations.append(page_elapsed)
                pages_done = index + 1
                remaining_pages = total - pages_done
                average_page = sum(page_durations) / len(page_durations)
                eta_seconds = average_page * remaining_pages
                self.events.put(("progress", pages_done, total, eta_seconds))
                self.events.put((
                    "log",
                    f"Page {pages_done}/{total}: {self._format_duration(page_elapsed)}; "
                    f"average: {self._format_duration(average_page)} per page; "
                    f"estimated remaining: {self._format_duration(eta_seconds)}; "
                    f"main script: {detected_script}; models: {language_order}"
                ))
            doc.close()
            doc = None
            if not pages:
                raise RuntimeError("No pages were recognized.")
            output_path = Path(self.output_path.get())
            output_format = self.output_format.get()
            page_image_paths = None
            assets_folder_name = None

            # Markdown exports are self-contained book packages:
            # <book-name>/book.md and <book-name>/images/*.jpg.
            if output_format == "md":
                book_dir = output_path.with_suffix("")
                base_dir = book_dir
                suffix = 2
                while book_dir.exists():
                    book_dir = base_dir.with_name(f"{base_dir.name}_{suffix}")
                    suffix += 1
                book_dir.mkdir(parents=True, exist_ok=False)
                output_path = book_dir / "book.md"
                self.events.put(("log", f"Markdown book folder: {book_dir}"))

            if page_image_dir is not None and any(detected_visual_pages):
                page_image_paths = [
                    (page_image_dir / f"page_{number:04d}.jpg") if detected_visual_pages[number - 1] else None
                    for number in range(1, len(pages) + 1)
                ]
                if output_format in {"txt", "md"}:
                    if output_format == "md":
                        assets_dir = output_path.parent / "images"
                        assets_dir.mkdir(parents=True, exist_ok=False)
                    else:
                        assets_dir = self._available_assets_directory(output_path)
                    created_assets_dir = assets_dir
                    shutil.move(str(page_image_dir), str(assets_dir))
                    page_image_dir = None
                    page_image_paths = [
                        (assets_dir / f"page_{number:04d}.jpg") if detected_visual_pages[number - 1] else None
                        for number in range(1, len(pages) + 1)
                    ]
                    assets_folder_name = "images" if output_format == "md" else assets_dir.name
                    visual_count = sum(item is not None for item in page_image_paths)
                    self.events.put(("log", f"Visual page images saved: {visual_count} of {len(pages)} pages in {assets_dir}"))
            elif page_image_dir is not None:
                shutil.rmtree(page_image_dir, ignore_errors=True)
                page_image_dir = None
                page_image_paths = []
                self.events.put(("log", "No significant non-text visuals detected; no page images were included."))

            self._save_result(
                pages,
                str(output_path),
                output_format,
                page_image_paths=page_image_paths,
                assets_folder_name=assets_folder_name,
            )
            created_assets_dir = None
            if page_image_dir is not None:
                self.events.put(("log", "Original page images embedded in the DOCX appendix."))
            total_elapsed = time.perf_counter() - run_started
            average_page = sum(page_durations) / len(page_durations) if page_durations else 0
            self.events.put((
                "done", len(pages), total, str(output_path),
                self.stop_event.is_set(), total_elapsed, average_page
            ))
        except Exception as exc:
            if created_assets_dir is not None and created_assets_dir.exists():
                shutil.rmtree(created_assets_dir, ignore_errors=True)
            self.events.put(("error", str(exc)))
        finally:
            if doc is not None:
                doc.close()
            if page_image_dir is not None and page_image_dir.exists():
                shutil.rmtree(page_image_dir, ignore_errors=True)

    @staticmethod
    def _save_result(pages, path, fmt, page_image_paths=None, assets_folder_name=None):
        page_image_paths = page_image_paths or []
        if fmt == "docx":
            from docx import Document
            from docx.shared import Inches

            document = Document()
            for number, text in enumerate(pages, 1):
                document.add_heading(f"Page {number}", level=2)
                for paragraph_text in text.splitlines():
                    if paragraph_text.strip():
                        paragraph = document.add_paragraph(paragraph_text)
                        if PDFOCRApp._contains_mostly_hebrew(paragraph_text):
                            PDFOCRApp._set_paragraph_rtl(paragraph)

            visual_items = [(number, item) for number, item in enumerate(page_image_paths, 1) if item is not None]
            if visual_items:
                document.add_page_break()
                document.add_heading("Pages with original visual content", level=1)
                for item_index, (number, image_path) in enumerate(visual_items):
                    if item_index:
                        document.add_page_break()
                    document.add_heading(f"Original page {number}", level=2)
                    document.add_picture(str(image_path), width=Inches(6.1))

            document.save(path)
        elif fmt == "md":
            book_dir = Path(path).parent
            book_title = re.sub(r"[_-]+", " ", book_dir.name).strip() or book_dir.name
            book_id = re.sub(r"[^\w-]+", "-", book_dir.name.lower(), flags=re.UNICODE).strip("-") or "book"
            with open(path, "w", encoding="utf-8") as file:
                file.write("---\n")
                file.write(f"id: {json.dumps(book_id, ensure_ascii=False)}\n")
                file.write(f"title: {json.dumps(book_title, ensure_ascii=False)}\n")
                file.write('author: "Автор не указан"\n')
                file.write('category: "Книга"\n')
                file.write("language: ru\n")
                file.write("published: true\n")
                file.write("---\n\n")
                file.write(f"# {book_title}\n\n")
                for number, text in enumerate(pages, 1):
                    file.write(f"## Page {number}\n\n")
                    if number <= len(page_image_paths) and page_image_paths[number - 1] is not None and assets_folder_name:
                        image_ref = quote(
                            f"{assets_folder_name}/page_{number:04d}.jpg",
                            safe="/_-."
                        )
                        file.write(f"![Original page {number}]({image_ref})\n\n")
                    file.write(f"{text}\n\n")
        else:
            with open(path, "w", encoding="utf-8") as file:
                for number, text in enumerate(pages, 1):
                    file.write(f"--- Page {number} ---\n\n")
                    if number <= len(page_image_paths) and page_image_paths[number - 1] is not None and assets_folder_name:
                        image_ref = f"{assets_folder_name}/page_{number:04d}.jpg"
                        file.write(f"[Original page image: {image_ref}]\n\n")
                    file.write(f"{text}\n\n")

    def _process_events(self):
        try:
            while True:
                event = self.events.get_nowait()
                kind = event[0]
                if kind == "log":
                    self._log(str(event[1]))
                elif kind == "progress":
                    _, current, total, eta_seconds = event
                    self.progress["maximum"] = total
                    self.progress["value"] = current
                    self.status.set(
                        f"Recognized {current} of {total}; approximately "
                        f"{self._format_duration(eta_seconds)} remaining"
                    )
                elif kind == "done":
                    _, count, total, path, stopped, elapsed, average_page = event
                    self.start_btn.config(state="normal")
                    self.stop_btn.config(state="disabled")
                    self.status.set(f"Saved {count} of {total} pages: {path}")
                    self._log("OCR stopped by user." if stopped else "OCR completed.")
                    self._log(
                        f"Total time (including model preparation and saving): "
                        f"{self._format_duration(elapsed)}."
                    )
                    self._log(
                        f"Average page processing time: {self._format_duration(average_page)}."
                    )
                    try:
                        os.startfile(os.path.normpath(path))
                        self._log("Opened the output file in the default application.")
                    except OSError as exc:
                        messagebox.showwarning(
                            "File saved",
                            f"The OCR result was saved, but Windows could not open it automatically:\n{exc}"
                        )
                    messagebox.showinfo(
                        "Finished",
                        f"Saved {count} of {total} page(s) to:\n{path}\n\n"
                        f"Total time: {self._format_duration(elapsed)}."
                    )
                elif kind == "converted":
                    _, path, elapsed, image_count = event
                    self.start_btn.config(state="normal")
                    self.stop_btn.config(state="disabled")
                    self.progress["maximum"] = 1
                    self.progress["value"] = 1
                    self.status.set(f"Markdown book saved: {path}")
                    self._log(f"Conversion completed in {self._format_duration(elapsed)}.")
                    self._log(f"Extracted images: {image_count}.")
                    try:
                        os.startfile(os.path.normpath(path))
                        self._log("Opened the Markdown book in the default application.")
                    except OSError as exc:
                        messagebox.showwarning(
                            "File saved",
                            f"The Markdown book was saved, but Windows could not open it automatically:\n{exc}"
                        )
                    messagebox.showinfo(
                        "Conversion finished",
                        f"Markdown book saved to:\n{path}\n\n"
                        f"Time: {self._format_duration(elapsed)}.\n"
                        f"Images extracted: {image_count}."
                    )
                elif kind == "error":
                    self.start_btn.config(state="normal")
                    self.stop_btn.config(state="disabled")
                    self.status.set("Processing failed")
                    messagebox.showerror("Processing error", str(event[1]))
                elif kind == "install_done":
                    self.start_btn.config(state="normal")
                    self._check_dependencies()
                    self.status.set("Installation finished" if event[1] else "Installation failed")
                    messagebox.showinfo("Setup", "Installation finished." if event[1]
                                        else "Installation failed. See the log.")
        except queue.Empty:
            pass
        self.root.after(150, self._process_events)


def main():
    root = tk.Tk()
    PDFOCRApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
