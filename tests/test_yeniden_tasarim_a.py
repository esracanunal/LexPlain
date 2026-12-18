"""Yeniden tasarım belgesinin A aşaması: tespit edilen hataların geri gelmemesi için testler.

Örnek: samples/kira_sozlesmesi_genel_ozel_kosullar.txt, rol = kiraya veren (belge bölüm 9.3).
"""
import re
from pathlib import Path

import pytest

from app import ai_engine, analyzer, knowledge, lint
from app.analyzer import merge_missing

METIN = Path("samples/kira_sozlesmesi_genel_ozel_kosullar.txt").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def ev_sahibi():
    return analyzer.analyze(METIN, "kira", "kiraya_veren", "kural")


def _bul(rapor, kural_id):
    return next(f for f in rapor["bulgular"] if f["id"].startswith(kural_id))


def _tum_metin(rapor) -> str:
    parcalar = [rapor["genel_ozet"]]
    for f in rapor["bulgular"]:
        parcalar += [f.get(k) or "" for k in ("baslik", "sade", "neden", "oneri", "alternatif")]
    parcalar += [f"{m['baslik']} {m['aciklama']}" for m in rapor["eksik_maddeler"]]
    return " ".join(parcalar + rapor["sorulacak_sorular"])


# 9.3/1: geçersiz kefalet ev sahibinin güvencesini düşürür
def test_kefalet_ev_sahibi_icin_yuksek_ve_dayanaklari_tam(ev_sahibi):
    f = _bul(ev_sahibi, "kefil_azami_yok")
    assert f["risk"] == "yuksek"
    assert f["yasal_dayanak"]["id"] == "TBK_583"
    assert {"TBK_584", "TBK_603", "TBK_598"} <= {x["id"] for x in f["ek_dayanaklar"]}


# 9.3/2: TÜFE yönü koşulsuz yazılmaz
def test_endeks_bulgusu_kosulsuz_asar_demez(ev_sahibi):
    f = _bul(ev_sahibi, "kira_artis_yanlis_endeks")
    assert f["gecerlilik"] == "belirsiz"
    assert not re.search(r"\başan\b|\başar\b", f["baslik"])
    assert "izin verdiğinden daha az" in f["neden"]


# 9.3/3: tek taraflı yeniden belirlemede ana dayanak TBK 344, 32 sayılı Karar ek dayanak
def test_doviz_artisinda_ana_dayanak_tbk_344(ev_sahibi):
    f = _bul(ev_sahibi, "kira_doviz_artis")
    assert f["yasal_dayanak"]["id"] == "TBK_344"
    assert "KARAR_32" in {x["id"] for x in f["ek_dayanaklar"]}


# 9.3/4
def test_ek_tahliye_sebebi_tbk_354(ev_sahibi):
    assert _bul(ev_sahibi, "ek_tahliye_sebebi")["yasal_dayanak"]["id"] == "TBK_354"


# 9.3/8: görev ile yetki karışmaz
def test_hicbir_alanda_yetkili_sulh_hukuk_yok(ev_sahibi):
    assert not re.search(r"yetkili[^.]{0,40}sulh hukuk", _tum_metin(ev_sahibi), re.I)


def test_ev_sahibine_kefil_esi_rizasi_eksigi_hatirlatilir(ev_sahibi):
    assert any("eşinin" in m["baslik"] for m in ev_sahibi["eksik_maddeler"])


def test_kefil_esinin_rizasi_yaziliysa_eksik_denmez():
    metin = METIN.replace("garanti etmektedir.", "garanti etmektedir. Kefilin eşinin yazılı rızası alınmıştır.", 1)
    rapor = analyzer.analyze(metin, "kira", "kiraya_veren", "kural")
    assert not any("eşinin" in m["baslik"] for m in rapor["eksik_maddeler"])


# D1: talimatta sabit derece yok
def test_talimatta_sabit_risk_derecesi_yok():
    s = ai_engine._SYSTEM_ANALYZE
    assert 'kiraya verene "orta"' not in s
    assert "TBK_584" in s and "HUAK_18B" in s and "KMK_22" in s


def test_yeni_kanun_kayitlari_var():
    for rid in ("TBK_584", "HUAK_18B", "KMK_22"):
        ref = knowledge.get_ref(rid)
        assert ref and ref["ozet"] and ref["kaynak"], rid


