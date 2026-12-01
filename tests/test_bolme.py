"""Issue: maddelere ve cümlelere ayırma hataları."""
from app.splitter import split_clauses
from tests.yardimci import kurallar


def test_sira_sayisi_cumleyi_bitirmez():
    cumle = "Kiraya veren, ihtara gerek kalmaksızın 2. ayın sonunda sözleşmeyi feshedebilir."
    assert "otomatik_fesih" in kurallar(cumle)


def test_kisaltma_cumleyi_bitirmez():
    assert "tum_tamirat_kiraci" in kurallar("Kiracı, su, elektrik vb. tüm tamir ve onarım masraflarını öder.")


def test_buyuk_harfle_baslayan_yeni_cumle_hala_ayrilir():
    # İki ayrı cümledeki kelimeler birleştirilip yanlış alarm üretilmemeli
    cumle = "Kiracı kirayı zamanında öder. Ceza hükümleri elektrik faturası için geçerlidir."
    assert "cezai_sart_gec_odeme" not in kurallar(cumle)


def test_satir_basindaki_sira_sayisi_madde_sayilmaz():
    metin = ("MADDE 1 - Taraflar anlaşmıştır.\nMADDE 2 - Kira bedeli her ayın\n5. günü banka hesabına ödenir.\n"
             "MADDE 3 - Depozito iade edilir.\nMADDE 4 - Diğer hususlar.")
    assert len(split_clauses(metin)) == 4


def test_numarali_madde_basliklari_hala_taninir():
    metin = "1. Kira bedeli 10.000 TL'dir.\n2. Depozito 2 aylıktır.\n3. Süre 1 yıldır.\n4) Kefil yoktur."
    assert len(split_clauses(metin)) == 4


def test_alinti_sira_sayisinda_kesilmez():
    from tests.yardimci import rapor
    r = rapor("Kiraya veren, ihtara gerek kalmaksızın 2. ayın sonunda sözleşmeyi feshedebilir.")
    alinti = [f["alinti"] for f in r["bulgular"] if f["id"].startswith("otomatik_fesih")][0]
    assert "2. ayın" in alinti
