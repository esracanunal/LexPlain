"""Issue: yapay zekâ + kural birleştirme ve güçlü taraf tutarlılığı."""
from app import ai_engine, analyzer
from tests.yardimci import rapor

METIN = ("SÖZLEŞME\n\nMADDE 1 - Taraflar anlaşmıştır.\n\n"
         "MADDE 2 - Kiracı bir müteselsil kefil gösterir. Kiracı ayrıca sözleşmeyle birlikte tarihsiz "
         "tahliye taahhüdü imzalar.\n\nMADDE 3 - Diğer hususlarda kanun uygulanır.\n")


def _ai_bulgu(madde_id, kategori, risk="dusuk", baslik="Kefil isteniyor"):
    return {"id": f"ai-{madde_id}", "madde_id": madde_id, "madde_baslik": "", "risk": risk, "kategori": kategori,
            "baslik": baslik, "alinti": "", "alinti_konum": None, "sade": "", "neden": "", "oneri": "",
            "alternatif": None, "yasal_dayanak": None, "gecerlilik": "gecerli_ama_riskli", "kaynak": "ai"}


def _sahte_ai(bulgular, sorular=None):
    def analyze(clauses, ctype, role, role_note=""):
        return {"sozlesme_turu": ctype, "genel_ozet": "Özet.", "bulgular": bulgular, "eksik_maddeler": [],
                "onemli_tarihler": [], "sorulacak_sorular": sorular or []}
    return analyze


def test_yapay_zeka_dusuk_bulgusu_yuksek_kural_bulgusunu_silmez(monkeypatch):
    monkeypatch.setattr(ai_engine, "is_enabled", lambda: True)
    monkeypatch.setattr(ai_engine, "analyze", _sahte_ai([_ai_bulgu("m3", "Kefil")]))
    r = analyzer.analyze(METIN, "kira", "kiraci", "ai")
    ids = [f["id"].rsplit("-", 1)[0] for f in r["bulgular"]]
    assert "tahliye_taahhudu" in ids
    assert r["risk_puani"] >= 18


def test_ayni_konudaki_kural_bulgusu_tekrar_edilmez(monkeypatch):
    monkeypatch.setattr(ai_engine, "is_enabled", lambda: True)
    ai = [_ai_bulgu("m3", "Tahliye", "yuksek", "Tahliye taahhüdü isteniyor")]
    monkeypatch.setattr(ai_engine, "analyze", _sahte_ai(ai))
    r = analyzer.analyze(METIN, "kira", "kiraci", "ai")
    tahliye = [f for f in r["bulgular"] if "ahliye" in f["baslik"]]
    assert len(tahliye) == 1


def test_basliksiz_yapay_zeka_bulgusu_gosterilmez(monkeypatch):
    monkeypatch.setattr(ai_engine, "is_enabled", lambda: True)
    monkeypatch.setattr(ai_engine, "analyze", _sahte_ai([_ai_bulgu("m2", "Diğer", baslik="  ")]))
    r = analyzer.analyze(METIN, "kira", "kiraci", "ai")
    assert all(f["baslik"].strip() for f in r["bulgular"])


def test_guclu_taraf_ozeti_sifir_demez():
    r = rapor("Kira her yıl %40 oranında artırılır.", "kira", "kiraya_veren")
    assert not r["genel_ozet"].startswith("0 madde")
    r = rapor("İşçi haftalık 50 saat çalışır.", "is", "isveren")
    assert not r["genel_ozet"].startswith("0 madde")


def test_guclu_tarafta_dusuk_risk_yukseltilmez():
    r = rapor("Uyuşmazlıklarda İstanbul mahkemeleri yetkilidir.", "kira", "kiraya_veren")
    for f in r["bulgular"]:
        if f["id"].startswith("yetkili_mahkeme"):
            assert f["risk"] == "dusuk"


def test_guclu_tarafa_karsi_taraf_dili_gosterilmez():
    r = rapor("Kiraya veren hiçbir sorumluluk kabul etmez.", "kira", "kiraya_veren")
    assert r["bulgular"]
    assert all("Karşı taraf" not in f["baslik"] for f in r["bulgular"])


def test_yapay_zeka_modunda_guclu_tarafa_kiraci_sorulari_gosterilmez(monkeypatch):
    monkeypatch.setattr(ai_engine, "is_enabled", lambda: True)
    monkeypatch.setattr(ai_engine, "analyze", _sahte_ai([]))
    r = analyzer.analyze(METIN, "kira", "kiraya_veren", "ai")
    assert r["sorulacak_sorular"] == []
