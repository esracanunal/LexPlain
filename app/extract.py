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


MSG_IMAGE_EMPTY = ("Fotoğrafta okunabilir bir metin bulunamadı. Fotoğrafın net olduğundan ve sözleşme sayfasının "
                   "tamamını gösterdiğinden emin olun.")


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


MAX_PAGES = 10          # tek seferde yapay zekâ ile okunabilecek en fazla sayfa (fotoğraf ya da taranmış PDF sayfası)
MIN_PAGE_CHARS = 20    # bundan az metin içeren PDF sayfası taranmış (görüntü) sayfa kabul edilir


def _page_list(indexes: list[int]) -> str:
    """[1, 3] -> '2. ve 4. sayfa'"""
    names = [f"{i + 1}." for i in indexes]
    joined = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " ve " + names[-1]
    return f"{joined} sayfa"


def _from_pdf(data: bytes, notes: list) -> str:
    """PDF'i sayfa sayfa okur. Metin katmanı olmayan (taranmış) her sayfa ayrıca yapay zekâ ile okunur.

    Önceki sürüm yalnızca PDF'in TAMAMI taranmışsa görüntü okumaya geçiyordu; metin ve tarama karışık
    PDF'lerde taranmış sayfalar sessizce atlanıyordu. Okunamayan sayfa artık kullanıcıya bildirilir.
    """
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

    scanned = [i for i, t in enumerate(pages) if len(t.strip()) < MIN_PAGE_CHARS]
    if not scanned:
        return "\n\n".join(pages).strip()

    if not ai_engine.is_enabled():
        if len(scanned) == len(pages):
            raise ExtractionError(
                "Bu PDF taranmış (resim) bir belge gibi görünüyor ve şu an fotoğraftan metin okuma kullanılamıyor. "
                "Metni kopyalayıp yapıştırın ya da sözleşmeyi Word dosyası olarak yükleyin."
            )
        notes.append(
            f"PDF'in {_page_list(scanned)}sında metin bulunamadı (taranmış görüntü olabilir) ve şu an fotoğraftan "
            "metin okuma kullanılamıyor; bu sayfalardaki maddeler incelenmedi."
        )
        return "\n\n".join(t for i, t in enumerate(pages) if i not in scanned).strip()

    if len(scanned) > MAX_PAGES:
        raise ExtractionError(
            f"Bu PDF'te metin yerine görüntü olarak taranmış {len(scanned)} sayfa var; tek seferde en fazla "
            f"{MAX_PAGES} taranmış sayfa okunabilir. Sözleşmeyi bölümlere ayırıp yükleyin ya da metnini yapıştırın."
        )

    unread = []
    for i, (text, blank) in _ocr_pdf_pages(data, scanned).items():
        if text:
            pages[i] = text
        elif not blank and len(pages[i].strip()) < MIN_PAGE_CHARS:
            unread.append(i)
    text = "\n\n".join(t for t in pages if t.strip()).strip()
    if unread:
        # OCR boş döndü ama sayfada içerik var: sayfa boş ayraç sanılıp sessizce atlanmaz.
        note = (f"PDF'in {_page_list(unread)}sı görüntü olarak taranmış ancak içindeki metin okunamadı; bu "
                "sayfalardaki maddeler incelenmedi. Sayfanın daha net bir fotoğrafını yükleyin ya da metnini yapıştırın.")
        if len(text) < MIN_PAGE_CHARS:
            raise ExtractionError(note)  # hiçbir sayfa okunamadıysa "metin çok kısa" yerine gerçek sebep söylenir
        notes.append(note)
    return text


# Bu orandan az koyu piksel içeren sayfa gerçekten boş (ayraç) sayfa kabul edilir.
BLANK_DARK_RATIO = 0.001


def _is_blank(image) -> bool:
    """Sayfa görüntüsü neredeyse tamamen beyaz mı? (tarama gürültüsüne karşı küçük bir pay bırakılır)"""
    hist = image.convert("L").histogram()
    dark = sum(hist[:200])
    return dark <= BLANK_DARK_RATIO * sum(hist)


def _ocr_pdf_pages(data: bytes, indexes: list[int]) -> dict:
    """Verilen PDF sayfalarını görüntüye çevirip yapay zekâ ile okur: {sayfa_no: (metin, boş_sayfa_mı)}.

    OCR'nin boş dönmesi tek başına "sayfa boş" anlamına gelmez: üzerinde içerik olan bir sayfada da
    okuma başarısız olabilir. Bu yüzden sayfanın gerçekten boş olup olmadığı görüntüden ayrıca kontrol edilir.
    """
    import pypdfium2 as pdfium

    try:
        pdf = pdfium.PdfDocument(data)
        images, blank = {}, {}
        for i in indexes:
            image = pdf[i].render(scale=2).to_pil()
            blank[i] = _is_blank(image)
            buf = io.BytesIO()
            image.save(buf, format="PNG")
            images[i] = buf.getvalue()
    except Exception as exc:  # noqa: BLE001
        log.warning("Taranmış PDF görüntüye çevrilemedi: %s", exc)
        raise ExtractionError(MSG_PDF_UNREADABLE) from exc
    out = {}
    for i, img in images.items():
        try:
            out[i] = (ai_engine.transcribe_image(img, "image/png"), blank[i])
        except ai_engine.EmptyImageError:
            out[i] = ("", blank[i])
        except ai_engine.AIError as exc:
            raise ExtractionError(
                f"PDF'in {i + 1}. sayfası taranmış görüntü olduğu için yapay zekâ ile okunmalı, ancak bu şu an "
                "yapılamadı. Birkaç dakika sonra tekrar deneyin ya da metni yapıştırın."
            ) from exc
    return out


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
    except ai_engine.EmptyImageError as exc:
        raise ExtractionError(MSG_IMAGE_EMPTY) from exc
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
    texts = []
    for name, data in ordered:
        try:
            texts.append(_from_image(data, _ext(name)))
        except ExtractionError as exc:
            if str(exc) == MSG_IMAGE_EMPTY:  # hangi sayfanın okunamadığı söylenir; sessizce atlanmaz
                raise ExtractionError(f"“{name}” adlı fotoğrafta okunabilir bir metin bulunamadı. "
                                      "Bu sayfanın daha net bir fotoğrafını yükleyin.") from exc
            raise
    return "\n\n".join(texts)


def _natural_key(name: str):
    """'sayfa2' < 'sayfa10' olacak şekilde sıralama anahtarı."""
    import re

    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", name or "")]


def extract_text_with_notes(filename: str, data: bytes) -> tuple[str, list[str]]:
    """Metni ve kullanıcıya gösterilecek notları (ör. okunamayan sayfalar) döndürür."""
    notes: list[str] = []
    ext = _ext(filename)
    if ext not in SUPPORTED_EXT:
        raise ExtractionError(
            "Desteklenmeyen dosya türü. PDF, DOCX, TXT, JPG, PNG veya WEBP yükleyin."
        )
    if ext in TEXT_EXT:
        return _from_txt(data), notes
    if ext in PDF_EXT:
        return _from_pdf(data, notes), notes
    if ext in DOCX_EXT:
        return _from_docx(data), notes
    return _from_image(data, ext), notes


def extract_text(filename: str, data: bytes) -> str:
    return extract_text_with_notes(filename, data)[0]
