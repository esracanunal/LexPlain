"""Karışık (metin + taranmış) PDF, 10 sayfa sınırı ve serbest rol alanının maskelenmesi."""
import io

import pytest

from app import ai_engine, analyzer
from app.extract import MAX_PAGES, ExtractionError, extract_text_with_notes

METIN_SAYFASI = "MADDE 1 - Kiraci kira bedelini her ayin besinde banka hesabina oder."
TARAMA_METNI = "MADDE 2 - Kiraci 4 aylik kira tutarinda depozito oder ve depozito iade edilmez."


def _metin_pdf(satir: str) -> bytes:
    """Ek kütüphane gerektirmeyen, tek sayfalık, seçilebilir metin içeren PDF."""
    akis = f"BT /F1 11 Tf 40 760 Td ({satir}) Tj ET".encode()
    nesneler = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n" % len(akis) + akis + b"\nendstream",
    ]
    out, konumlar = bytearray(b"%PDF-1.4\n"), []
    for i, nesne in enumerate(nesneler, 1):
        konumlar.append(len(out))
        out += b"%d 0 obj\n" % i + nesne + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(nesneler) + 1)
    out += b"".join(b"%010d 00000 n \n" % k for k in konumlar)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(nesneler) + 1, xref)
    return bytes(out)


def _taranmis_pdf(sayfa_sayisi: int) -> bytes:
    from PIL import Image
    sayfalar = [Image.new("RGB", (200, 280), "white") for _ in range(sayfa_sayisi)]
    buf = io.BytesIO()
    sayfalar[0].save(buf, format="PDF", save_all=True, append_images=sayfalar[1:])
    return buf.getvalue()


def _birlestir(*pdfler: bytes) -> bytes:
    from pypdf import PdfReader, PdfWriter
    writer = PdfWriter()
    for veri in pdfler:
        for sayfa in PdfReader(io.BytesIO(veri)).pages:
            writer.add_page(sayfa)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _sahte_okuma(monkeypatch, metinler):
    okunan = []
    it = iter(metinler)

    def transcribe(data, media):
        okunan.append(media)
        metin = next(it)
        if metin is None:
            raise ai_engine.EmptyImageError("boş")
        return metin
    monkeypatch.setattr(ai_engine, "is_enabled", lambda: True)
    monkeypatch.setattr(ai_engine, "transcribe_image", transcribe)
    return okunan


# ------------------------------------------------------------------ karışık PDF
def test_karisik_pdfte_taranmis_sayfa_da_okunur(monkeypatch):
    okunan = _sahte_okuma(monkeypatch, [TARAMA_METNI])
    metin, notlar = extract_text_with_notes("s.pdf", _birlestir(_metin_pdf(METIN_SAYFASI), _taranmis_pdf(1)))
    assert okunan == ["image/png"]               # yalnızca taranmış sayfa yapay zekâya gider
    assert metin.index("MADDE 1") < metin.index("MADDE 2")
    assert "depozito iade edilmez" in metin
    assert notlar == []


def test_yapay_zeka_yokken_atlanan_sayfa_bildirilir(monkeypatch):
    monkeypatch.setattr(ai_engine, "is_enabled", lambda: False)
    metin, notlar = extract_text_with_notes("s.pdf", _birlestir(_metin_pdf(METIN_SAYFASI), _taranmis_pdf(1)))
    assert "MADDE 1" in metin
    assert len(notlar) == 1 and "2. sayfa" in notlar[0] and "incelenmedi" in notlar[0]


def test_bos_ayrac_sayfasi_yuklemeyi_bozmaz_ama_bildirilir(monkeypatch):
    """Boş sayfa ile soluk yazılı sayfa pikselden güvenilir ayırt edilemez; ikisi de bildirilir."""
    _sahte_okuma(monkeypatch, [None])
    metin, notlar = extract_text_with_notes("s.pdf", _birlestir(_metin_pdf(METIN_SAYFASI), _taranmis_pdf(1)))
    assert "MADDE 1" in metin
    assert len(notlar) == 1 and "2. sayfasından metin çıkarılamadı" in notlar[0]


