"""Türkçe olmayan metinde kullanıcıya asıl sebep söylenmeli."""
from app import analyzer

INGILIZCE = ("LEASE AGREEMENT\n1. The tenant shall pay the monthly rent of 1000 USD to the landlord.\n"
             "2. The deposit is three months of rent and shall be returned at the end of the term.\n"
             "3. Either party may terminate this agreement with 30 days notice.\n"
             "4. This agreement is governed by the laws of Turkey.")


def test_ingilizce_metin_turkce_degil_uyarisi_alir():
    r = analyzer.analyze(INGILIZCE, "otomatik", "otomatik", "kural")
    assert r["uyari"] == analyzer.MSG_NOT_TURKISH


def test_ornek_sozlesmeler_turkce_sayilir():
    for ad in ("kira", "is", "hizmet"):
        metin = open(f"samples/ornek_{ad}_sozlesmesi.txt", encoding="utf-8").read()
        assert analyzer.looks_turkish(metin)


def test_ingilizce_terim_iceren_turkce_metin_turkce_sayilir():
    metin = ("MADDE 1 - Bu sözleşme ile Software as a Service (SaaS) hizmeti verilir ve müşteri her ay ödeme yapar. "
             "MADDE 2 - Service Level Agreement for the platform is attached ve taraflarca kabul edilmiştir.")
    assert analyzer.looks_turkish(metin)
