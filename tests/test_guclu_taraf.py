"""Ev sahibi, işveren ve hizmet veren rolünde bulgular okunabilir ve role uygun olmalı."""
from pathlib import Path

from app import analyzer, knowledge

KIRA = Path("samples/kira_sozlesmesi_genel_ozel_kosullar.txt").read_text(encoding="utf-8")


def test_guclu_taraf_basliklari_birbirinden_farkli():
    bulgular = analyzer.analyze(KIRA, "kira", "kiraya_veren", "kural")["bulgular"]
    assert len(bulgular) >= 5
    basliklar = [f["baslik"] for f in bulgular]
    # Eskiden hepsi "<kategori>: bu madde kanuna aykırı olabilir" kalıbındaydı.
    assert not any("bu madde kanuna aykırı olabilir" in b for b in basliklar)
    assert len(set(basliklar)) == len(basliklar)


def test_guclu_tarafta_kanun_ozeti_tekrarlanmaz_ve_karsi_taraf_dogru():
    for f in analyzer.analyze(KIRA, "kira", "kiraya_veren", "kural")["bulgular"]:
        ref = f.get("yasal_dayanak")
        if ref:
            assert ref["ozet"] not in f["neden"]
        assert "sizi bağlamayabilir" not in f["neden"]
        if f["gecerlilik"] == "gecersiz_olabilir" and f["kategori"] != "Kefalet":
            assert "kiracı" in f["neden"]


def test_guclu_taraf_metni_tum_kurallarda_var():
    for rule in knowledge.rules():
        if set(rule["turler"]) & {"kira", "is", "hizmet"}:
            assert rule.get("guclu", {}).get("baslik") and rule["guclu"].get("sade"), rule["id"]
