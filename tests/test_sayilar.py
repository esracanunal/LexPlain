"""Issue: sayıların yanlış okunması ve sayısal kontrollerdeki boşluklar."""
import pytest

from app.textutil import parse_tr_number
from tests.yardimci import kurallar, rapor

YANLIS_ALARM = [
    ("is", "Rekabet yasağı, işçinin son yıl içinde çalıştığı il ile sınırlıdır ve 1 yıl sürer."),
    ("kira", "Teminat bedeli son aylık kiraya mahsup edilemez."),
    ("is", "Deneme süresi 1,5 aydır."),
    ("kira", "Depozito 10000 TL olup kira süresi olan 12 aylık sürenin sonunda iade edilir."),
    ("kira", "Kiracı 6 aylık kira bedelini peşin öder, ayrıca depozito alınmaz."),
]


@pytest.mark.parametrize("tur,cumle", YANLIS_ALARM)
def test_sayisal_yanlis_alarm_yok(tur, cumle):
    bulunan = kurallar(cumle, tur)
    for kural in ("rekabet_suresi_uzun", "depozito_fazla", "deneme_suresi_uzun"):
        assert kural not in bulunan


def test_gecikme_zammi_kira_artisi_sayilmaz():
    assert "kira_artis_yuzde" not in kurallar("Kira geç ödenirse kiracı aylık %5 gecikme zammı öder.")


def test_sabit_yuzde_artis_hala_yakalanir():
    assert "kira_artis_yuzde" in kurallar("Kira her yıl %25 oranında artırılır.")


KACAN = [
    ("kira", "Depozito on iki aylık kira bedelidir.", "depozito_fazla"),
    ("kira", "Kiracı, dört ay kira tutarında depozito öder.", "depozito_fazla"),
    ("kira", "Aylık kira bedeli 20.000 TL'dir. Kiracı depozito olarak 100.000 TL öder.", "depozito_fazla"),
    ("is", "Deneme süresi 90 gündür.", "deneme_suresi_uzun"),
    ("is", "Haftada 6 gün, günde 11 saat çalışılır.", "haftalik_saat"),
    ("is", "İşçi, ayrıldıktan sonra 5 yıl rakip firmada çalışamaz.", "rekabet_suresi_uzun"),
]


@pytest.mark.parametrize("tur,cumle,kural", KACAN)
def test_sayisal_risk_yakalanir(tur, cumle, kural):
    assert kural in kurallar(cumle, tur)


def test_ondalik_deger_dogru_gosterilir():
    r = rapor("Deneme süresi 2,5 aydır.", "is")
    basliklar = [f["baslik"] for f in r["bulgular"]]
    assert any("2,5 ay" in b for b in basliklar)


@pytest.mark.parametrize("girdi,beklenen", [
    ("3", 3), ("üç", 3), ("on iki", 12), ("6 (altı)", 6), ("üç (3)", 3), ("1,5", 1.5), ("son", None), ("on", 10),
])
def test_parse_tr_number(girdi, beklenen):
    assert parse_tr_number(girdi) == beklenen
