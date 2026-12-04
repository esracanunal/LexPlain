"""Issue: kiracı lehine ya da olumsuz cümleler risk olarak işaretlenmemeli."""
import pytest

from tests.yardimci import kurallar

LEHTE_CUMLELER = [
    "Kiracıdan tahliye taahhüdü istenmeyecektir.",
    "Kiraya veren, kiracıya haber vermeden kiralanana giremez.",
    "Kiracı kirayı banka hesabına yatırır ve dekontları kontrol için saklar.",
    "Kiracı, her türlü tamir masrafından muaftır; tamir masrafları kiraya verene aittir.",
    "Depozito, kiraya verenin takdirine bakılmaksızın 30 gün içinde iade edilir.",
    "Kiraya veren, kira bedelini tek taraflı olarak artıramaz; artış TÜFE ile sınırlıdır.",
    "Aylık kira bedeli, kiraya veren tarafından belirlenen banka hesabına yatırılır.",
    "Kiracı sözleşme süresi dolmadan çıkarsa hiçbir ceza veya tazminat ödemez.",
    "Kiracı, tüm yılın kira bedelini sözleşme tarihinde peşin öder.",
    "Kiracı, olağan kullanımdan doğan yıpranmalardan sorumlu değildir.",
    "Kiracı, kiraya verenin kusurundan doğan zararlardan sorumlu değildir.",
    "Kiralananın boya badanası kiraya veren tarafından yaptırılır.",
    "Kiracıdan hava parası alınmayacaktır.",
    "Kira bedeli Türk Lirasıdır, döviz cinsinden değiştirilemez.",
    "Bu sözleşmede kefil aranmaz.",
    "Kiracının evcil hayvan beslemesine izin verilmiştir.",
    "Uyuşmazlıklarda kiralananın bulunduğu yer mahkemeleri yetkilidir.",
    "Tüm tamir ve onarım masrafları kiraya verene aittir, kiracı bunlardan sorumlu tutulamaz.",
    "Emlak vergisi ve DASK primi kiraya veren tarafından ödenir.",
    "Kiracı, kiralananı dilediği kişiye alt kira ile verebilir; kiraya veren buna izin vermiştir.",
]


@pytest.mark.parametrize("cumle", LEHTE_CUMLELER)
def test_lehte_cumle_bulgu_uretmez(cumle):
    assert kurallar(cumle) == []


RISKLI_CUMLELER = [
    ("Kiracı, sözleşmeyle birlikte tarihsiz tahliye taahhüdü verir.", "tahliye_taahhudu"),
    ("Kiraya veren dilediği zaman habersiz olarak eve girebilir.", "habersiz_giris"),
    ("Tüm tamir ve tadilat masrafları kiracıya aittir.", "tum_tamirat_kiraci"),
    ("Depozito, kiraya verenin takdirine göre iade edilir.", "depozito_takdir"),
    ("Kira artışını kiraya veren serbestçe belirler.", "kira_artis_tek_tarafli"),
    ("Kiracı erken çıkarsa üç aylık kira tutarında ceza öder.", "erken_tahliye_ceza"),
    ("Bir ay kira ödenmezse kalan tüm ayların kirası muaccel olur.", "muacceliyet"),
    ("Kiracı, kiralanandaki hiçbir zarardan kiraya verenin sorumlu olmadığını kabul eder; kiraya veren hiçbir sorumluluk kabul etmez.", "sorumluluk_reddi"),
    ("Kiracı çıkarken evin boyasını yaptırır.", "boya_badana"),
    ("Kiracı ayrıca hava parası öder.", "ek_odeme"),
    ("Kira bedeli 500 USD olarak ödenir.", "kira_doviz"),
    # Azami tutar yazılmamış kefalet TBK m. 583'e göre geçersiz olabilir
    ("Kiracı bir müteselsil kefil gösterir.", "kefil_azami_yok"),
    ("Kefil, kiracının borçlarından 300.000 TL'yi aşmamak üzere müteselsil kefil olarak sorumludur.", "kefil_muteselsil"),
    ("Kiracı evcil hayvan besleyemez.", "evcil_hayvan"),
    ("Uyuşmazlıklarda İstanbul mahkemeleri yetkilidir.", "yetkili_mahkeme"),
    ("Kiraya veren, kiracının eşyalarına gelecek zararlardan sorumlu değildir.", "sorumluluk_reddi"),
    ("Emlak vergisi ve DASK kiracıya aittir.", "emlak_vergisi_kiraci"),
    ("Kiracı kiralananı başkasına kiralayamaz.", "alt_kira_yasak"),
]


@pytest.mark.parametrize("cumle,kural", RISKLI_CUMLELER)
def test_riskli_cumle_hala_yakalanir(cumle, kural):
    assert kural in kurallar(cumle)
