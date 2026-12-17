"""Ad ya da adres etiketin alt satırında yazılmışsa da maskelenmeli; boş alanlar ve başlıklar bozulmamalı."""
import pytest

from app.privacy import mask_personal_data


def test_alt_satirdaki_adres_ve_ad_maskelenir():
    metin = "Kiracı:\nElif Demir\nKiralananın Adresi:\nÖrnek Mah. Deneme Sok. No: 5 Kadıköy\nMADDE 1 - Kira ödenir."
    sonuc, sayi = mask_personal_data(metin)
    assert "Elif" not in sonuc and "Deneme" not in sonuc
    assert sayi == {"AD_SOYAD": 1, "ADRES": 1}
    assert sonuc.endswith("MADDE 1 - Kira ödenir.")


@pytest.mark.parametrize("metin", [
    "Kiracı:\nMADDE 1 - Kiracı kirayı öder.",
    "Kiracı:\nGenel Hükümler\nMADDE 1 - Kira ödenir.",
    "Kiracı:\nKİRA SÜRESİ\n1 yıl",
    "Adres:\nMADDE 2 - Daire boş teslim edilir.",
    "Adres:\nKira bedeli 20.000 TL",
])
def test_bos_alandan_sonraki_satir_maskelenmez(metin):
    assert mask_personal_data(metin)[0] == metin