def test_tamami_metin_olan_pdf_yapay_zekaya_gitmez(monkeypatch):
    okunan = _sahte_okuma(monkeypatch, [])
    metin, _ = extract_text_with_notes("s.pdf", _metin_pdf(METIN_SAYFASI))
    assert "MADDE 1" in metin and okunan == []


def test_sayfa_okuma_hatasi_anlasilir_mesaj(monkeypatch):
    monkeypatch.setattr(ai_engine, "is_enabled", lambda: True)

    def hata(data, media):
        raise ai_engine.AIError("servis yok")
    monkeypatch.setattr(ai_engine, "transcribe_image", hata)
    with pytest.raises(ExtractionError, match="2. sayfası"):
        extract_text_with_notes("s.pdf", _birlestir(_metin_pdf(METIN_SAYFASI), _taranmis_pdf(1)))


# ------------------------------------------------------------------ 10 sayfa sınırı
def test_on_sayfayi_asan_taranmis_pdf_sessizce_kesilmez(monkeypatch):
    okunan = _sahte_okuma(monkeypatch, [TARAMA_METNI] * 20)
    with pytest.raises(ExtractionError, match=str(MAX_PAGES + 1)):
        extract_text_with_notes("s.pdf", _taranmis_pdf(MAX_PAGES + 1))
    assert okunan == []                          # kota harcanmadan reddedilir


def test_on_sayfalik_taranmis_pdf_tamamen_okunur(monkeypatch):
    sayfalar = [f"MADDE {i} - Sayfa {i} icindeki madde metni burada yer alir." for i in range(1, MAX_PAGES + 1)]
    okunan = _sahte_okuma(monkeypatch, sayfalar)
    metin, _ = extract_text_with_notes("s.pdf", _taranmis_pdf(MAX_PAGES))
    assert len(okunan) == MAX_PAGES
    assert f"MADDE {MAX_PAGES} -" in metin


# ------------------------------------------------------------------ serbest rol alanı (KVKK)
SOZLESME = ("SÖZLEŞME\n\nMADDE 1 - Taraflar aşağıda imzası bulunanlardır.\n\n"
            "MADDE 2 - Hizmet bedeli her ay peşin ödenir ve iade edilmez.\n\nMADDE 3 - Diğer hususlarda kanun uygulanır.\n")


def test_rol_alanindaki_eposta_yapay_zekaya_maskeli_gider(monkeypatch):
    gelen = {}

    def analyze(clauses, ctype, role, role_note=""):
        gelen["rol"] = role_note
        return {"sozlesme_turu": ctype, "genel_ozet": "", "bulgular": [], "eksik_maddeler": [],
                "onemli_tarihler": [], "sorulacak_sorular": []}
    monkeypatch.setattr(ai_engine, "is_enabled", lambda: True)
    monkeypatch.setattr(ai_engine, "analyze", analyze)
    r = analyzer.analyze(SOZLESME, "diger", "taraf", "ai", "Kursiyer, ayse.kaya@ornek.com")
    assert "ayse.kaya@ornek.com" not in gelen["rol"]
    assert "ayse.kaya@ornek.com" not in r["rol_ad"]


def test_soru_cevapta_rol_alani_maskeli_gider(monkeypatch):
    gelen = {}

    def ask(question, clauses, ctype, role, history, role_note=""):
        gelen["rol"] = role_note
        return "Cevap [m3]."
    monkeypatch.setattr(ai_engine, "is_enabled", lambda: True)
    monkeypatch.setattr(ai_engine, "ask", ask)
    analyzer.answer_question(SOZLESME, "İade var mı?", "diger", "taraf", [], "Müşteri, tel 0532 111 22 33")
    assert "0532 111 22 33" not in gelen["rol"]


