"""Karşılaştırmanın yanıltıcı sonuç verdiği durumlar: gizlenen bilgi, alakasız/eksik metin, tek satırlık metin."""
import re
from pathlib import Path

from fastapi.testclient import TestClient

from app import analyzer, compare
from app.main import app
from app.splitter import split_clauses

HAM = (Path(__file__).resolve().parent.parent / "samples" / "ornek_kira_sozlesmesi.txt").read_text(encoding="utf-8")
MASKELI = analyzer.analyze(HAM, "kira", "kiraci", "kural")["metin"]


def test_gizlenen_bilginin_karsilastirilamadigi_soylenir():
    c = compare.compare(MASKELI, HAM.replace("Ahmet Yılmaz", "Hasan Kaya"), "kira", "kiraci")
    assert c["uyarilar"] == [compare.MSG_HIDDEN_NOT_COMPARED]


def test_alakasiz_metin_reddedilir():
    r = TestClient(app).post("/api/compare", json={
        "eski_metin": MASKELI, "yeni_metin": "Bugün hava çok güzel, parkta yürüyüş yaptık ve dondurma yedik. " * 3})
    assert r.status_code == 422


def test_eksik_taslakta_uyari_verilir():
    c = compare.compare(HAM, HAM[:HAM.index("MADDE 4")], "kira", "kiraci")
    assert compare.MSG_INCOMPLETE in c["uyarilar"]


def test_ayni_taslakta_eksik_uyarisi_yok():
    assert compare.compare(HAM, HAM, "kira", "kiraci")["uyarilar"] == []


def test_satir_sonlari_kaybolan_metin_maddelere_ayrilir():
    tek_satir = re.sub(r"\s+", " ", HAM)
    c = compare.compare(MASKELI, tek_satir, "kira", "kiraci")
    assert c["ozet"]["degisen_madde"] == 0


def test_satir_ici_atif_madde_sayilmaz():
    metin = "Taraflar Madde 5. uyarınca ve Madde 7. uyarınca anlaşmıştır. Madde 9. saklıdır. Kira bedeli ödenir."
    assert not any(c.text.startswith("Madde") for c in split_clauses(metin))
