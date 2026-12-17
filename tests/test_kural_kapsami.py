"""Kural kapsamı: kaçırılan yazımlar, yeni kurallar ve bunların lehte karşılıkları."""
import pytest

from tests.yardimci import kurallar, rapor

YAKALANMALI = [
    ("Kira geç ödenirse kiracı aylık kira tutarında ceza öder.", "kira", "cezai_sart_gec_odeme"),
    ("Cezai şart, kiracı kirayı ödemezse uygulanır.", "kira", "cezai_sart_gec_odeme"),
    ("Kiracı sözleşme bitmeden çıkarsa 3 aylık kira tutarında tazminat öder.", "kira", "erken_tahliye_ceza"),
    ("Kiracı erken boşaltırsa kalan sürenin kirasını öder.", "kira", "erken_tahliye_ceza"),
    ("Kiraya veren ihtiyaç halinde 1 ay önceden bildirerek kiracıyı çıkarabilir.", "kira", "kiraya_veren_ihtiyac"),
    ("Fazla mesai ücreti ödenmez.", "is", "fazla_mesai_odenmez"),
    ("Çalışanın yıllık izni en fazla 7 gündür.", "is", "yillik_izin_az"),
    ("Yıllık ücretli izin 10 (on) iş günüdür.", "is", "yillik_izin_az"),
    ("Ücret, işverenin uygun gördüğü tarihte ödenir.", "is", "ucret_tarihi_belirsiz"),
    ("İşveren, işçiyi ihbar süresi vermeden ve tazminatsız işten çıkarabilir.", "is", "ihbarsiz_fesih"),
    ("İşveren, işçinin görev yerini tek taraflı olarak değiştirebilir.", "is", "tek_tarafli_gorev_yer"),
    ("Abonelik süre sonunda otomatik olarak 1 yıl uzar.", "hizmet", "otomatik_yenileme"),
    # Kalan dönemin tamamını istemek yönetmelik sınırını aştığı için daha özel kurala düşer.
    ("Müşteri sözleşmeyi erken feshederse kalan ayların tamamını öder.", "hizmet", "cayma_kalan_donem"),
]

ISARETLENMEMELI = [
    ("Kiracı kirayı geç öderse yasal faiz dışında ceza ödenmez.", "kira"),
    ("Kiraya veren, ihtiyaç halinde kanundaki şartlarla dava yoluyla tahliye isteyebilir.", "kira"),
    ("Kiracı, kira bedelini her ayın beşinde öder; kalan aylar için peşin ödeme istenmez.", "kira"),
    ("İşçiye kıdemine göre yılda en az 14 gün ücretli izin verilir.", "is"),
    ("Yıllık izin hakkı 1 yıl çalıştıktan sonra doğar ve 14 gündür.", "is"),
    ("Ücret her ayın son iş günü banka hesabına ödenir.", "is"),
    ("İşveren haklı nedenle sözleşmeyi bildirimsiz feshedebilir.", "is"),
    ("Deneme süresi içinde işveren sözleşmeyi bildirimsiz ve tazminatsız feshedebilir.", "is"),
    ("Fazla çalışma ücrete dahil değildir, yüzde elli zamlı ödenir.", "is"),
    ("İşveren, işçinin onayı olmadan görev yerini değiştiremez.", "is"),
    ("Çalışan, işten ayrıldıktan sonra herhangi bir rekabet yasağına tabi değildir.", "is"),
    ("Abonelik süre sonunda otomatik olarak yenilenmez.", "hizmet"),
]


@pytest.mark.parametrize("cumle,tur,kural", YAKALANMALI)
def test_risk_yakalanir(cumle, tur, kural):
    assert kural in kurallar(cumle, tur)


@pytest.mark.parametrize("cumle,tur", ISARETLENMEMELI)
def test_lehte_cumle_isaretlenmez(cumle, tur):
    assert kurallar(cumle, tur) == []


def test_genel_masraflar_tamir_kurali_sayilmaz():
    ids = kurallar("Elektrik, su, aidat ve tüm masraflar kiracıya aittir.", "kira")
    assert "tum_tamirat_kiraci" not in ids and "belirsiz_giderler" in ids


def test_erken_bosaltma_muacceliyet_sayilmaz():
    assert "muacceliyet" not in kurallar("Kiracı erken boşaltırsa kalan sürenin kirasını öder.", "kira")


def test_tutar_once_yazilan_maas_eksik_sayilmaz():
    eksik = [e["baslik"] for e in rapor("Çalışan aylık net 30.000 TL ücret alır.", "is")["eksik_maddeler"]]
    assert "Maaşınız açıkça yazılmamış" not in eksik
