"""Arayüz ilk taslağı maskelenmiş metin olarak gönderir; aynı taslak karşılaştırıldığında fark çıkmamalı."""
from pathlib import Path

import pytest

from app import analyzer, compare

ORNEKLER = Path(__file__).resolve().parent.parent / "samples"


@pytest.mark.parametrize("ad,tur,rol", [("kira", "kira", "kiraci"), ("is", "is", "calisan"),
                                        ("hizmet", "hizmet", "musteri")])
def test_maskeli_ilk_taslak_ile_ayni_taslak_fark_vermez(ad, tur, rol):
    ham = (ORNEKLER / f"ornek_{ad}_sozlesmesi.txt").read_text(encoding="utf-8")
    maskeli = analyzer.analyze(ham, tur, rol, "kural")["metin"]  # arayüzün eski_metin olarak gönderdiği
    assert "[AD_SOYAD]" in maskeli
    c = compare.compare(maskeli, ham, tur, rol)
    assert c["degisiklikler"] == []
    assert c["ozet"]["bilgiler_degisti"] is False


def test_iki_ham_taslakta_gizli_bilgi_degisikligi_hala_bildirilir():
    ham = (ORNEKLER / "ornek_kira_sozlesmesi.txt").read_text(encoding="utf-8")
    maskeli = analyzer.analyze(ham, "kira", "kiraci", "kural")["metin"]
    ad = next(line.split(":", 1)[1].strip() for line, m in zip(ham.splitlines(), maskeli.splitlines())
              if "[AD_SOYAD]" in m)
    yeni = ham.replace(ad, "Zeynep Kaya", 1)
    c = compare.compare(ham, yeni, "kira", "kiraci")
    assert c["ozet"]["bilgiler_degisti"] is True
