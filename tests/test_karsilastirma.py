"""Özellik: iki taslağı karşılaştırma."""
import re

from fastapi.testclient import TestClient

from app.compare import word_diff
from app.main import app

client = TestClient(app)
ESKI = open("samples/ornek_kira_sozlesmesi.txt", encoding="utf-8").read()


def _karsilastir(yeni, eski=ESKI):
    r = client.post("/api/compare", json={"eski_metin": eski, "yeni_metin": yeni, "sozlesme_turu": "kira", "rol": "kiraci"})
    assert r.status_code == 200, r.text
    return r.json()


def test_ayni_taslakta_fark_yok():
    j = _karsilastir(ESKI)
    assert j["degisiklikler"] == []
    assert j["eski_puan"] == j["yeni_puan"]


def test_silinen_riskli_madde_giderildi_sayilir():
    yeni = re.sub(r"MADDE 10 - [^\n]*\n", "", ESKI)  # tahliye taahhüdü maddesi
    j = _karsilastir(yeni)
    assert j["ozet"]["giderilen"] == 1
    silinen = [c for c in j["degisiklikler"] if c["durum"] == "silindi"]
    assert len(silinen) == 1 and "tahliye" in silinen[0]["metin"]
    assert j["yeni_puan"] <= j["eski_puan"]


def test_madde_numarasi_kaymasi_degisiklik_sayilmaz():
    yeni = re.sub(r"MADDE (\d+)", lambda m: f"MADDE {int(m.group(1)) + 1}", ESKI)
    assert _karsilastir(yeni)["degisiklikler"] == []


def test_eklenen_riskli_madde_yeni_risk():
    yeni = ESKI + "\n\nMADDE 99 - Kiraya veren dilediği zaman habersiz olarak eve girebilir.\n"
    j = _karsilastir(yeni)
    eklenen = [c for c in j["degisiklikler"] if c["durum"] == "eklendi"]
    assert eklenen and eklenen[0]["risk_degisimi"] == "yeni_risk"


def test_degisen_maddede_kelime_farki():
    yeni = ESKI.replace("4 (dört) aylık", "2 (iki) aylık")
    j = _karsilastir(yeni)
    degisen = [c for c in j["degisiklikler"] if c["durum"] == "degisti"]
    assert degisen
    fark = degisen[0]["fark"]
    assert {"tip": "silindi", "metin": "4 (dört)"} in fark and {"tip": "eklendi", "metin": "2 (iki)"} in fark


def test_word_diff():
    assert word_diff("a b c", "a x c") == [
        {"tip": "ayni", "metin": "a"}, {"tip": "silindi", "metin": "b"},
        {"tip": "eklendi", "metin": "x"}, {"tip": "ayni", "metin": "c"},
    ]


def test_tek_rakam_degisikligi_fark_sayilir():
    # Uzun bir maddede yalnızca "4" → "3" değişse de madde "değişti" görünmeli (karakter benzerliği %98'i aşar).
    govde = ("Kiracı, sözleşme imzası sırasında {n} aylık kira bedeli tutarında depozitoyu kiraya verenin "
             "banka hesabına yatırır ve depozito sözleşme sonunda hasar tespiti yapıldıktan sonra iade edilir.")
    sablon = "MADDE 1 - Taraflar aşağıdadır.\nMADDE 2 - {g}\nMADDE 3 - Diğer hususlarda kanun uygulanır."
    from app import compare
    c = compare.compare(sablon.format(g=govde.format(n=4)), sablon.format(g=govde.format(n=3)), "kira", "kiraci")
    assert any(d["durum"] == "degisti" for d in c["degisiklikler"])


def test_cok_maddeli_metin_hizli_karsilastirilir():
    import random
    import time

    from app import compare
    random.seed(1)
    kelimeler = "kiracı kiraya veren bedel ödeme ay gün süre fesih depozito hesap banka tamir bakım".split()

    def metin(n):
        return "\n".join(f"{i % 99 + 1}. Madde " + " ".join(random.choice(kelimeler) for _ in range(8)) + "."
                         for i in range(n))

    basla = time.monotonic()
    compare.compare(metin(600), metin(600), "kira", "kiraci")
    assert time.monotonic() - basla < 15  # önceki sürüm ~30 sn sürüyordu
