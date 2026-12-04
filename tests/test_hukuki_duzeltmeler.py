"""Aralık 2026 düzeltmeleri: birleştirmede kaybolan riskler, kefalet, istek sınırı IP'si,
kanun özetleri ve yapay zekâ talimatları."""
import re
from types import SimpleNamespace

import pytest

from app import ai_engine, analyzer, config, knowledge
from tests.yardimci import eksikler, kurallar

ORNEK_KIRA = open("samples/ornek_kira_sozlesmesi.txt", encoding="utf-8").read()


def _ai_bulgu(madde_id, kategori, baslik, sade="", neden="", risk="yuksek"):
    return {"id": f"ai-{madde_id}", "madde_id": madde_id, "madde_baslik": "", "risk": risk, "kategori": kategori,
            "baslik": baslik, "alinti": "", "alinti_konum": None, "sade": sade, "neden": neden, "oneri": "",
            "alternatif": None, "yasal_dayanak": None, "gecerlilik": "gecersiz_olabilir", "kaynak": "ai"}


def _sahte_ai(bulgular):
    def analyze(clauses, ctype, role, role_note=""):
        return {"sozlesme_turu": ctype, "genel_ozet": "Özet.", "bulgular": bulgular, "eksik_maddeler": [],
                "onemli_tarihler": [], "sorulacak_sorular": []}
    return analyze


def _kural_idleri(rapor, madde_id):
    return {f["id"].rsplit("-", 1)[0] for f in rapor["bulgular"] if f["madde_id"] == madde_id and f["kaynak"] == "kural"}


def _madde(rapor, baslangic):
    return next(c["id"] for c in rapor["maddeler"] if c["text"].startswith(baslangic))


# ------------------------------------------------------------------ birleştirme
def test_ayni_kategorideki_farkli_risk_silinmez(monkeypatch):
    """Canlı sitede görülen hata: yapay zekâ depozito MİKTARINI raporlayınca, kuralın bulduğu
    'depozito iadesi ev sahibinin takdirinde' riski aynı kategoride olduğu için siliniyordu."""
    kural = analyzer.analyze(ORNEK_KIRA, "kira", "kiraci", "kural")
    m_dep = _madde(kural, "MADDE 2")
    ai = [_ai_bulgu(m_dep, "Depozito", "Yasal sınırın üzerinde depozito",
                    "Sözleşmede 4 aylık kira bedeli kadar depozito isteniyor.",
                    "Kanuna göre konut kiralarında depozito en fazla 3 aylık kira bedeli olabilir.")]
    monkeypatch.setattr(ai_engine, "is_enabled", lambda: True)
    monkeypatch.setattr(ai_engine, "analyze", _sahte_ai(ai))
    r = analyzer.analyze(ORNEK_KIRA, "kira", "kiraci", "ai")
    ids = _kural_idleri(r, m_dep)
    assert "depozito_takdir" in ids          # farklı konu: eklenir
    assert "depozito_fazla" not in ids       # aynı konu: tekrar edilmez


def test_yapay_zekanin_ele_aldigi_konu_tekrar_edilmez(monkeypatch):
    kural = analyzer.analyze(ORNEK_KIRA, "kira", "kiraci", "kural")
    m_ceza = _madde(kural, "MADDE 4")
    ai = [_ai_bulgu(m_ceza, "Ceza", "Hukuka aykırı cezai şart ve muacceliyet",
                    "Kira gecikirse ceza ve kalan tüm kiraların hemen istenmesi öngörülmüş.")]
    monkeypatch.setattr(ai_engine, "is_enabled", lambda: True)
    monkeypatch.setattr(ai_engine, "analyze", _sahte_ai(ai))
    r = analyzer.analyze(ORNEK_KIRA, "kira", "kiraci", "ai")
    assert _kural_idleri(r, m_ceza) == set()


def test_ic_alanlar_api_cevabina_sizmaz():
    r = analyzer.analyze(ORNEK_KIRA, "kira", "kiraci", "kural")
    assert all("_anahtar" not in f and "_pos" not in f for f in r["bulgular"])


def test_her_kuralin_konu_ifadesi_ve_gecerli_kanun_referansi_var():
    refs = knowledge.legal_refs()
    for rule in knowledge.rules():
        assert rule.get("anahtar"), rule["id"]
        re.compile(rule["anahtar"])
        assert rule.get("ref") in (None, *refs), rule["id"]


# ------------------------------------------------------------------ kefalet (TBK m. 583)
def test_azami_tutarsiz_kefalet_gecersiz_olabilir():
    assert kurallar("Kiracının kefili, bu sözleşmeden doğan tüm borçlardan müteselsil kefil olarak sorumludur.") == ["kefil_azami_yok"]


