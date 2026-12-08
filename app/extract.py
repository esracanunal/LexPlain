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


# Görüntüye çevrilen sayfanın uzun kenarı en fazla bu kadar piksel olur. Ölçek sabit olsaydı, sayfa boyutu
# çok büyük yazılmış birkaç yüz baytlık bir PDF sunucuda gigabaytlarca bellek tüketebilirdi.
MAX_RENDER_PX = 2400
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
    # Seçilebilir metni olan sayfalara görsel olarak eklenmiş içerik (ör. resim olarak yapıştırılmış bir madde)
    # ayrıca okunur; okunamazsa sayfa numarasıyla bildirilir.
    _read_embedded_images(reader, [i for i in range(len(pages)) if i not in scanned], pages, notes)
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
    for i, text in _ocr_pdf_pages(data, scanned).items():
        if text:
            pages[i] = text
        else:
            unread.append(i)
    text = "\n\n".join(t for t in pages if t.strip()).strip()
    if unread:
        # OCR'nin boş dönmesi sayfanın boş olduğunu kanıtlamaz: tek satırlık bir madde ya da açık gri yazı da
        # okunamayabilir. Pikselden "boş sayfa" tahmini yapılmaz; metin çıkarılamayan her sayfa bildirilir.
        note = (f"PDF'in {_page_list(unread)}sından metin çıkarılamadı. "
                f"{'Bu sayfa' if len(unread) == 1 else 'Bu sayfalar'} analize dahil edilmedi; sayfada madde varsa "
                "daha net bir taramasını yükleyin ya da metnini yapıştırın.")
        if len(text) < MIN_PAGE_CHARS:
            raise ExtractionError(note)  # hiçbir sayfa okunamadıysa "metin çok kısa" yerine gerçek sebep söylenir
        notes.append(note)
    return text


# Bundan küçük görseller (ikon, imza, küçük logo) okunmaz; tek satırlık bir yazı görseli bu sınırların üstündedir.
MIN_IMAGE_WIDTH, MIN_IMAGE_HEIGHT, MIN_IMAGE_AREA = 120, 24, 12_000


def _embedded_images(reader, indexes: list[int]):
    """Metin katmanı olan sayfalardaki görselleri toplar.

    Dönüş: ({sayfa: [görsel_anahtarı]}, {görsel_anahtarı: png}, [görselleri çözülemeyen sayfalar]).
    Aynı görsel (ör. her sayfadaki antet logosu) bir kez okunsun diye içeriğinin özetiyle anahtarlanır.
    """
    import hashlib

    def small(w, h) -> bool:
        return w < MIN_IMAGE_WIDTH or h < MIN_IMAGE_HEIGHT or w * h < MIN_IMAGE_AREA

    by_page, images, failed = {}, {}, []
    for i in indexes:
        page = reader.pages[i]
        try:
            # Görseller tek tek istenir: toplu gezinmede pypdf çözemediği görseli hata vermeden atlıyor.
            names = list(page.images.keys())
        except Exception as exc:  # noqa: BLE001
            log.warning("PDF %d. sayfasındaki görseller listelenemedi: %s", i + 1, exc)
            failed.append(i)
            continue
        for name in names:
            try:
                pil = page.images[name].image
                if pil is None:
                    raise ValueError("görsel verisi yok")
                if small(*pil.size):
                    continue
                buf = io.BytesIO()
                pil.convert("RGB").save(buf, format="PNG")
            except Exception as exc:  # noqa: BLE001  desteklenmeyen sıkıştırma (ör. JBIG2) vb.
                if small(*_declared_size(page, name)):
                    continue  # çözülemeyen ama çok küçük görsel (ikon): uyarıya gerek yok
                log.warning("PDF %d. sayfasındaki %s görseli çözülemedi: %s", i + 1, name, exc)
                if i not in failed:
                    failed.append(i)
                continue
            png = buf.getvalue()
            key = hashlib.sha1(png).hexdigest()
            images.setdefault(key, png)
            if key not in by_page.setdefault(i, []):
                by_page[i].append(key)
    return by_page, images, failed


