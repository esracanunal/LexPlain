"""Teslim öncesi bildirilen hatalar: taslak karşılaştırma, görsel içerikli PDF sayfası, iki maddeli
sözleşme, Word madde işaretleri ve boş soru."""
import io

import pytest
from fastapi.testclient import TestClient

from app import ai_engine, splitter
from app.compare import compare
from app.extract import extract_text_with_notes
from app.main import app

client = TestClient(app)

UZUN_KIRA = (
    "KİRA SÖZLEŞMESİ\n\n"
    "MADDE 1 - Taraflar aşağıda imzası bulunanlardır ve bu sözleşme hükümlerine uymayı kabul eder.\n\n"
    "MADDE 2 - " + "Kiracı kiralananı özenle kullanır, komşulara saygı gösterir ve bina yönetim planına uyar. " * 6
    + "Aylık kira bedeli 25000 TL olup her ayın beşinde ödenir.\n\n"
    "MADDE 3 - Diğer hususlarda kanun hükümleri uygulanır.\n"
)

GIRISLI_KIRA = (
    "KİRA SÖZLEŞMESİ\n"
    "Kiracı: Ayşe Yılmaz\n"
    "Adres: Moda Cad. No: 5 Kadıköy\n"
    "Aylık kira bedeli: 25.000 TL\n"
    "Başlangıç tarihi: 01.09.2026\n\n"
    "MADDE 1 - Kiracı kirayı her ayın beşinde öder.\n\n"
    "MADDE 2 - Kiracı kiralananı özenle kullanır.\n\n"
    "MADDE 3 - Diğer hususlarda kanun hükümleri uygulanır.\n"
)


def _degisenler(eski, yeni):
    return [c for c in compare(eski, yeni, "kira", "kiraci")["degisiklikler"] if c["durum"] != "degismedi"]


def _farklar(degisiklik):
    return [s for s in degisiklik["fark"] if s["tip"] != "ayni"]


# ------------------------------------------------------------------ 1. madde içindeki küçük değişiklik
def test_uzun_maddede_yalnizca_tutar_degisince_fark_gosterilir():
    degisen = _degisenler(UZUN_KIRA, UZUN_KIRA.replace("25000 TL", "35000 TL"))
    assert len(degisen) == 1 and degisen[0]["durum"] == "degisti" and degisen[0]["bolum"] == "madde"
    farklar = _farklar(degisen[0])
    assert {"tip": "silindi", "metin": "25000"} in farklar
    assert {"tip": "eklendi", "metin": "35000"} in farklar


def test_api_uzerinden_tutar_degisikligi():
    r = client.post("/api/compare", json={"eski_metin": UZUN_KIRA, "yeni_metin": UZUN_KIRA.replace("25000", "35000"),
                                          "sozlesme_turu": "kira", "rol": "kiraci"})
    assert r.status_code == 200
    assert r.json()["ozet"]["degisen_madde"] == 1


def test_yalnizca_bosluk_farki_degisiklik_sayilmaz():
    yeni = UZUN_KIRA.replace("Aylık kira bedeli", "Aylık   kira\nbedeli")
    assert _degisenler(UZUN_KIRA, yeni) == []


# ------------------------------------------------------------------ 2. giriş bölümü
def test_giris_bolumundeki_kira_bedeli_degisikligi_sozlesme_bilgileri_altinda():
    sonuc = compare(GIRISLI_KIRA, GIRISLI_KIRA.replace("25.000 TL", "35.000 TL"), "kira", "kiraci")
    degisen = [c for c in sonuc["degisiklikler"] if c["durum"] == "degisti"]
    assert len(degisen) == 1
    assert degisen[0]["baslik"] == "Sözleşme bilgileri" and degisen[0]["bolum"] == "bilgiler"
    assert {"tip": "silindi", "metin": "25.000"} in _farklar(degisen[0])
    assert {"tip": "eklendi", "metin": "35.000"} in _farklar(degisen[0])
    assert sonuc["ozet"]["bilgiler_degisti"] is True and sonuc["ozet"]["degisen_madde"] == 0


def test_giris_bolumundeki_tarih_degisikligi():
    degisen = _degisenler(GIRISLI_KIRA, GIRISLI_KIRA.replace("01.09.2026", "01.10.2026"))
    assert [c["baslik"] for c in degisen] == ["Sözleşme bilgileri"]


def test_maskelenen_adres_degisince_deger_gostermeden_bildirilir():
    degisen = _degisenler(GIRISLI_KIRA, GIRISLI_KIRA.replace("Moda Cad. No: 5", "Bağdat Cad. No: 9"))
    assert len(degisen) == 1 and degisen[0]["baslik"] == "Sözleşme bilgileri"
    assert "kişisel bilgi" in degisen[0]["not"]
    assert "Bağdat" not in str(degisen[0])  # gizlilik: maskelenen değer cevapta yer almaz