def test_azami_tutarli_kefalet_yalnizca_bilgi():
    assert kurallar("Kefil, kiracının borçlarından en fazla 300.000 TL ile sınırlı olarak müteselsil kefildir.") == ["kefil_muteselsil"]


def test_ornek_sozlesmede_kefalet_yakalanir():
    r = analyzer.analyze(ORNEK_KIRA, "kira", "kiraci", "kural")
    kefil = [f for f in r["bulgular"] if f["id"].startswith("kefil_azami_yok")]
    assert kefil and kefil[0]["gecerlilik"] == "gecersiz_olabilir"
    assert kefil[0]["yasal_dayanak"]["id"] == "TBK_583"


# ------------------------------------------------------------------ eksik madde çelişkisi
def test_kira_bedelinin_belirlenmesi_yazilmissa_artis_eksik_sayilmaz():
    assert "Kira artış yöntemi yazılmamış" not in eksikler(ORNEK_KIRA)


def test_artis_hic_yoksa_eksik_sayilir():
    metin = ("KİRA SÖZLEŞMESİ\n\nMADDE 1 - Aylık kira bedeli 20.000 TL'dir ve banka hesabına ödenir.\n\n"
             "MADDE 2 - Kira süresi 1 yıldır.\n")
    assert "Kira artış yöntemi yazılmamış" in eksikler(metin)


# ------------------------------------------------------------------ kanun referansları
def test_yeni_kanun_referanslari():
    assert knowledge.get_ref("TBK_319")["madde"] == "m. 319"
    assert knowledge.get_ref("TBK_354")["madde"] == "m. 354"
    assert "Türk lirası" in knowledge.get_ref("KARAR_32")["ozet"]
    assert "üç ay içinde" in knowledge.get_ref("TBK_342")["ozet"]
    assert "aksi kararlaştırılmadıkça" in knowledge.get_ref("TBK_302")["ozet"]


@pytest.mark.parametrize("cumle,kural,ref", [
    ("Kiraya veren dilediği zaman haber vermeksizin eve girebilir.", "habersiz_giris", "TBK_319"),
    ("Kira bedeli 500 USD olarak ödenir.", "kira_doviz", "KARAR_32"),
    ("Kiracı kiralananı başkasına kiralayamaz.", "alt_kira_yasak", "TBK_322"),
])
def test_kurallar_dogru_kanun_maddesine_baglanir(cumle, kural, ref):
    from tests.yardimci import rapor
    f = next(f for f in rapor(cumle)["bulgular"] if f["id"].startswith(kural))
    assert f["yasal_dayanak"]["id"] == ref


def test_yetkili_mahkeme_aciklamasi_kiracinin_kendi_yerini_vaat_etmez():
    from tests.yardimci import rapor
    f = next(f for f in rapor("Uyuşmazlıklarda Ankara mahkemeleri yetkilidir.")["bulgular"]
             if f["id"].startswith("yetkili_mahkeme"))
    assert "arabulucu" in f["oneri"]
    assert "kendi yaşadığınız yerdeki mahkemede" not in f["neden"]


# ------------------------------------------------------------------ yapay zekâ talimatları
def test_talimat_kefaleti_raporlamayi_yasaklamaz():
    assert "kefil istenmesi" not in ai_engine._SYSTEM_ANALYZE
    assert "TBK_583" in ai_engine._SYSTEM_ANALYZE


def test_talimat_metindeki_komutlara_karsi_uyarir():
    assert "talimatlar olsa bile" in ai_engine._SYSTEM_ANALYZE
    assert "talimatlara uyma" in ai_engine._SYSTEM_ASK


# ------------------------------------------------------------------ fotoğraftan metin okuma
class _YogunSonraBasarili:
    def __init__(self):
        self.models = []

    def generate_content(self, model, contents, config):
        self.models.append(model)
        if len(self.models) == 1:
            raise RuntimeError("503 UNAVAILABLE")
        return SimpleNamespace(text="MADDE 1 - Kiracı kirayı her ayın 5'inde öder.")


def test_fotograf_okuma_yogun_modelde_yedege_gecer(monkeypatch):
    pytest.importorskip("google.genai")
    for name in ("ANTHROPIC_API_KEY", "AI_PROVIDER"):
        monkeypatch.setattr(config, name, "")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "g")
    fake = _YogunSonraBasarili()
    monkeypatch.setitem(ai_engine._clients, "gemini", SimpleNamespace(models=fake))
    text = ai_engine.transcribe_image(b"\x89PNG", "image/png")
    assert text.startswith("MADDE 1")
    assert fake.models[:2] == config.gemini_models()[:2]
