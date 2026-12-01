"""Özellik: etiketli ad-soyad ve adres maskeleme."""
import pytest

from app import analyzer
from app.privacy import mask_personal_data
from app.textutil import normalize_space


@pytest.mark.parametrize("girdi,beklenen", [
    ("Kiracı: Ayşe Yılmaz", "Kiracı: [AD_SOYAD]"),
    ("Kiracının Adı Soyadı: Ayşe Yılmaz", "Kiracının Adı Soyadı: [AD_SOYAD]"),
    ("KİRAYA VEREN: Mehmet Demir", "KİRAYA VEREN: [AD_SOYAD]"),
    ("Üye: Can Kaya, Tel: 0532 111 22 33", "Üye: [AD_SOYAD], Tel: [TELEFON]"),
    ("Kefil : Ali Veli, TC: 12345678950", "Kefil : [AD_SOYAD], TC: [TC_KIMLIK]"),
    ("Adres: Çiçek Mah. Lale Sok. No: 5 Daire 3 Kadıköy/İstanbul", "Adres: [ADRES]"),
    ("Kiracının Adresi | Gül Sok. No: 7 Ankara", "Kiracının Adresi | [ADRES]"),
])
def test_etiketli_ad_ve_adres_maskelenir(girdi, beklenen):
    assert mask_personal_data(girdi)[0] == beklenen


@pytest.mark.parametrize("metin", [
    "Kiracı, kirayı her ayın 5'inde öder.",
    "MADDE 3 - Kiraya veren, kiralananı teslim eder.",
    "Kiracı Adı Soyadı: ……………………",
    "Adres: ____________________",
])
def test_etiketsiz_ya_da_bos_alanlar_degismez(metin):
    assert mask_personal_data(metin)[0] == metin


def test_form_satirindan_sonraki_cumle_maskelenmez():
    metin = normalize_space("Adres: Gül Sok. No: 7 Ankara\nKiracı kirayı her ay banka hesabına öder.")
    maskeli = mask_personal_data(metin)[0]
    assert "Kiracı kirayı her ay banka hesabına öder." in maskeli


def test_analizde_sayilar_raporlanir():
    metin = ("KİRA SÖZLEŞMESİ\nKiracı: Ayşe Yılmaz\nAdres: Gül Sok. No: 7 Ankara\n"
             "MADDE 1 - Kira 10.000 TL'dir.\nMADDE 2 - Depozito iade edilir.\nMADDE 3 - Süre 1 yıldır.")
    r = analyzer.analyze(metin, "kira", "kiraci", "kural")
    assert r["maskelenen_veriler"].get("AD_SOYAD") == 1
    assert r["maskelenen_veriler"].get("ADRES") == 1
    assert "Ayşe" not in r["metin"]
