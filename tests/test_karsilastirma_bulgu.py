"""Karşılaştırma bulgu bazında: aynı maddedeki risklerden biri giderilince bu görünmeli."""
from app import compare

ESKI = open("samples/ornek_kira_sozlesmesi.txt", encoding="utf-8").read()


def test_ayni_maddede_bir_risk_giderilince_sayilir():
    # MADDE 2'de iki risk var: depozito 4 aylık (yasal sınır üstü) ve iadenin kiraya verenin takdirine bırakılması.
    # Depozito 2 aya inince ilki kalkar; en kötü risk yine "yüksek" kalsa da giderilen 1 olmalı.
    yeni = ESKI.replace("4 (dört) aylık", "2 (iki) aylık")
    c = compare.compare(ESKI, yeni, "kira", "kiraci")
    assert c["ozet"]["giderilen"] == 1
    degisen = [d for d in c["degisiklikler"] if d["durum"] == "degisti"]
    assert len(degisen) == 1
    assert degisen[0]["risk_degisimi"] == "azaldi"
    assert any("Depozito" in b for b in degisen[0]["giderilen_bulgular"])
    assert degisen[0]["yeni_bulgular"] == []


def test_ayni_maddeye_yeni_risk_eklenince_sayilir():
    yeni = ESKI.replace("4 (dört) aylık kira bedeli tutarında depozito öder.",
                        "4 (dört) aylık kira bedeli tutarında depozito öder. Kira bedeli döviz cinsinden ödenir.")
    c = compare.compare(ESKI, yeni, "kira", "kiraci")
    assert c["ozet"]["yeni_risk"] >= 1