# D2: aynı konuyu kural da bulduysa derece kuralınkidir
def test_kural_eslesince_derece_kuralin(monkeypatch):
    kural = analyzer.analyze(METIN, "kira", "kiraya_veren", "kural")
    m = next(f["madde_id"] for f in kural["bulgular"] if f["id"].startswith("ek_tahliye_sebebi"))
    ai = [{"id": "ai-1", "madde_id": m, "madde_baslik": "", "risk": "yuksek", "kategori": "Fesih",
           "baslik": "Ek tahliye sebebi", "alinti": "", "alinti_konum": None,
           "sade": "Madde ek tahliye sebebi koyuyor.", "neden": "Tahliye sebepleri kanunda sayılıdır.",
           "oneri": "", "alternatif": None, "yasal_dayanak": None, "ek_dayanaklar": [],
           "gecerlilik": "gecersiz_olabilir", "kaynak": "ai"}]
    monkeypatch.setattr(ai_engine, "is_enabled", lambda: True)
    monkeypatch.setattr(ai_engine, "analyze", lambda *a, **k: {
        "sozlesme_turu": "kira", "genel_ozet": "", "bulgular": ai, "eksik_maddeler": [],
        "onemli_tarihler": [], "sorulacak_sorular": []})
    r = analyzer.analyze(METIN, "kira", "kiraya_veren", "ai")
    f = next(x for x in r["bulgular"] if x["madde_id"] == m and x["kaynak"] == "ai")
    assert f["kural_dogrulamasi"] and f["risk"] == "orta"


# Y4: yapay zekânın eksik listesi kuralınkini silmez
def test_eksik_listeleri_birlesir():
    ai = [{"baslik": "Güvence Bedeli (Depozito) Hesabı", "aciklama": "..."}]
    kural = [{"baslik": "Depozito iade süresi ve şekli yazılmamış", "aciklama": "..."},
             {"baslik": "Teslim tutanağı ve demirbaş listesi yok", "aciklama": "..."}]
    basliklar = [m["baslik"] for m in merge_missing(ai, kural)]
    assert basliklar == ["Güvence Bedeli (Depozito) Hesabı", "Teslim tutanağı ve demirbaş listesi yok"]


# Lint: canlı raporlarda görülen yanlış kalıplar temizlenir
@pytest.mark.parametrize("cumle,tur", [
    ("Yetkili mahkeme Sulh Hukuk Mahkemeleridir.", "kira"),
    ("Uyuşmazlıklarda tüketici mahkemeleri görevlidir; tüketici mahkemesi yetkilidir.", "kira"),
    ("Yıllık değişim çoğu zaman sınırı aşar.", "kira"),
    ("Kira artışında %25 sınırı uygulanır.", "kira"),
])
def test_lint_hatali_cumleyi_cikarir(cumle, tur):
    rapor = {"genel_ozet": "", "eksik_maddeler": [{"baslik": "X", "aciklama": cumle}],
             "sorulacak_sorular": [cumle],
             "bulgular": [{"baslik": "B", "sade": "Doğru cümle.", "neden": f"Doğru cümle. {cumle}",
                           "oneri": "", "alternatif": cumle}]}
    bulunan = lint.clean_report(rapor, tur)
    f = rapor["bulgular"][0]
    assert bulunan and f["neden"] == "Doğru cümle." and f["alternatif"] is None
    assert rapor["eksik_maddeler"] == [] and rapor["sorulacak_sorular"] == []


def test_lint_dogru_cumleye_dokunmaz():
    rapor = {"genel_ozet": "", "eksik_maddeler": [], "sorulacak_sorular": [], "bulgular": [{
        "baslik": "B", "sade": "", "oneri": "", "alternatif": None,
        "neden": "Kira davalarında görevli mahkeme sulh hukuk mahkemesidir. Yetkili mahkeme taşınmazın bulunduğu yerdir."}]}
    assert lint.clean_report(rapor, "kira") == []


# 9.3/10: aynı madde iki rolde çelişen geçerlilik almaz
def test_iki_rolde_gecerlilik_ayni(ev_sahibi):
    kiraci = analyzer.analyze(METIN, "kira", "kiraci", "kural")
    k = {(f["madde_id"], f["id"].rsplit("-", 1)[0]): f["gecerlilik"] for f in kiraci["bulgular"]}
    ortak = 0
    for f in ev_sahibi["bulgular"]:
        anahtar = (f["madde_id"], f["id"].rsplit("-", 1)[0])
        if anahtar in k:
            ortak += 1
            assert k[anahtar] == f["gecerlilik"], anahtar
    assert ortak >= 5
