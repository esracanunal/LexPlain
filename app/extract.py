"""Yüklenen dosyalardan metin çıkarma: PDF, Word (.docx), düz metin ve fotoğraf."""
import io
import logging

from . import ai_engine

TEXT_EXT = {".txt", ".md"}
PDF_EXT = {".pdf"}
DOCX_EXT = {".docx"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
SUPPORTED_EXT = TEXT_EXT | PDF_EXT | DOCX_EXT | IMAGE_EXT


log = logging.getLogger("sade.extract")

# Kullanıcıya teknik ayrıntı gösterilmez; ayrıntı sunucu kaydına yazılır.
MSG_PDF_ENCRYPTED = "Bu PDF şifreli. Şifresini kaldırıp tekrar yükleyin ya da metni kopyalayıp yapıştırın."
MSG_PDF_UNREADABLE = "PDF dosyası okunamadı. Dosya bozuk olabilir; metni kopyalayıp yapıştırmayı deneyin."
MSG_DOCX_UNREADABLE = ("Word dosyası okunamadı. Dosya bozuk ya da gerçek bir .docx dosyası değil. "
                       "Eski .doc dosyalarını Word'de .docx olarak kaydedip tekrar yükleyin.")


class ExtractionError(Exception):
    """Kullanıcıya gösterilebilecek, anlaşılır hata mesajı taşır."""


def _ext(filename: str) -> str:
    name = (filename or "").lower()
    return name[name.rfind("."):] if "." in name else ""


def _from_txt(data: bytes) -> str:
    # Not Defteri "Unicode" seçeneği UTF-16 kaydeder; BOM'a bakılmadan cp1254 bunu bozuk metne çevirir.
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            pass
    if data and data.count(b"\x00") > len(data) // 4:  # BOM'suz UTF-16
        for enc in ("utf-16-le", "utf-16-be"):
            try:
                return data.decode(enc)
            except UnicodeDecodeError:
                continue
    for enc in ("utf-8-sig", "cp1254", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ExtractionError("Metin dosyasının karakter kodlaması okunamadı.")


def _from_pdf(data: bytes) -> str:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ExtractionError(MSG_PDF_ENCRYPTED)
        pages = [(page.extract_text() or "") for page in reader.pages]
    except ExtractionError:
        raise
    except Exception as exc:  # bozuk PDF
        log.warning("PDF okunamadı: %s", exc)
        if "decrypt" in str(exc).lower() or "encrypt" in str(exc).lower():
            raise ExtractionError(MSG_PDF_ENCRYPTED) from exc
        raise ExtractionError(MSG_PDF_UNREADABLE) from exc
    text = "\n\n".join(pages).strip()
    if len(text) < 20:
        return _from_scanned_pdf(data)
    return text


MAX_PAGES = 10


def _from_scanned_pdf(data: bytes) -> str:
    """Metin içermeyen (taranmış) PDF: sayfalar görüntüye çevrilip yapay zekâ ile okunur."""
    if not ai_engine.is_enabled():
        raise ExtractionError(
            "Bu PDF taranmış (resim) bir belge gibi görünüyor ve şu an fotoğraftan metin okuma kullanılamıyor. "
            "Metni kopyalayıp yapıştırın ya da sözleşmeyi Word dosyası olarak yükleyin."
        )
    import pypdfium2 as pdfium

    try:
        pdf = pdfium.PdfDocument(data)
        images = []
        for i in range(min(len(pdf), MAX_PAGES)):
            buf = io.BytesIO()
            pdf[i].render(scale=2).to_pil().save(buf, format="PNG")
            images.append(buf.getvalue())
    except Exception as exc:  # noqa: BLE001
        log.warning("Taranmış PDF görüntüye çevrilemedi: %s", exc)
        raise ExtractionError(MSG_PDF_UNREADABLE) from exc
    return "\n\n".join(_from_image(img, ".png") for img in images)


def _numbering(paragraph):
    """Paragrafın otomatik numaralandırma bilgisi: (numId, seviye) ya da None."""
    for element in (paragraph._p, getattr(paragraph.style, "element", None)):
        ppr = getattr(element, "pPr", None) if element is not None else None
        num = getattr(ppr, "numPr", None) if ppr is not None else None
        if num is not None and num.numId is not None:
            level = num.ilvl.val if num.ilvl is not None else 0
            return num.numId.val, level
    return None


def _from_docx(data: bytes) -> str:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:
        log.warning("Word dosyası okunamadı: %s", exc)
        raise ExtractionError(MSG_DOCX_UNREADABLE) from exc

    parts, counters = [], {}
    # Paragraflar ve tablolar belgedeki sırasıyla okunur (tablolar sona eklenmez).
    for child in document.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            paragraph = Paragraph(child, document)
            text = paragraph.text.strip()
            if not text:
                continue
            numbering = _numbering(paragraph)
            if numbering:
                # Word'ün otomatik numaraları metinde yoktur; madde başlığı olarak geri eklenir.
                num_id, level = numbering
                key = (num_id, level)
                counters[key] = counters.get(key, 0) + 1
                for deeper in [k for k in counters if k[0] == num_id and k[1] > level]:
                    counters.pop(deeper)
                text = (f"{counters[key]}. " if level == 0 else "- ") + text
            parts.append(text)
        elif tag == "tbl":
            for row in Table(child, document).rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    parts.append(" | ".join(dict.fromkeys(cells)))
    return "\n".join(parts)


def _from_image(data: bytes, ext: str) -> str:
    if not ai_engine.is_enabled():
        raise ExtractionError(
            "Fotoğraftan metin okuma şu an kullanılamıyor. Metni yapıştırın ya da sözleşmeyi PDF veya "
            "Word dosyası olarak yükleyin."
        )
    media = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}[ext]
    try:
        return ai_engine.transcribe_image(data, media)
    except ai_engine.AIError as exc:
        raise ExtractionError(
            "Fotoğraftaki metin şu an okunamadı. Birkaç dakika sonra tekrar deneyin ya da metni yapıştırın."
        ) from exc


def extract_images(files: list[tuple[str, bytes]]) -> str:
    """Birden fazla sayfa fotoğrafını dosya adına göre sıralayıp okur ve birleştirir."""
    if len(files) > MAX_PAGES:
        raise ExtractionError(f"En fazla {MAX_PAGES} sayfa fotoğrafı yükleyebilirsiniz.")
    if any(_ext(name) not in IMAGE_EXT for name, _ in files):
        raise ExtractionError("Birden fazla dosya yüklerken yalnızca sayfa fotoğrafları (JPG, PNG, WEBP) seçilebilir.")
    ordered = sorted(files, key=lambda f: _natural_key(f[0]))
    return "\n\n".join(_from_image(data, _ext(name)) for name, data in ordered)


def _natural_key(name: str):
    """'sayfa2' < 'sayfa10' olacak şekilde sıralama anahtarı."""
    import re

    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", name or "")]


def extract_text(filename: str, data: bytes) -> str:
    ext = _ext(filename)
    if ext not in SUPPORTED_EXT:
        raise ExtractionError(
            "Desteklenmeyen dosya türü. PDF, DOCX, TXT, JPG, PNG veya WEBP yükleyin."
        )
    if ext in TEXT_EXT:
        return _from_txt(data)
    if ext in PDF_EXT:
        return _from_pdf(data)
    if ext in DOCX_EXT:
        return _from_docx(data)
    return _from_image(data, ext)
