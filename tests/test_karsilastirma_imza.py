"""İmza bölümü son maddenin parçası sayılmamalı; yeniden yazılan madde tek değişiklik olarak görünmeli."""
from pathlib import Path

import pytest

from app import analyzer, compare
from app.privacy import mask_personal_data

GIRIS = ("KİRA SÖZLEŞMESİ\nGENEL KOŞULLAR\n1. Kiracı, kiralananı özenle kullanmak zorundadır.\n"
         "ÖZEL KOŞULLAR\n2. Kiralanan, mesken dışında herhangi bir amaçla kullanılamaz.\n")
IMZALAR = [
    "Kiracı: Müteselsil Borçlu ve Kefil: Kiralayan:\n(İmza) (İmza) (İmza)",
    "Kiracı:\nMüteselsil Borçlu ve Kefil:\nKiralayan:\n(İmza) (İmza) (İmza)",
    "Kiracı: Elif Demir\nMüteselsil Borçlu ve Kefil: Can Demir\nKiralayan: Ahmet Yılmaz\n(İmza)",
]


def _son(adet, imza):
    return (f"İşbu, on sekiz genel ve {adet} özel koşuldan oluşan sözleşmeyi, hür iradelerimizle iki nüsha olarak "
            f"imzaladık. Tarih: …/…/…...\n{imza}")


def _eski(imza):
    return (GIRIS + "3. Kiralananda, kiracı, eşi ve çocuklarının dışında kimse kalamaz.\n"
            "10. Sözleşmeden doğacak uyuşmazlıklardan dolayı, Eskişehir Mahkemeleri ve icra müdürlükleri yetkili "
            "olacaktır.\n" + _son("on", imza))


def _yeni(imza):
    return (GIRIS + "3. Kiracı, konutun olağan kullanımına aykırı olmayacak şekilde misafir ağırlayabilir.\n"
            "10. Sözleşmeden doğacak uyuşmazlıklarda, kiralananın bulunduğu yer mahkemeleri ve icra müdürlükleri "
            "yetkili olacaktır.\n11. Depozito üç aylık kira bedelini aşamaz.\n"
            "12. Kira bedeli, yenilenen dönemler için on iki aylık TÜFE ortalamasını geçmemek üzere artırılacaktır.\n"
            + _son("on iki", imza))


@pytest.mark.parametrize("imza", IMZALAR)
def test_maddeler_dogru_eslesir(imza):
    eski = analyzer.analyze(_eski(imza), "kira", "kiraci", "kural")["metin"]
    c = compare.compare(eski, _yeni(imza), "kira", "kiraci")
    madde = [(d["durum"], d["baslik"].split(".")[0]) for d in c["degisiklikler"] if d["bolum"] == "madde"]
    assert madde == [("degisti", "3"), ("degisti", "10"), ("eklendi", "11"), ("eklendi", "12")]
    assert c["ozet"]["yeni_risk"] == 0  # kefil satırı iki taslakta da var
    assert c["yeni_puan"] <= c["eski_puan"]


@pytest.mark.parametrize("imza", IMZALAR)
def test_ayni_taslakta_fark_yok(imza):
    maskeli = analyzer.analyze(_eski(imza), "kira", "kiraci", "kural")["metin"]
    assert compare.compare(maskeli, _eski(imza), "kira", "kiraci")["degisiklikler"] == []


def test_imza_etiketleri_ad_sayilmaz_ama_ad_maskelenir():
    assert mask_personal_data(IMZALAR[0])[0] == IMZALAR[0]
    assert "Elif" not in mask_personal_data("Kiracı: Elif Demir Kiralayan: Ahmet Yılmaz")[0]


def test_degisiklik_talebi_kullaniciya_yonelik_oneriyi_gondermez():
    js = (Path(__file__).resolve().parent.parent / "static" / "js" / "app.js").read_text(encoding="utf-8")
    govde = js[js.index("function buildNegotiationText"):js.index("taslak karşılaştırma */")]
    assert "f.oneri" not in govde
