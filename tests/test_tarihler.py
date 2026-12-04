"""Issue: tarih ve süre tespiti."""
from datetime import date

from fastapi.testclient import TestClient

from app.main import app
from app.report import extract_dates

BUGUN = date(2026, 11, 30)


def tarihler(metin, tur="kira", bugun=BUGUN):
    return {i["aciklama"].split(":")[0]: i["tarih"] for i in extract_dates(metin, tur, bugun)}


def test_itibaren_kadar_dogru_etiketlenir():
    t = tarihler("Sözleşme 01.01.2027 tarihinden itibaren 31.12.2027 tarihine kadar geçerlidir.")
    assert t["Başlangıç tarihi"] == "2027-01-01"
    assert t["Bitiş tarihi"] == "2027-12-31"
    assert t["Kiracı için son bildirim günü"] == "2027-12-16"


def test_tarihinde_baslar():
    t = tarihler("Kira sözleşmesi 01.03.2027 tarihinde başlar. Kira süresi 1 yıldır.")
    assert t["Başlangıç tarihi"] == "2027-03-01"
    assert t["Hesaplanan bitiş tarihi"] == "2028-02-29"


def test_deneme_suresi_sozlesme_suresi_sayilmaz():
    metin = open("samples/ornek_is_sozlesmesi.txt", encoding="utf-8").read()
    t = tarihler(metin, "is")
    assert "Hesaplanan bitiş tarihi" not in t


def test_bildirim_suresi_sozlesme_suresi_sayilmaz():
    metin = ("MADDE 1 - Kira başlangıç tarihi 01.09.2027. "
             "MADDE 2 - Kiracı, sözleşme süresi içinde 1 ay önceden bildirmek koşuluyla çıkabilir. "
             "MADDE 3 - Kira süresi 2 yıl olarak belirlenmiştir.")
    assert tarihler(metin)["Hesaplanan bitiş tarihi"] == "2029-08-31"


def test_farkli_sure_yazimlari():
    for sure in ("1 yıldır", "bir yıldır", "12 aydır", "1 (bir) yıl", "1 yıllık"):
        t = tarihler(f"Kira başlangıç tarihi: 01.09.2027. Kira süresi {sure}.")
        assert t.get("Hesaplanan bitiş tarihi") == "2028-08-31", sure


def test_ay_adi_ve_iso_tarih():
    assert tarihler("Kira başlangıç tarihi 1 Eylül 2027, kira süresi 1 yıl.")["Başlangıç tarihi"] == "2027-09-01"
    assert tarihler("Kira başlangıç tarihi 2027-09-01, kira süresi 1 yıl.")["Başlangıç tarihi"] == "2027-09-01"


def test_ay_sonu_hesabi():
    t = tarihler("Abonelik başlangıç tarihi 31.01.2027, taahhüt süresi 1 ay.", "hizmet")
    assert t["Hesaplanan bitiş tarihi"] == "2027-02-28"


def test_gecmis_hatirlatma_bir_sonraki_yila_tasinir():
    t = tarihler("Kira başlangıç tarihi: 01.09.2023. Kira süresi 1 yıl.")
    assert t["Kiracı için son bildirim günü"] == "2027-08-16"


def test_asiri_yil_cokertmez():
    client = TestClient(app)
    for metin in ("Kira başlangıç tarihi 01.06.9999, kira süresi 1 yıl. Kiracı kirayı her ay banka hesabına öder.",
                  "Kira bitiş tarihi 05.01.0001, kira süresi 1 yıl. Kiracı kirayı her ay banka hesabına öder."):
        r = client.post("/api/analyze", json={"metin": metin, "sozlesme_turu": "kira", "mod": "kural"})
        assert r.status_code == 200


def test_yapay_zeka_gecersiz_tarihi_elenir():
    from app.ai_engine import _valid_iso_date
    assert _valid_iso_date("2026-02-28")
    assert not _valid_iso_date("2026-02-30")
    assert not _valid_iso_date("30.02.2026")
