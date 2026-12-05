"""Özellik: çok sayfalı fotoğraf yükleme ve taranmış PDF."""
import io

from fastapi.testclient import TestClient

from app import ai_engine
from app.main import app

client = TestClient(app)
SAYFALAR = {
    b"foto1": "KİRA SÖZLEŞMESİ\nMADDE 1 - Kiracı, sözleşmeyle birlikte tarihsiz tahliye taahhüdü verir.",
    b"foto2": "MADDE 2 - Depozito 2 aylık kiradır ve tahliyede iade edilir.",
    b"foto3": "MADDE 3 - Kira süresi 1 yıldır. Kira banka hesabına ödenir.",
}


def _sahte_okuma(monkeypatch):
    okunan = []

    def transcribe(data, media):
        okunan.append(data)
        return SAYFALAR[data]
    monkeypatch.setattr(ai_engine, "is_enabled", lambda: True)
    monkeypatch.setattr(ai_engine, "transcribe_image", transcribe)
    return okunan


def test_birden_fazla_fotograf_sirayla_birlestirilir(monkeypatch):
    okunan = _sahte_okuma(monkeypatch)
    dosyalar = [("dosya", (f"sayfa{i}.jpg", veri, "image/jpeg")) for i, veri in enumerate(SAYFALAR, 1)]
    r = client.post("/api/analyze-file", files=dosyalar, data={"sozlesme_turu": "kira", "rol": "kiraci", "mod": "kural"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert okunan == list(SAYFALAR)
    assert j["metin"].index("MADDE 1") < j["metin"].index("MADDE 2") < j["metin"].index("MADDE 3")
    assert j["dosya_adi"] == "3 sayfa fotoğraf"
    assert any(f["id"].startswith("tahliye_taahhudu") for f in j["bulgular"])


def test_fotograflar_dosya_adina_gore_siralanir(monkeypatch):
    okunan = _sahte_okuma(monkeypatch)
    dosyalar = [("dosya", ("sayfa2.jpg", b"foto2", "image/jpeg")), ("dosya", ("sayfa1.jpg", b"foto1", "image/jpeg"))]
    client.post("/api/analyze-file", files=dosyalar, data={"sozlesme_turu": "kira", "rol": "kiraci", "mod": "kural"})
    assert okunan == [b"foto1", b"foto2"]


def test_coklu_yuklemede_yalnizca_fotograf_kabul_edilir(monkeypatch):
    _sahte_okuma(monkeypatch)
    dosyalar = [("dosya", ("a.jpg", b"foto1", "image/jpeg")), ("dosya", ("b.pdf", b"%PDF", "application/pdf"))]
    r = client.post("/api/analyze-file", files=dosyalar, data={"mod": "kural"})
    assert r.status_code == 422
    assert "fotoğraf" in r.json()["detail"]


def test_en_fazla_10_sayfa(monkeypatch):
    _sahte_okuma(monkeypatch)
    dosyalar = [("dosya", (f"s{i}.jpg", b"foto1", "image/jpeg")) for i in range(11)]
    r = client.post("/api/analyze-file", files=dosyalar, data={"mod": "kural"})
    assert r.status_code == 422


def _taranmis_pdf(sayfa_sayisi=2):
    from PIL import Image
    sayfalar = [Image.new("RGB", (200, 280), "white") for _ in range(sayfa_sayisi)]
    buf = io.BytesIO()
    sayfalar[0].save(buf, format="PDF", save_all=True, append_images=sayfalar[1:])
    return buf.getvalue()


def test_taranmis_pdf_sayfa_sayfa_okunur(monkeypatch):
    sayfalar = iter(SAYFALAR.values())
    okunan = []

    def transcribe(data, media):
        okunan.append(media)
        return next(sayfalar)
    monkeypatch.setattr(ai_engine, "is_enabled", lambda: True)
    monkeypatch.setattr(ai_engine, "transcribe_image", transcribe)
    r = client.post("/api/analyze-file", files={"dosya": ("tarama.pdf", _taranmis_pdf(2), "application/pdf")},
                    data={"sozlesme_turu": "kira", "rol": "kiraci", "mod": "kural"})
    assert r.status_code == 200, r.text
    assert okunan == ["image/png", "image/png"]
    assert "MADDE 2" in r.json()["metin"]


def test_taranmis_pdf_yapay_zeka_yokken_anlasilir_mesaj(monkeypatch):
    monkeypatch.setattr(ai_engine, "is_enabled", lambda: False)
    r = client.post("/api/analyze-file", files={"dosya": ("tarama.pdf", _taranmis_pdf(1), "application/pdf")},
                    data={"mod": "kural"})
    assert r.status_code == 422
    assert "taranmış" in r.json()["detail"]


def test_karisik_pdfte_atlanan_sayfa_uyari_kutusunda_gorunur(monkeypatch):
    from tests.test_pdf_ve_rol import _birlestir, _metin_pdf
    monkeypatch.setattr(ai_engine, "is_enabled", lambda: False)
    pdf = _birlestir(_metin_pdf("MADDE 1 - Kiraci kira bedelini her ayin besinde banka hesabina oder."),
                     _taranmis_pdf(1))
    r = client.post("/api/analyze-file", files={"dosya": ("karisik.pdf", pdf, "application/pdf")},
                    data={"sozlesme_turu": "kira", "rol": "kiraci", "mod": "kural"})
    assert r.status_code == 200, r.text
    assert "2. sayfa" in r.json()["uyari"]



def _okunamayan_ikinci_sayfa(monkeypatch):
    """İkinci (taranmış) sayfa için OCR'nin boş sonuç vermesini taklit eder."""
    def transcribe(data, media):
        raise ai_engine.EmptyImageError("Fotoğrafta okunabilir bir metin bulunamadı.")
    monkeypatch.setattr(ai_engine, "is_enabled", lambda: True)
    monkeypatch.setattr(ai_engine, "transcribe_image", transcribe)


def _iki_sayfali_pdf(renk):
    from tests.test_pdf_ve_rol import _birlestir, _metin_pdf, _tek_satirli_sayfa_pdf
    return _birlestir(_metin_pdf("MADDE 1 - Kiraci kira bedelini her ayin besinde banka hesabina oder."),
                      _tek_satirli_sayfa_pdf(renk))


def test_seyrek_siyah_yazili_sayfa_okunamazsa_uyari_ikinci_sayfayi_belirtir(monkeypatch):
    _okunamayan_ikinci_sayfa(monkeypatch)
    r = client.post("/api/analyze-file", files={"dosya": ("s.pdf", _iki_sayfali_pdf((0, 0, 0)), "application/pdf")},
                    data={"sozlesme_turu": "kira", "rol": "kiraci", "mod": "kural"})
    assert r.status_code == 200, r.text
    assert r.json()["uyari"] and "2. sayfasından metin çıkarılamadı" in r.json()["uyari"]


def test_acik_gri_yazili_sayfa_okunamazsa_uyari_ikinci_sayfayi_belirtir(monkeypatch):
    _okunamayan_ikinci_sayfa(monkeypatch)
    r = client.post("/api/analyze-file", files={"dosya": ("s.pdf", _iki_sayfali_pdf((215, 215, 215)), "application/pdf")},
                    data={"sozlesme_turu": "kira", "rol": "kiraci", "mod": "kural"})
    assert r.status_code == 200, r.text
    assert r.json()["uyari"] and "2. sayfasından metin çıkarılamadı" in r.json()["uyari"]
