import os
import queue
import shutil
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
import math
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


def find_tesseract():
    found = shutil.which("tesseract")
    if found:
        return found
    if os.path.isfile(DEFAULT_TESSERACT):
        return DEFAULT_TESSERACT
    return None


class PDFOCRApp:
    def __init__(self, root):
        self.root = root
        self.root.title("PDF OCR — PDF text recognition")
        self.root.geometry("800x720")
        self.root.minsize(680, 620)
        self.events = queue.Queue()
        self.stop_event = threading.Event()
        self.worker = None
        self.pdf_path = tk.StringVar()
        self.output_path = tk.StringVar()
        self.output_format = tk.StringVar(value="txt")
        self.language = tk.StringVar(value="rus+eng")
        self.dpi = tk.IntVar(value=400)
        self.mode = tk.StringVar(value="book")
        self.preprocess = tk.BooleanVar(value=True)
        self.deskew = tk.BooleanVar(value=True)
        self.status = tk.StringVar(value="Ready")
        self._build_ui()
        self._check_dependencies()
        self.root.after(150, self._process_events)

    def _build_ui(self):
        main = ttk.Frame(self.root, padding=16)
        main.pack(fill="both", expand=True)
        ttk.Label(main, text="PDF OCR", font=("Segoe UI", 20, "bold")).pack(anchor="w")
        ttk.Label(main, text="Recognize scanned PDF documents and export editable text.",
                  foreground="#666").pack(anchor="w", pady=(0, 14))

        file_frame = ttk.LabelFrame(main, text="1. Select PDF", padding=10)
        file_frame.pack(fill="x", pady=5)
        row = ttk.Frame(file_frame)
        row.pack(fill="x")
        ttk.Entry(row, textvariable=self.pdf_path).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Browse…", command=self._choose_pdf).pack(side="left", padx=(8, 0))

        output_frame = ttk.LabelFrame(main, text="2. Output", padding=10)
        output_frame.pack(fill="x", pady=5)
        row = ttk.Frame(output_frame)
        row.pack(fill="x")
        ttk.Entry(row, textvariable=self.output_path).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Save as…", command=self._choose_output).pack(side="left", padx=(8, 0))
        options = ttk.Frame(output_frame)
        options.pack(fill="x", pady=(10, 0))
        ttk.Label(options, text="Format:").pack(side="left")
        for label, value in (("TXT", "txt"), ("Markdown", "md"), ("DOCX", "docx")):
            ttk.Radiobutton(options, text=label, variable=self.output_format, value=value,
                            command=self._update_output_extension).pack(side="left", padx=7)
        ttk.Label(options, text="Language:").pack(side="left", padx=(22, 4))
        ttk.Combobox(options, textvariable=self.language, state="readonly", width=12,
                     values=("rus", "eng", "rus+eng")).pack(side="left")
        ttk.Label(options, text="DPI:").pack(side="left", padx=(18, 4))
        ttk.Spinbox(options, from_=150, to=600, increment=50, textvariable=self.dpi,
                    width=6).pack(side="left")

        quality = ttk.LabelFrame(main, text="3. Recognition settings", padding=10)
        quality.pack(fill="x", pady=5)
        quality_row = ttk.Frame(quality)
        quality_row.pack(fill="x")
        ttk.Label(quality_row, text="Profile:").pack(side="left")
        ttk.Combobox(quality_row, textvariable=self.mode, state="readonly", width=16,
                     values=("book", "document")).pack(side="left", padx=(6, 16))
        ttk.Checkbutton(quality_row, text="Improve scan (contrast / noise / sharpness)",
                        variable=self.preprocess).pack(side="left")
        ttk.Checkbutton(quality_row, text="Auto-straighten", variable=self.deskew).pack(side="left", padx=12)
        ttk.Label(quality, text="Book: paragraphs and page layout detection; Document: general-purpose OCR.",
                  foreground="#666").pack(anchor="w", pady=(6, 0))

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
        self.start_btn = ttk.Button(actions, text="Start OCR", command=self._start)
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

    def _log(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _choose_pdf(self):
        path = filedialog.askopenfilename(filetypes=[("PDF files", "*.pdf")])
        if path:
            self.pdf_path.set(path)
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

    def _update_output_extension(self):
        current = self.output_path.get()
        if current:
            self.output_path.set(str(Path(current).with_suffix("." + self.output_format.get())))

    def _check_dependencies(self):
        missing = []
        for module, package in (("fitz", "PyMuPDF"), ("pytesseract", "pytesseract"),
                                ("PIL", "Pillow"), ("docx", "python-docx")):
            try:
                __import__(module)
            except ImportError:
                missing.append(package)
        tess = find_tesseract()
        if missing:
            self.dep_label.config(text="Missing Python libraries: " + ", ".join(missing))
        else:
            self.dep_label.config(text="Python libraries: OK")
        self._log("Tesseract: " + (tess if tess else "not found"))
        if tess and pytesseract:
            pytesseract.pytesseract.tesseract_cmd = tess
        return not missing and bool(tess)

    def _install_dependencies(self):
        packages = ["pymupdf", "pytesseract", "pillow", "python-docx"]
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
            "Open the Windows installer page? After installation, select Russian and/or English language data."
        ):
            webbrowser.open(TESSERACT_DOWNLOAD)

    def _start(self):
        if not self.pdf_path.get() or not os.path.isfile(self.pdf_path.get()):
            messagebox.showwarning("Select PDF", "Please select an existing PDF file.")
            return
        if not self.output_path.get():
            self._choose_output()
            if not self.output_path.get():
                return
        if not self._check_dependencies():
            messagebox.showerror("Setup required",
                                 "Install the Python libraries and Tesseract, then check components again.")
            return
        if self.output_format.get() == "docx":
            try:
                import docx  # noqa: F401
            except ImportError:
                messagebox.showerror("Missing library", "Click Install Python libraries first.")
                return
        self.stop_event.clear()
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self.progress["value"] = 0
        self.status.set("Starting OCR…")
        self.worker = threading.Thread(target=self._ocr_worker, daemon=True)
        self.worker.start()

    def _stop(self):
        self.stop_event.set()
        self.status.set("Stopping after current page…")

    @staticmethod
    def _prepare_image(image, do_deskew=True):
        """Improve a scanned page without forcing aggressive black-and-white thresholding."""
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
            for angle_step in range(-16, 17):
                angle = angle_step * 0.25
                rotated = preview.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=255)
                sample = rotated.point(lambda p: 255 if p < 170 else 0)
                projection = sample.convert("L")
                hist = projection.histogram()
                # Row projection is approximated by summing each row's dark pixels.
                pixels = projection.load()
                row_sums = []
                for y in range(projection.height):
                    row_sums.append(sum(255 - pixels[x, y] for x in range(projection.width)))
                mean = sum(row_sums) / max(1, len(row_sums))
                score = sum((value - mean) ** 2 for value in row_sums) / max(1, len(row_sums))
                if score > best_score:
                    best_score, best_angle = score, angle
            if abs(best_angle) >= 0.25:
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
        return "\\n\\n".join(paragraphs)

    def _ocr_worker(self):
        doc = None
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
            selected_mode = self.mode.get()
            do_preprocess = self.preprocess.get()
            do_deskew = self.deskew.get()
            language = self.language.get()
            dpi = int(self.dpi.get())
            # Automatic page segmentation works well for book pages; PSM 6 is useful
            # when a document page consists mostly of one uniform text block.
            psm = "3" if selected_mode == "book" else "6"
            config = f"--oem 1 --psm {psm} -c preserve_interword_spaces=1"

            for index, page in enumerate(doc):
                if self.stop_event.is_set():
                    break
                pix = page.get_pixmap(dpi=dpi, alpha=False)
                image = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                if do_preprocess:
                    image = self._prepare_image(image, do_deskew=do_deskew)

                data = pytesseract.image_to_data(
                    image, lang=language, config=config, output_type=Output.DICT
                )
                text = self._data_to_paragraphs(data)
                pages.append(text.strip())
                self.events.put(("progress", index + 1, total))
                self.events.put(("log", f"Recognized page {index + 1} of {total} (PSM {psm})"))
            doc.close()
            doc = None
            if not pages:
                raise RuntimeError("No pages were recognized.")
            self._save_result(pages, self.output_path.get(), self.output_format.get())
            self.events.put(("done", len(pages), total, self.output_path.get(), self.stop_event.is_set()))
        except Exception as exc:
            self.events.put(("error", str(exc)))
        finally:
            if doc is not None:
                doc.close()

    @staticmethod
    def _save_result(pages, path, fmt):
        if fmt == "docx":
            from docx import Document
            document = Document()
            for number, text in enumerate(pages, 1):
                document.add_heading(f"Page {number}", level=2)
                for paragraph in text.splitlines():
                    if paragraph.strip():
                        document.add_paragraph(paragraph)
            document.save(path)
        elif fmt == "md":
            with open(path, "w", encoding="utf-8") as file:
                file.write("# OCR result\n\n")
                for number, text in enumerate(pages, 1):
                    file.write(f"## Page {number}\n\n{text}\n\n")
        else:
            with open(path, "w", encoding="utf-8") as file:
                for number, text in enumerate(pages, 1):
                    file.write(f"--- Page {number} ---\n\n{text}\n\n")

    def _process_events(self):
        try:
            while True:
                event = self.events.get_nowait()
                kind = event[0]
                if kind == "log":
                    self._log(str(event[1]))
                elif kind == "progress":
                    _, current, total = event
                    self.progress["maximum"] = total
                    self.progress["value"] = current
                    self.status.set(f"Recognizing page {current} of {total}…")
                elif kind == "done":
                    _, count, total, path, stopped = event
                    self.start_btn.config(state="normal")
                    self.stop_btn.config(state="disabled")
                    self.status.set(f"Saved {count} of {total} pages: {path}")
                    self._log("OCR stopped by user." if stopped else "OCR completed.")
                    messagebox.showinfo("Finished", f"Saved {count} page(s) to:\n{path}")
                elif kind == "error":
                    self.start_btn.config(state="normal")
                    self.stop_btn.config(state="disabled")
                    self.status.set("OCR failed")
                    messagebox.showerror("OCR error", str(event[1]))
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
