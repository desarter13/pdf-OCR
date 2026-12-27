"""Import EPUB and plain-text books and convert them to a Markdown book package."""
from __future__ import annotations

import posixpath
import re
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlparse


def _metadata(book, name: str, fallback: str = "") -> str:
    values = book.get_metadata("DC", name) or []
    if values:
        value = values[0][0]
        if isinstance(value, str):
            return value.strip()
    return fallback


def convert_epub_to_markdown(epub_path: str | Path, images_dir: str | Path) -> tuple[str, str, str]:
    """Return (title, author, Markdown body); extract referenced EPUB images."""
    from bs4 import BeautifulSoup, NavigableString, Tag
    from ebooklib import epub, ITEM_DOCUMENT

    epub_path = Path(epub_path)
    images_dir = Path(images_dir)
    book = epub.read_epub(str(epub_path), options={"ignore_ncx": True})
    title = _metadata(book, "title", epub_path.stem)
    author = _metadata(book, "creator", "Автор не указан")
    archive = zipfile.ZipFile(epub_path)
    saved_images: dict[str, str] = {}

    def image_markdown(src: str, alt: str, content_href: str) -> str:
        parsed = urlparse(src)
        if parsed.scheme or not parsed.path:
            return alt or ""
        archive_name = posixpath.normpath(
            posixpath.join(posixpath.dirname(content_href), unquote(parsed.path))
        )
        archive_names = archive.namelist()
        if archive_name not in archive_names:
            relative_candidate = posixpath.normpath(parsed.path.lstrip("/"))
            while relative_candidate.startswith("../"):
                relative_candidate = relative_candidate[3:]
            matches = [
                name for name in archive_names
                if name == relative_candidate or name.endswith("/" + relative_candidate)
            ]
            if not matches:
                matches = [
                    name for name in archive_names
                    if posixpath.basename(name) == posixpath.basename(parsed.path)
                ]
            if len(matches) == 1:
                archive_name = matches[0]
        if archive_name.startswith("../") or archive_name not in archive_names:
            return alt or ""
        if archive_name not in saved_images:
            images_dir.mkdir(parents=True, exist_ok=True)
            suffix = Path(archive_name).suffix.lower() or ".bin"
            stem = re.sub(r"[^\w.-]+", "_", Path(archive_name).stem, flags=re.UNICODE).strip("._") or "image"
            filename = f"{len(saved_images) + 1:04d}_{stem}{suffix}"
            (images_dir / filename).write_bytes(archive.read(archive_name))
            saved_images[archive_name] = f"images/{filename}"
        return f"![{alt or 'Иллюстрация'}]({saved_images[archive_name]})"

    def inline(node, content_href: str) -> str:
        if isinstance(node, NavigableString):
            return str(node)
        if not isinstance(node, Tag):
            return ""
        name = (node.name or "").lower()
        if name in {"script", "style", "head", "title"}:
            return ""
        if name == "img":
            return image_markdown(node.get("src", ""), node.get("alt", ""), content_href)
        if name in {"svg", "math"}:
            return node.get_text(" ", strip=True)
        inner = "".join(inline(child, content_href) for child in node.children)
        if name in {"strong", "b"}:
            return f"**{inner}**" if inner.strip() else inner
        if name in {"em", "i"}:
            return f"*{inner}*" if inner.strip() else inner
        if name == "code":
            return f"`{inner}`"
        if name == "a":
            href = (node.get("href") or "").strip()
            if href.startswith(("https://", "http://", "mailto:")) and inner.strip():
                return f"[{inner}]({href})"
            return inner
        if name == "br":
            return "  \n"
        if name == "sup":
            return f"<sup>{inner}</sup>"
        if name == "sub":
            return f"<sub>{inner}</sub>"
        return inner

    def blocks(node, content_href: str, depth: int = 0) -> list[str]:
        if isinstance(node, NavigableString):
            value = str(node).strip()
            return [value] if value else []
        if not isinstance(node, Tag):
            return []
        name = (node.name or "").lower()
        if name in {"script", "style", "nav", "head", "title"}:
            return []
        if name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            text = "".join(inline(child, content_href) for child in node.children).strip()
            level = int(name[1])
            return [f"{'#' * level} {text}"] if text else []
        if name in {"p", "figcaption"}:
            text = "".join(inline(child, content_href) for child in node.children).strip()
            return [text] if text else []
        if name == "blockquote":
            parts = []
            for child in node.children:
                parts.extend(blocks(child, content_href, depth + 1))
            inner = "\n\n".join(parts)
            return ["\n".join("> " + line if line else ">" for line in inner.splitlines())] if inner.strip() else []
        if name in {"ul", "ol"}:
            result = []
            ordered = name == "ol"
            start = int(node.get("start", 1) or 1) if ordered else 1
            for index, li in enumerate(node.find_all("li", recursive=False), start):
                prefix = f"{index}. " if ordered else "- "
                text_parts = []
                nested_parts = []
                for child in li.children:
                    if isinstance(child, Tag) and child.name in {"ul", "ol"}:
                        nested_parts.extend(blocks(child, content_href, depth + 1))
                    else:
                        value = inline(child, content_href).strip()
                        if value:
                            text_parts.append(value)
                if text_parts:
                    first = re.sub(r"\s+", " ", " ".join(text_parts)).strip()
                    result.append("  " * depth + prefix + first)
                result.extend(nested_parts)
            return ["\n".join(result)] if result else []
        if name == "pre":
            code = node.get_text("\n").strip("\n")
            return [f"```\n{code}\n```"] if code else []
        if name == "hr":
            return ["---"]
        if name == "img":
            value = image_markdown(node.get("src", ""), node.get("alt", ""), content_href)
            return [value] if value else []
        if name == "table":
            rows = []
            for tr in node.find_all("tr"):
                cells = [re.sub(r"\s+", " ", cell.get_text(" ", strip=True)).replace("|", "\\|")
                         for cell in tr.find_all(["th", "td"], recursive=False)]
                if cells:
                    rows.append(cells)
            if not rows:
                return []
            width = max(map(len, rows))
            rows = [row + [""] * (width - len(row)) for row in rows]
            output = ["| " + " | ".join(rows[0]) + " |",
                      "| " + " | ".join(["---"] * width) + " |"]
            output.extend("| " + " | ".join(row) + " |" for row in rows[1:])
            return ["\n".join(output)]
        if name in {"html", "body", "div", "section", "article", "main", "figure"}:
            result = []
            for child in node.children:
                result.extend(blocks(child, content_href, depth))
            return result
        text_value = "".join(inline(child, content_href) for child in node.children).strip()
        if text_value:
            return [text_value]
        result = []
        for child in node.children:
            result.extend(blocks(child, content_href, depth))
        return result

    try:
        spine_items = []
        for entry in book.spine:
            item_id = entry[0] if isinstance(entry, tuple) else entry
            item = book.get_item_with_id(item_id)
            if item and item.get_type() == ITEM_DOCUMENT:
                spine_items.append(item)
        if not spine_items:
            spine_items = [item for item in book.get_items() if item.get_type() == ITEM_DOCUMENT]

        chapters = []
        for item in spine_items:
            soup = BeautifulSoup(item.get_content(), "html.parser")
            root = soup.body or soup
            rendered = []
            for child in root.children:
                rendered.extend(blocks(child, item.file_name))
            body = "\n\n".join(part.strip() for part in rendered if part and part.strip())
            if body:
                chapters.append(body)

        if not chapters:
            raise ValueError("В EPUB не найден читаемый текст.")
        return title, author, "\n\n".join(chapters).strip()
    finally:
        archive.close()