# ------------------------------------------------------------------ OCR boş döndüğünde
def _icerikli_taranmis_pdf() -> bytes:
    """Üzerinde yazı benzeri koyu satırlar olan (boş olmayan) taranmış sayfa."""
    from PIL import Image, ImageDraw
    sayfa = Image.new("RGB", (200, 280), "white")
    cizim = ImageDraw.Draw(sayfa)
    for y in range(30, 250, 18):
        cizim.rectangle([20, y, 180, y + 6], fill="black")
    buf = io.BytesIO()
    sayfa.save(buf, format="PDF")
    return buf.getvalue()


def test_icerikli_sayfada_ocr_bos_donerse_uyari_verilir(monkeypatch):
    """İçinde madde olan taranmış sayfada OCR boş dönerse sayfa boş ayraç sanılıp sessizce atlanmaz."""
    _sahte_okuma(monkeypatch, [None])
    metin, notlar = extract_text_with_notes("s.pdf", _birlestir(_metin_pdf(METIN_SAYFASI), _icerikli_taranmis_pdf()))
    assert "MADDE 1" in metin
    assert len(notlar) == 1 and "2. sayfasından metin çıkarılamadı" in notlar[0]
    assert "analize dahil edilmedi" in notlar[0]


def test_hicbir_sayfa_okunamazsa_gercek_sebep_soylenir(monkeypatch):
    _sahte_okuma(monkeypatch, [None])
    with pytest.raises(ExtractionError, match="çıkarılamadı"):
        extract_text_with_notes("s.pdf", _icerikli_taranmis_pdf())


def _tek_satirli_sayfa_pdf(renk) -> bytes:
    """Geniş beyaz A4 zeminde tek satırlık depozito maddesi (seyrek siyah ya da açık gri yazı)."""
    from PIL import Image, ImageDraw
    sayfa = Image.new("RGB", (1240, 1754), "white")
    ImageDraw.Draw(sayfa).text((100, 200), "MADDE 2 - Depozito 4 aylik kira bedelidir ve iade edilmez.", fill=renk)
    buf = io.BytesIO()
    sayfa.save(buf, format="PDF")
    return buf.getvalue()


SEYREK_SIYAH = (0, 0, 0)
ACIK_GRI = (215, 215, 215)


@pytest.mark.parametrize("renk", [SEYREK_SIYAH, ACIK_GRI], ids=["seyrek-siyah", "acik-gri"])
def test_soluk_ya_da_seyrek_yazili_sayfa_bos_sayilmaz(monkeypatch, renk):
    _sahte_okuma(monkeypatch, [None])
    pdf = _birlestir(_metin_pdf(METIN_SAYFASI), _tek_satirli_sayfa_pdf(renk))
    _, notlar = extract_text_with_notes("s.pdf", pdf)
    assert len(notlar) == 1 and "2. sayfasından metin çıkarılamadı" in notlar[0]


def test_birden_fazla_okunamayan_sayfa_birlikte_bildirilir(monkeypatch):
    _sahte_okuma(monkeypatch, [None, None])
    pdf = _birlestir(_metin_pdf(METIN_SAYFASI), _tek_satirli_sayfa_pdf(ACIK_GRI), _tek_satirli_sayfa_pdf(SEYREK_SIYAH))
    _, notlar = extract_text_with_notes("s.pdf", pdf)
    assert "2. ve 3. sayfasından metin çıkarılamadı" in notlar[0] and "Bu sayfalar" in notlar[0]


def test_bos_okunan_fotograf_adiyla_bildirilir(monkeypatch):
    from app.extract import extract_images
    _sahte_okuma(monkeypatch, ["MADDE 1 - Kiraci kira bedelini her ay banka hesabina oder.", None])
    with pytest.raises(ExtractionError, match="sayfa2.jpg"):
        extract_images([("sayfa1.jpg", b"a"), ("sayfa2.jpg", b"b")])
