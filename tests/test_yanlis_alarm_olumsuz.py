"""Olumsuz ya da kullanıcı lehine cümleler risk olarak işaretlenmemeli; gerçek riskler yakalanmaya devam etmeli."""
import pytest

from tests.yardimci import kurallar

MASUM = [
    ("Kiracı kirayı zamanında öderse herhangi bir gecikme bedeli doğmaz.", "kira"),
    ("Kira geç ödenirse kiracıdan ceza istenmez; yalnızca yasal faiz uygulanabilir.", "kira"),
    ("Kira bedeli için kiraya veren serbest meslek makbuzu düzenler.", "kira"),
    ("Kiraya veren, kombi ve tesisat arızalarının tüm masrafını karşılar.", "kira"),
    ("Apartmanın her türlü gider ve masrafı kiraya verene aittir.", "kira"),
    ("İşveren, eğitim giderlerinin tamamını karşılar ve çalışandan geri istemez.", "is"),
]

RISKLI = [
    ("Kira bedelinin zamanında ödenmemesi halinde kiracı aylık kira tutarında ceza öder.", "kira", "cezai_sart_gec_odeme"),
    ("Yenilenen dönemde kira bedeli kiraya veren tarafından serbestçe belirlenir.", "kira", "kira_artis_tek_tarafli"),
    ("Apartmanın her türlü gider ve masrafı kiracıya aittir.", "kira", "belirsiz_giderler"),
    ("İşçi, işten ayrılırsa eğitim giderlerini işverene geri öder.", "is", "egitim_gideri"),
]


@pytest.mark.parametrize("cumle,tur", MASUM)
def test_masum_cumle_isaretlenmez(cumle, tur):
    assert kurallar(cumle, tur) == []


@pytest.mark.parametrize("cumle,tur,kural", RISKLI)
def test_gercek_risk_yakalanmaya_devam_eder(cumle, tur, kural):
    assert kural in kurallar(cumle, tur)