def convert_txt_to_markdown(txt_path: str | Path) -> tuple[str, str, str]:
    """Convert plain text into readable Markdown without rewriting its wording."""
    path = Path(txt_path)
    raw = path.read_bytes()
    text = None
    if raw.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        text = raw.decode("utf-32")
    if raw.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        text = raw.decode("utf-16")
    else:
        for encoding in ("utf-8-sig", "cp1251", "cp1252"):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
    if text is None:
        text = raw.decode("utf-8", errors="replace")

    text = text.replace("\ufeff", "").replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\x0c", "\n\n---\n\n")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    lines = text.split("\n")

    def is_heading(line: str, index: int) -> bool:
        value = line.strip()
        if not value or len(value) > 100:
            return False
        if re.match(r"^(глава|часть|раздел|chapter|part|section)\s+([\wIVXLCDM.-]+)", value, re.IGNORECASE):
            return True
        letters = [char for char in value if char.isalpha()]
        if len(letters) >= 4 and value == value.upper() and len(value) <= 90:
            return True
        previous_blank = index == 0 or not lines[index - 1].strip()
        next_blank = index + 1 == len(lines) or not lines[index + 1].strip()
        return previous_blank and next_blank and len(value) <= 75 and not re.search(r"[.!?;:]$", value)

    output = []
    paragraph = []

    def flush():
        if paragraph:
            output.append(" ".join(part.strip() for part in paragraph if part.strip()))
            paragraph.clear()

    index = 0
    while index < len(lines):
        line = lines[index].strip()
        if not line:
            flush()
            index += 1
            continue
        if re.match(r"^#{1,6}\s+", line):
            flush()
            output.append(line)
            index += 1
            continue
        if is_heading(line, index):
            flush()
            level = 1 if re.match(r"^(глава|часть|chapter|part)\b", line, re.IGNORECASE) else 2
            output.append(f"{'#' * level} {line}")
            index += 1
            continue
        if re.match(r"^(?:[-*+]\s+|\d+[.)]\s+)", line):
            flush()
            output.append(line)
            index += 1
            continue
        if line.startswith(">"):
            flush()
            output.append(line)
            index += 1
            continue
        paragraph.append(line)
        index += 1
    flush()
    return path.stem, "Автор не указан", "\n\n".join(output).strip()
