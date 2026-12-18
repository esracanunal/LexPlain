"""Ev sahibi, işveren ve hizmet veren rolünde rapor, karşı tarafın (kiracı, çalışan, müşteri) ağzından konuşmamalı.

Bütün örnek sözleşmeler bütün güçlü rollerle incelenir; tek bir yanlış hitap testi bozar.
"""
import pytest

from app import analyzer
from app.report import role_voice_problems

DURUMLAR = [
    ("samples/kira_sozlesmesi_genel_ozel_kosullar.txt", "kira", "kiraya_veren"),
    ("samples/ornek_kira_sozlesmesi.txt", "kira", "kiraya_veren"),
    ("samples/ornek_is_sozlesmesi.txt", "is", "isveren"),
    ("samples/referans_is_sozlesmesi.txt", "is", "isveren"),
    ("samples/ornek_hizmet_sozlesmesi.txt", "hizmet", "firma"),
    ("samples/referans_abonelik_sozlesmesi.txt", "hizmet", "firma"),
]


@pytest.mark.parametrize("dosya,tur,rol", DURUMLAR)
def test_guclu_taraf_raporu_karsi_tarafin_agzindan_konusmaz(dosya, tur, rol):
    metin = open(dosya, encoding="utf-8").read()
    rapor = analyzer.analyze(metin, tur, rol, "kural")
    assert rapor["rol"] == rol and rapor["bulgular"]
    assert role_voice_problems(rapor) == []


def test_denetim_kiraci_agzindan_cumleyi_yakalar():
    rapor = {"rol": "kiraya_veren", "genel_ozet": "", "bulgular": [
        {"baslik": "Ceza", "sade": "Kirayı geç öderseniz ceza ödemeniz gerekir.", "neden": "", "oneri": ""}],
        "eksik_maddeler": [], "sorulacak_sorular": ["Depozitonuzu geri alabilecek misiniz?"]}
    alanlar = {alan for alan, _, _ in role_voice_problems(rapor)}
    assert "soru" in alanlar and any("sade" in a for a in alanlar)


def test_zayif_tarafta_denetim_calismaz():
    rapor = {"rol": "kiraci", "genel_ozet": "Kirayı geç öderseniz ceza ödemeniz gerekir.", "bulgular": []}
    assert role_voice_problems(rapor) == []
