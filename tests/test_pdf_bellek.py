"""Taranmış PDF sayfası görüntüye çevrilirken bellek tüketimi sayfa boyutuyla sınırsız büyümemeli."""
import io

from pypdf import PdfWriter

from app import ai_engine, extract


def _bos_pdf(boyut_pt: int) -> bytes:
    w = PdfWriter()
    w.add_blank_page(boyut_pt, boyut_pt)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def test_normal_sayfa_iki_kat_olcekle_islenir():
    assert extract._render_scale(595, 842) == 2.0  # A4


def test_dev_sayfanin_uzun_kenari_sinirlanir():
    scale = extract._render_scale(6000, 6000)
    assert 6000 * scale <= extract.MAX_RENDER_PX


def test_dev_sayfali_kucuk_pdf_sinirli_boyutta_goruntuye_cevrilir(monkeypatch):
    goruntuler = []

    def sahte_ocr(data, media_type):
        goruntuler.append(data)
        return "MADDE 1 - Kiracı kirayı her ayın beşinde banka hesabına öder."

    monkeypatch.setattr(ai_engine, "is_enabled", lambda: True)
    monkeypatch.setattr(ai_engine, "transcribe_image", sahte_ocr)
    extract.extract_text("dev.pdf", _bos_pdf(6000))  # 6000 pt; sabit 2 kat ölçekte 12000x12000 piksel olurdu

    from PIL import Image
    genislik, yukseklik = Image.open(io.BytesIO(goruntuler[0])).size
    assert max(genislik, yukseklik) <= extract.MAX_RENDER_PX