def _declared_size(page, name: str) -> tuple[int, int]:
    """Görseli çözmeden, PDF'te yazan /Width ve /Height değerleri. Bulunamazsa büyük kabul edilir."""
    try:
        obj = page
        for part in name.strip("/").split("/"):  # iç içe formlar: "/Fm0/Im0"
            obj = obj["/Resources"]["/XObject"]["/" + part].get_object()
        return int(obj["/Width"]), int(obj["/Height"])
    except Exception:  # noqa: BLE001  satır içi görsel vb.
        return 10**6, 10**6


def _read_embedded_images(reader, indexes: list[int], pages: list, notes: list) -> None:
    """Metin sayfalarındaki görsellerin yazısını yapay zekâ ile okuyup o sayfanın sonuna ekler.

    Önceki sürüm, sayfada 20 karakterden fazla seçilebilir metin varsa görsellere hiç bakmıyordu; görsel
    olarak eklenmiş bir madde (ör. depozito maddesi) sessizce analiz dışında kalıyordu.
    """
    by_page, images, failed = _embedded_images(reader, indexes)
    if not by_page and not failed:
        return
    if not ai_engine.is_enabled():
        affected = sorted(set(by_page) | set(failed))
        notes.append(
            f"PDF'in {_page_list(affected)}sında görsel olarak eklenmiş içerik var ve şu an fotoğraftan metin okuma "
            "kullanılamıyor; bu görsellerdeki yazılar (varsa) incelenmedi. Metni yapıştırarak tekrar deneyin."
        )
        return

    results = {}  # görsel_anahtarı -> metin ("" = yazı yok, None = okunamadı)
    for n, (key, png) in enumerate(images.items()):
        if n >= MAX_PAGES:
            results[key] = None  # tek seferde okunabilecek görsel sınırı
            continue
        try:
            results[key] = ai_engine.transcribe_image(png, "image/png")
        except ai_engine.EmptyImageError:
            results[key] = ""  # yazı içermeyen görsel (logo, fotoğraf): incelendi, eklenecek metin yok
        except ai_engine.AIError as exc:
            log.warning("PDF görseli okunamadı: %s", exc)
            results[key] = None

    read, unread = [], set(failed)
    for i, keys in sorted(by_page.items()):
        if any(results[k] is None for k in keys):
            unread.add(i)
        texts = [results[k].strip() for k in keys if results[k] and results[k].strip()]
        if texts:
            pages[i] = "\n\n".join([pages[i].rstrip(), *texts])
            read.append(i)
    if read:
        notes.append(f"PDF'in {_page_list(read)}sındaki görselden okunan metin de analize eklendi.")
    if unread:
        notes.append(
            f"PDF'in {_page_list(sorted(unread))}sındaki görsel içerik okunamadı; bu görsellerdeki maddeler (varsa) "
            "incelenmedi. Metni yapıştırarak ya da daha sonra tekrar deneyin."
        )


def _render_scale(width_pt: float, height_pt: float) -> float:
    """A4 gibi normal sayfalarda 2 kat; çok büyük sayfalarda uzun kenar MAX_RENDER_PX'i geçmeyecek kadar."""
    longest = max(width_pt, height_pt, 1.0)
    return min(2.0, MAX_RENDER_PX / longest)


