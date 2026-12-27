from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from book_import import convert_epub_to_markdown, convert_txt_to_markdown


def test_txt_conversion_handles_windows_russian_encoding(tmp_path):
    source = tmp_path / "sample.txt"
    source.write_bytes("ГЛАВА 1\n\nПервый абзац\nпродолжается на следующей строке.\n\n- пункт списка\n".encode("cp1251"))

    title, author, markdown = convert_txt_to_markdown(source)

    assert title == "sample"
    assert author == "Автор не указан"
    assert "# ГЛАВА 1" in markdown
    assert "Первый абзац продолжается на следующей строке." in markdown
    assert "- пункт списка" in markdown


def test_txt_conversion_does_not_double_existing_markdown_headings(tmp_path):
    source = tmp_path / "marked.txt"
    source.write_text("# Уже заголовок\n\nТекст.", encoding="utf-8")

    _, _, markdown = convert_txt_to_markdown(source)

    assert markdown.startswith("# Уже заголовок")
    assert "## # Уже заголовок" not in markdown


def test_epub_conversion_preserves_structure_and_extracts_images(tmp_path):
    from ebooklib import epub

    source = tmp_path / "sample.epub"
    images_dir = tmp_path / "book" / "images"

    book = epub.EpubBook()
    book.set_identifier("sample-id")
    book.set_title("Тестовая книга")
    book.set_language("ru")
    book.add_author("Тестовый автор")

    chapter = epub.EpubHtml(title="Глава 1", file_name="text/chapter1.xhtml", lang="ru")
    chapter.content = (
        '<html xmlns="http://www.w3.org/1999/xhtml"><body>'
        '<h1>Глава 1</h1><p>Обычный <strong>жирный</strong> текст.</p>'
        '<blockquote><p>Цитата.</p></blockquote>'
        '<ol><li>Первый пункт<ul><li>Вложенный пункт</li></ul></li></ol>'
        '<img src="../images/figure.png" alt="Схема"/>'
        '</body></html>'
    )
    image = epub.EpubItem(
        uid="figure",
        file_name="images/figure.png",
        media_type="image/png",
        content=b"not-a-real-png-but-a-zip-member",
    )
    book.add_item(chapter)
    book.add_item(image)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", chapter]
    epub.write_epub(str(source), book)

    title, author, markdown = convert_epub_to_markdown(source, images_dir)

    assert title == "Тестовая книга"
    assert author == "Тестовый автор"
    assert "# Глава 1" in markdown
    assert "**жирный**" in markdown
    assert "> Цитата." in markdown
    assert "- Вложенный пункт" in markdown
    assert "![Схема](images/0001_figure.png)" in markdown
    assert (images_dir / "0001_figure.png").read_bytes() == image.content
