"""Regresyon testleri için ortak yardımcılar."""
from app import analyzer

SABLON = (
    "SÖZLEŞME\n\nMADDE 1 - Taraflar aşağıda imzası bulunanlardır.\n\n"
    "MADDE 2 - {cumle}\n\nMADDE 3 - Diğer hususlarda kanun hükümleri uygulanır.\n"
)
VARSAYILAN_ROL = {"kira": "kiraci", "is": "calisan", "hizmet": "musteri", "diger": "taraf"}


def rapor(cumle, tur="kira", rol=None):
    """Cümleyi 2. madde yapan küçük bir sözleşmeyi kural modunda inceler."""
    return analyzer.analyze(SABLON.format(cumle=cumle), tur, rol or VARSAYILAN_ROL[tur], "kural")


def kurallar(cumle, tur="kira", rol=None):
    """Test cümlesinin bulunduğu maddede (m3) tetiklenen kural kimliklerinin listesi."""
    r = rapor(cumle, tur, rol)
    return sorted(f["id"].rsplit("-", 1)[0] for f in r["bulgular"] if f["madde_id"] == "m3")


def eksikler(metin, tur="kira", rol=None):
    r = analyzer.analyze(metin, tur, rol or VARSAYILAN_ROL[tur], "kural")
    return [e["baslik"] for e in r["eksik_maddeler"]]