def test_ayni_girisli_taslakta_fark_yok():
    assert compare(GIRISLI_KIRA, GIRISLI_KIRA, "kira", "kiraci")["degisiklikler"] == []


# ------------------------------------------------------------------ 3. aynı PDF sayfasındaki görsel madde
METIN_SATIRI = "MADDE 1 - Kiraci kira bedelini her ayin besinde banka hesabina oder."
GORSEL_MADDE = "MADDE 2 - Kiraci 2 aylik depozito oder ve depozito hicbir sekilde iade edilmez."


def _jpeg(w=600, h=60):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (w, h), "white")
    ImageDraw.Draw(im).text((10, 20), "MADDE 2 - Depozito iade edilmez.", fill="black")
    buf = io.BytesIO()
    im.save(buf, format="JPEG")
    return buf.getvalue(), w, h


def _metin_ve_gorsel_pdf(gorseller, filtre=b"/DCTDecode"):
    """Tek sayfa: seçilebilir bir satır ve altında görsel olarak eklenmiş içerik."""
    xobj = " ".join(f"/Im{k} {7 + k} 0 R" for k in range(len(gorseller)))
    cizim = "".join(f" q 400 0 0 40 40 {600 - 60 * k} cm /Im{k} Do Q" for k in range(len(gorseller)))
    akis = (f"BT /F1 11 Tf 40 760 Td ({METIN_SATIRI}) Tj ET" + cizim).encode()
    nesneler = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> "
         "/XObject << " + xobj + " >> >> /Contents 5 0 R >>").encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n" % len(akis) + akis + b"\nendstream",
        b"<< >>",
    ]
    for veri, w, h in gorseller:
        nesneler.append(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB "
                        b"/BitsPerComponent 8 /Filter %s /Length %d >>\nstream\n" % (w, h, filtre, len(veri))
                        + veri + b"\nendstream")
    out, konumlar = bytearray(b"%PDF-1.4\n"), []
    for i, nesne in enumerate(nesneler, 1):
        konumlar.append(len(out))
        out += b"%d 0 obj\n" % i + nesne + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(nesneler) + 1)
    out += b"".join(b"%010d 00000 n \n" % k for k in konumlar)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(nesneler) + 1, xref)
    return bytes(out)


def _okuyucu(monkeypatch, sonuc):
    cagrilar = []

    def transcribe(data, media):
        cagrilar.append(media)
        if isinstance(sonuc, Exception):
            raise sonuc
        return sonuc
    monkeypatch.setattr(ai_engine, "is_enabled", lambda: True)
    monkeypatch.setattr(ai_engine, "transcribe_image", transcribe)
    return cagrilar


