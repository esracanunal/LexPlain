"""'1 yıl sürelidir' gibi yazımlarda sözleşme süresi tanınmalı ve bitiş tarihi hesaplanmalı."""
from app.report import extract_dates


def test_sureli_dir_eki_ile_sure_taninir():
    tarihler = {d["aciklama"]: d["tarih"] for d in
                extract_dates("Sözleşme 01.03.2026 tarihinde başlar ve 1 yıl sürelidir.", "kira")}
    assert tarihler.get("Hesaplanan bitiş tarihi") == "2027-02-28"


def test_sure_icinde_ifadesi_sozlesme_suresi_sayilmaz():
    aciklamalar = [d["aciklama"] for d in
                   extract_dates("Kiracı 3 aylık süre içinde bildirir. Başlangıç: 01.03.2026.", "kira")]
    assert not any(a.startswith("Sözleşme süresi") for a in aciklamalar)
