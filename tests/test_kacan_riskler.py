"""Issue: kural modunda açık riskler yakalanmalı."""
import pytest

from tests.yardimci import kurallar

KACAN = [
    ("kira", "Depozito hiçbir şekilde iade edilmez."),
    ("kira", "DEPOZİTO İADE EDİLMEZ."),
    ("kira", "Kira bedeli Amerikan doları olarak ödenir."),
    ("kira", "Kiracı, kiraya verenin istediği tarihte evi boşaltacağını şimdiden kabul eder."),
    ("hizmet", "Müşteri, taahhüt süresi dolmadan ayrılırsa kalan tüm ayların bedelini öder."),
    ("is", "İşçinin yıllık izni kullandırılmaz, izin ücreti aylık ücrete dahildir."),
]


@pytest.mark.parametrize("tur,cumle", KACAN)
def test_acik_risk_yakalanir(tur, cumle):
    assert kurallar(cumle, tur) != []


def test_depozito_iade_edilir_yanlis_alarm_vermez():
    assert kurallar("Depozito tahliyeden sonra 15 gün içinde iade edilir.") == []