def _ocr_pdf_pages(data: bytes, indexes: list[int]) -> dict:
    """Verilen PDF sayfalarını görüntüye çevirip yapay zekâ ile okur: {sayfa_no: metin}.

    Okunabilir metin bulunamayan sayfa için boş metin döner; çağıran taraf bu sayfayı kullanıcıya bildirir.
    """
    import pypdfium2 as pdfium

    try:
        pdf = pdfium.PdfDocument(data)
        images = {}
        for i in indexes:
            page = pdf[i]
            buf = io.BytesIO()
            page.render(scale=_render_scale(page.get_width(), page.get_height())).to_pil().save(buf, format="PNG")
            images[i] = buf.getvalue()
    except Exception as exc:  # noqa: BLE001
        log.warning("Taranmış PDF görüntüye çevrilemedi: %s", exc)
        raise ExtractionError(MSG_PDF_UNREADABLE) from exc
    out = {}
    for i, img in images.items():
        try:
            out[i] = ai_engine.transcribe_image(img, "image/png")
        except ai_engine.EmptyImageError:
            out[i] = ""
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


def _list_formats(document) -> dict:
    """Word listelerinin biçimi: {(numId, seviye): (numFmt, başlangıç)}.

    numFmt "bullet" ise madde işaretli, "decimal" ise numaralı listedir. Bilgi okunamazsa boş sözlük döner
    ve numaralı liste varsayılır (önceki davranış).
    """
    from docx.oxml.ns import qn

    try:
        root = document.part.numbering_part.element
    except Exception:  # noqa: BLE001  numaralandırma tanımı olmayan belge
        return {}

    def as_int(value, default):
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    abstract = {}
    for a in root.findall(qn("w:abstractNum")):
        levels = {}
        for lvl in a.findall(qn("w:lvl")):
            fmt, start = lvl.find(qn("w:numFmt")), lvl.find(qn("w:start"))
            levels[as_int(lvl.get(qn("w:ilvl")), 0)] = (
                fmt.get(qn("w:val")) if fmt is not None else "decimal",
                as_int(start.get(qn("w:val")), 1) if start is not None else 1,
            )
        abstract[a.get(qn("w:abstractNumId"))] = levels
    out = {}
    for num in root.findall(qn("w:num")):
        ref = num.find(qn("w:abstractNumId"))
        levels = dict(abstract.get(ref.get(qn("w:val")) if ref is not None else None, {}))
        for override in num.findall(qn("w:lvlOverride")):
            level, start = as_int(override.get(qn("w:ilvl")), 0), override.find(qn("w:startOverride"))
            if start is not None and level in levels:
                levels[level] = (levels[level][0], as_int(start.get(qn("w:val")), 1))
        for level, value in levels.items():
            out[(as_int(num.get(qn("w:numId")), -1), level)] = value
    return out


def _to_letter(n: int) -> str:
    """1 -> a, 26 -> z, 27 -> aa"""
    out = ""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out = chr(ord("a") + rem) + out
    return out


def _list_prefix(fmt: str, level: int, number: int) -> str:
    """Word'ün ekranda gösterdiği liste işaretinin metin karşılığı."""
    if fmt == "bullet":
        return "• "  # madde işareti numaraya dönüşmez; "1." ile başlamadığı için madde başlığı da sanılmaz
    if fmt == "none":
        return ""
    if level > 0:
        return "- "  # alt seviyeler madde başlığı sayılmasın
    if fmt in ("lowerLetter", "upperLetter"):
        letter = _to_letter(number)
        return f"{letter.upper() if fmt == 'upperLetter' else letter}) "
    return f"{number}. "


def _from_docx(data: bytes) -> str:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:
        log.warning("Word dosyası okunamadı: %s", exc)
        raise ExtractionError(MSG_DOCX_UNREADABLE) from exc

    formats = _list_formats(document)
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
                # Madde işaretli liste "•", numaralı liste "1." olarak aktarılır.
                num_id, level = numbering
                key = (num_id, level)
                fmt, start = formats.get(key, ("decimal", 1))
                counters[key] = counters.get(key, start - 1) + 1
                for deeper in [k for k in counters if k[0] == num_id and k[1] > level]:
                    counters.pop(deeper)
                text = _list_prefix(fmt, level, counters[key]) + text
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
