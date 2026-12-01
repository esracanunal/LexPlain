"""Issue: dosyadan metin çıkarma ve metin normalleştirme."""
import io

import pytest

from app import analyzer
from app.extract import MSG_DOCX_UNREADABLE, MSG_PDF_UNREADABLE, ExtractionError, extract_text
from app.report import detect_contract_type
from app.textutil import normalize_space

RISKLI_KIRA = ("KİRA SÖZLEŞMESİ\n\nMADDE 1 - Kiracı, sözleşme ile birlikte tarihsiz bir tahliye taahhüdü verir.\n\n"
               "MADDE 2 - Kiracı kiralanandaki her türlü tamir masrafını öder.\n\n"
               "MADDE 3 - Kiraya veren dilediği zaman habersiz olarak eve girebilir.\n")


def _bulgular(metin, tur="kira"):
    return sorted({f["id"].rsplit("-", 1)[0] for f in analyzer.analyze(metin, tur, "kiraci", "kural")["bulgular"]})


def test_utf16_metin_dosyasi_okunur():
    metin = extract_text("a.txt", RISKLI_KIRA.encode("utf-16"))
    assert "tahliye taahhüdü" in metin


def test_satir_kirilmasi_riskleri_gizlemez():
    kirik = ("KİRA SÖZLEŞMESİ\n\nMADDE 1 - Kiracı, sözleşme ile birlikte tarihsiz bir tahliye\ntaahhüdü verir.\n\n"
             "MADDE 2 - Kiracı kiralanandaki her türlü\ntamir masrafını öder.\n\n"
             "MADDE 3 - Kiraya veren dilediği zaman habersiz olarak eve\ngirebilir.\n")
    assert _bulgular(kirik) == _bulgular(RISKLI_KIRA)


def test_satir_birlestirme_madde_basliklarini_korur():
    metin = normalize_space("SÖZLEŞME\nMADDE 1 - Bir.\nMADDE 2 - İki\nsatır.\n3. Üç.")
    assert metin == "SÖZLEŞME\nMADDE 1 - Bir.\nMADDE 2 - İki satır.\n3. Üç."


def test_satir_sonu_heceleme_birlesir():
    assert normalize_space("Kiracı tah-\nliye eder.") == "Kiracı tahliye eder."


def test_turkce_karaktersiz_metin_ayni_bulgulari_verir():
    ascii_metin = RISKLI_KIRA.translate(str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU"))
    assert _bulgular(ascii_metin) == _bulgular(RISKLI_KIRA)
    assert _bulgular(ascii_metin.upper()) == _bulgular(RISKLI_KIRA)


def test_turkce_karaktersiz_tur_tespiti():
    ascii_metin = RISKLI_KIRA.translate(str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU"))
    assert detect_contract_type(ascii_metin) == "kira"


def _docx(paragraflar, tablo_sonra=None):
    import docx
    d = docx.Document()
    d.add_heading("KİRA SÖZLEŞMESİ", 1)
    for i, p in enumerate(paragraflar):
        d.add_paragraph(p, style="List Number")
        if tablo_sonra is not None and i == tablo_sonra:
            t = d.add_table(rows=1, cols=2)
            t.cell(0, 0).text = "Kira bedeli"
            t.cell(0, 1).text = "15.000 TL"
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def test_word_tablosu_yerinde_okunur():
    metin = extract_text("a.docx", _docx(["Birinci madde.", "İkinci madde.", "Üçüncü madde."], tablo_sonra=0))
    assert metin.index("Kira bedeli") < metin.index("İkinci madde")


def test_word_numarali_liste_numaralari_korunur():
    metin = extract_text("a.docx", _docx(["Kira bedeli 10.000 TL'dir.", "Depozito 2 aylıktır.", "Süre 1 yıldır."]))
    assert "1. Kira bedeli" in metin and "3. Süre" in metin
    maddeler = analyzer.analyze(metin, "kira", "kiraci", "kural")["maddeler"]
    assert maddeler[0]["preamble"] is True and len(maddeler) == 4


@pytest.mark.parametrize("ad,veri,beklenen", [
    ("a.pdf", b"bozuk pdf", MSG_PDF_UNREADABLE),
    ("a.docx", b"bozuk docx", MSG_DOCX_UNREADABLE),
])
def test_hata_mesajlari_turkce_ve_teknik_ayrintisiz(ad, veri, beklenen):
    with pytest.raises(ExtractionError) as e:
        extract_text(ad, veri)
    assert str(e.value) == beklenen
