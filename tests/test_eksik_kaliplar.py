"""Issue: eksik madde kontrolleri kelime içinde eşleşmemeli."""
from tests.yardimci import eksikler

TEMEL_KIRA = (
    "MADDE 1 - Kira başlangıç tarihi 01.09.2026, süresi 1 yıldır.\n"
    "MADDE 2 - Depozito tahliyede 15 gün içinde iade edilir.\n"
    "MADDE 3 - Teslim tutanağı ve demirbaş listesi eklidir.\n"
)


def test_zamaninda_kira_artisi_sayilmaz():
    metin = TEMEL_KIRA + "MADDE 4 - Kira her ayın 5'inde banka hesabına zamanında ödenir."
    assert "Kira artış yöntemi yazılmamış" in eksikler(metin)


def test_zam_kelimesi_hala_artis_sayilir():
    metin = TEMEL_KIRA + "MADDE 4 - Kira banka hesabına ödenir. Her yıl TÜFE oranında zam yapılır."
    assert "Kira artış yöntemi yazılmamış" not in eksikler(metin)


def test_defter_kelimesi_eft_sayilmaz():
    metin = TEMEL_KIRA + "MADDE 4 - Kiracı demirbaş defterini imzalar. Kira her yıl TÜFE oranında artırılır."
    assert "Kiranın nasıl ödeneceği belirsiz" in eksikler(metin)


def test_profesyonel_kelimesi_fesih_sayilmaz():
    metin = ("MADDE 1 - Firma profesyonel temizlik hizmeti verir.\n"
             "MADDE 2 - Aylık ücret 1.000 TL'dir.\nMADDE 3 - Sözleşme süresi 12 aydır.")
    assert "Nasıl iptal edeceğiniz yazılmamış" in eksikler(metin, "hizmet")


def test_feshi_kelimesi_fesih_sayilir():
    metin = ("MADDE 1 - Müşteri sözleşmeyi uygulamadan feshedebilir.\n"
             "MADDE 2 - Aylık ücret 1.000 TL'dir.\nMADDE 3 - Sözleşme süresi 12 aydır.")
    assert "Nasıl iptal edeceğiniz yazılmamış" not in eksikler(metin, "hizmet")


def test_yildir_suresi_taninir():
    metin = ("MADDE 1 - Kira süresi 1 yıldır.\nMADDE 2 - Kira banka hesabına ödenir.\n"
             "MADDE 3 - Artış TÜFE oranındadır.\nMADDE 4 - Teslim tutanağı eklidir.")
    assert "Başlangıç tarihi veya süre belirsiz" not in eksikler(metin)