def test_metin_sayfasindaki_gorsel_madde_rapora_girer(monkeypatch):
    cagrilar = _okuyucu(monkeypatch, GORSEL_MADDE)
    pdf = _metin_ve_gorsel_pdf([_jpeg()])
    r = client.post("/api/analyze-file", files={"dosya": ("s.pdf", pdf, "application/pdf")},
                    data={"sozlesme_turu": "kira", "rol": "kiraci", "mod": "kural"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert cagrilar == ["image/png"]
    assert "depozito hicbir sekilde iade edilmez" in j["metin"]
    assert any(f["id"].startswith("depozito_iade_yok") for f in j["bulgular"])
    assert "görselden okunan metin" in j["uyari"]


def test_yapay_zeka_yokken_gorsel_icerik_sayfa_numarasiyla_bildirilir(monkeypatch):
    monkeypatch.setattr(ai_engine, "is_enabled", lambda: False)
    metin, notlar = extract_text_with_notes("s.pdf", _metin_ve_gorsel_pdf([_jpeg()]))
    assert "MADDE 1" in metin
    assert len(notlar) == 1 and "1. sayfa" in notlar[0] and "incelenmedi" in notlar[0]


def test_yapay_zeka_hatasinda_gorsel_icerik_bildirilir(monkeypatch):
    _okuyucu(monkeypatch, ai_engine.AIError("kota"))
    _, notlar = extract_text_with_notes("s.pdf", _metin_ve_gorsel_pdf([_jpeg()]))
    assert len(notlar) == 1 and "1. sayfa" in notlar[0] and "okunamadı" in notlar[0]


def test_cozulemeyen_gorsel_sessizce_atlanmaz(monkeypatch):
    cagrilar = _okuyucu(monkeypatch, GORSEL_MADDE)
    _, notlar = extract_text_with_notes("s.pdf", _metin_ve_gorsel_pdf([_jpeg()], filtre=b"/JBIG2Decode"))
    assert cagrilar == []
    assert len(notlar) == 1 and "1. sayfa" in notlar[0] and "okunamadı" in notlar[0]


def test_yazisiz_gorsel_uyari_uretmez(monkeypatch):
    _okuyucu(monkeypatch, ai_engine.EmptyImageError("logo"))
    metin, notlar = extract_text_with_notes("s.pdf", _metin_ve_gorsel_pdf([_jpeg()]))
    assert metin == METIN_SATIRI and notlar == []


def test_ayni_gorsel_bir_kez_kucuk_ikon_hic_okunmaz(monkeypatch):
    cagrilar = _okuyucu(monkeypatch, GORSEL_MADDE)
    extract_text_with_notes("s.pdf", _metin_ve_gorsel_pdf([_jpeg(), _jpeg()]))
    assert len(cagrilar) == 1
    cagrilar.clear()
    _, notlar = extract_text_with_notes("s.pdf", _metin_ve_gorsel_pdf([_jpeg(60, 20)]))
    assert cagrilar == [] and notlar == []


# ------------------------------------------------------------------ 4. iki maddeli sözleşme
def test_iki_acik_madde_basligi_ayri_maddeler():
    metin = ("KİRA SÖZLEŞMESİ\n\nMADDE 1 - Kiracı kirayı her ayın beşinde öder.\n"
             "MADDE 2 - Kiracı kiralananı özenle kullanır.\n")
    maddeler = splitter.split_clauses(metin)
    govde = [m for m in maddeler if not m.preamble]
    assert [m.text for m in govde] == ["MADDE 1 - Kiracı kirayı her ayın beşinde öder.",
                                       "MADDE 2 - Kiracı kiralananı özenle kullanır."]
    for m in maddeler:  # kaynak konumları metindeki yerle birebir eşleşir
        assert metin[m.start:m.end] == m.text
    assert govde[0].start == metin.index("MADDE 1") and govde[1].start == metin.index("MADDE 2")


def test_iki_madde_api_cevabinda_ayri():
    metin = ("KİRA SÖZLEŞMESİ\n\nMADDE 1 - Kiracı kirayı her ayın beşinde banka hesabına öder.\n"
             "MADDE 2 - Kiracı kiralananı özenle kullanır ve olağan bakımını yapar.\n")
    j = client.post("/api/analyze", json={"metin": metin, "sozlesme_turu": "kira", "rol": "kiraci", "mod": "kural"}).json()
    basliklar = [m["text"][:7] for m in j["maddeler"] if not m["preamble"]]
    assert basliklar == ["MADDE 1", "MADDE 2"]


def test_iki_siradan_numarali_satir_madde_sayilmaz():
    metin = "Kiracı şu belgeleri getirir:\n1. Kimlik fotokopisi\n2. Maaş bordrosu\nBelgeler teslimde istenir."
    assert all(not m.text.startswith("2.") for m in splitter.split_clauses(metin))


# ------------------------------------------------------------------ 5. Word madde işaretleri
def test_word_madde_isaretli_ve_numarali_liste_ayri_aktarilir():
    import docx
    belge = docx.Document()
    belge.add_paragraph("KİRA SÖZLEŞMESİ")
    belge.add_paragraph("Kiracı kirayı zamanında öder.", style="List Number")
    belge.add_paragraph("Kiracı kiralananı özenle kullanır.", style="List Number")
    belge.add_paragraph("Elektrik", style="List Bullet")
    belge.add_paragraph("Su", style="List Bullet")
    buf = io.BytesIO()
    belge.save(buf)
    satirlar = extract_text_with_notes("s.docx", buf.getvalue())[0].splitlines()
    assert satirlar == ["KİRA SÖZLEŞMESİ", "1. Kiracı kirayı zamanında öder.", "2. Kiracı kiralananı özenle kullanır.",
                        "• Elektrik", "• Su"]


# ------------------------------------------------------------------ 6. boş soru
@pytest.mark.parametrize("soru", ["   ", "​ ​", " a "])
def test_bos_soru_422(soru):
    metin = open("samples/ornek_kira_sozlesmesi.txt", encoding="utf-8").read()
    assert client.post("/api/ask", json={"metin": metin, "soru": soru}).status_code == 422


def test_bosluklu_gecerli_soru_kabul_edilir():
    metin = open("samples/ornek_kira_sozlesmesi.txt", encoding="utf-8").read()
    r = client.post("/api/ask", json={"metin": metin, "soru": "  Depozito ne zaman iade edilir?  ", "rol": "kiraci"})
    assert r.status_code == 200
