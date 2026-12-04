"""Issue: iş ve hizmet sözleşmelerinde çalışan/müşteri lehine cümleler risk sayılmamalı."""
import pytest

from tests.yardimci import eksikler, kurallar

LEHTE = [
    ("is", "İşçi kıdem tazminatından feragat edemez."),
    ("is", "İşçi istifa ederse, kanunda sayılan haller dışında kıdem tazminatı ödenmez."),
    ("is", "İşçi, hiçbir koşulda cezai şart ödemeyecektir."),
    ("is", "Sözleşmeyi haksız fesheden taraf diğerine iki aylık ücret tutarında cezai şart öder."),
    ("is", "Eğitim masrafları işveren tarafından karşılanır."),
    ("is", "İşveren, işçinin ücretinden hiçbir kesinti yapmayacaktır."),
    ("is", "Fazla çalışma ücreti ayrıca ödenir ve aylık ücrete dahil değildir."),
    ("is", "İşveren, işçinin yazılı onayı olmadan görev yerini başka şehre değiştiremez."),
    ("hizmet", "Firma, ücretleri tek taraflı olarak değiştiremez."),
    ("hizmet", "Sözleşme süre sonunda otomatik olarak yenilenmez."),
    ("hizmet", "Kişisel veriler üçüncü kişilerle paylaşılmaz."),
    ("hizmet", "Cayma hâlinde ödenen bedeller iade edilir; cayma bedeli alınmaz."),
    ("is", "İşçi, şirketin diğer birimleriyle uyum içinde çalışır."),
    ("kira", "Kiracı, kiralananı üçüncü kişilere kullandıramaz."),
    ("hizmet", "Taraflar sözleşmeyi e-posta, uygulama, noter veya iadeli taahhütlü mektupla feshedebilir."),
    ("hizmet", "Ücretler yalnızca karşılıklı yazılı anlaşma ile değiştirilebilir; firma önceden bildirimde bulunmaksızın değişiklik yapamaz."),
]


@pytest.mark.parametrize("tur,cumle", LEHTE)
def test_lehte_cumle_bulgu_uretmez(tur, cumle):
    assert kurallar(cumle, tur) == []


RISKLI = [
    ("is", "İşçi kıdem tazminatı hakkından peşinen feragat eder.", "kidem_feragat"),
    ("is", "İşçi işten ayrılırsa işverene cezai şart olarak üç maaş öder.", "cezai_sart_isci"),
    ("is", "İşçi ayrılırsa eğitim masraflarını iade eder.", "egitim_gideri"),
    ("is", "İşveren işçinin maaşından kesinti yapabilir.", "ucret_kesinti"),
    ("is", "Fazla mesai ücreti aylık ücrete dahildir.", "fazla_mesai_dahil"),
    ("is", "İşveren, işçinin görev yerini uygun gördüğü başka bir şehre değiştirebilir.", "tek_tarafli_gorev_yer"),
    ("hizmet", "Firma ücretleri dilediği zaman değiştirebilir.", "tek_tarafli_degisiklik"),
    ("hizmet", "Abonelik süre sonunda otomatik olarak yenilenir.", "otomatik_yenileme"),
    ("hizmet", "Müşteri verileri iş ortaklarıyla paylaşılabilir.", "veri_paylasim"),
    ("hizmet", "Taahhüt bozulursa cayma bedeli alınır.", "cayma_bedeli"),
    ("hizmet", "Abonelik yalnızca noter aracılığıyla feshedilebilir.", "fesih_zor"),
]


@pytest.mark.parametrize("tur,cumle,kural", RISKLI)
def test_riskli_cumle_hala_yakalanir(tur, cumle, kural):
    assert kural in kurallar(cumle, tur)


def test_sirasinda_kelimesi_gizlilik_maddesi_sayilmaz():
    metin = ("MADDE 1 - İşçi mesai sırasında işverenin talimatlarına uyar.\n"
             "MADDE 2 - Ücret aylık 40.000 TL'dir.\nMADDE 3 - Görevi muhasebe uzmanıdır.")
    assert "Gizlilik maddesi yok" in eksikler(metin, "is", "isveren")
