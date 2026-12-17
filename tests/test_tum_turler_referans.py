"""Referans sözleşmeler: iş, abonelik/hizmet ve 'diğer' türü.

Her sözleşmede hem kanuna aykırı ya da riskli maddeler hem de kanuna uygun maddeler vardır. Testler,
riskli maddelerin doğru kurala ve doğru kanun maddesine bağlandığını, kanuna uygun maddelerde ise yanlış
alarm verilmediğini sabitler. Bilgi tabanındaki her özet kaynağıyla karşılaştırılmıştır (dogrulama_tarihi).
"""
import pytest

from app import ai_engine, analyzer, knowledge
from tests.yardimci import kurallar


def _oku(ad):
    return open(f"samples/{ad}.txt", encoding="utf-8").read()


def _rapor(ad, tur, rol):
    return analyzer.analyze(_oku(ad), tur, rol, "kural")


def _bulgular_by_madde(rapor):
    out = {}
    for f in rapor["bulgular"]:
        out.setdefault(f["madde_id"], []).append(f)
    return out


def _madde(rapor, baslangic):
    return next(c["id"] for c in rapor["maddeler"] if c["text"].startswith(baslangic))


SOZLESMELER = {
    "is": ("referans_is_sozlesmesi", "calisan"),
    "hizmet": ("referans_abonelik_sozlesmesi", "musteri"),
    "diger": ("referans_serbest_calisan_sozlesmesi", "taraf"),
}

# (tür, madde başlangıcı, kural, kanun dayanağı, geçerlilik)
BEKLENEN = [
    # ---- iş
    ("is", "MADDE 5 -", "fazla_mesai_dahil", "IK_41", "belirsiz"),
    ("is", "MADDE 6 -", "tek_tarafli_gorev_yer", "IK_22", "belirsiz"),
    ("is", "MADDE 7 -", "ucret_tek_tarafli_degisiklik", "IK_22", "gecersiz_olabilir"),
    ("is", "MADDE 8 -", "ucret_kesinti", "IK_38", "gecersiz_olabilir"),
    ("is", "MADDE 9 -", "ibraname_onceden", "TBK_420_IBRA", "gecersiz_olabilir"),
    ("is", "MADDE 10 -", "son_ucret_odenmez", "IK_32", "gecersiz_olabilir"),
    ("is", "MADDE 11 -", "cezai_sart_isci", "TBK_420", "gecersiz_olabilir"),
    ("is", "MADDE 12 -", "egitim_gideri", "TBK_420", "gecerli_ama_riskli"),
    ("is", "MADDE 13 -", "yillik_izin_az", "IK_53", "gecersiz_olabilir"),
    ("is", "MADDE 14 -", "rekabet_yasagi", "TBK_445", "gecerli_ama_riskli"),
    # ---- abonelik / hizmet
    ("hizmet", "3. Üyelik", "otomatik_yenileme", "ABONELIK_YON", "gecersiz_olabilir"),
    ("hizmet", "4. Şirket", "tek_tarafli_degisiklik", "TKHK_5", "gecersiz_olabilir"),
    ("hizmet", "5. Ödenen", "cayma_hakki_yok", "TKHK_48", "gecersiz_olabilir"),
    ("hizmet", "6. Üyeliğini", "cayma_kalan_donem", "ABONELIK_YON", "gecersiz_olabilir"),
    ("hizmet", "7. Üyelik iptali", "fesih_zor", "ABONELIK_YON", "gecersiz_olabilir"),
    ("hizmet", "8. Şirket", "sorumluluk_reddi", "TBK_115", "gecersiz_olabilir"),
    ("hizmet", "9. Üyenin", "veri_paylasim", "KVKK_5", "belirsiz"),
    ("hizmet", "10. Ödemelerin", "yuksek_faiz", "TBK_88_120", "belirsiz"),
    ("hizmet", "11. Şirket", "tek_tarafli_fesih_genel", "TBK_20_25", "belirsiz"),
    ("hizmet", "12. Uyuşmazlıklarda", "yetkili_mahkeme_tuketici", "TKHK_73", "gecersiz_olabilir"),
    # ---- diğer (serbest çalışan)
    ("diger", "MADDE 4 -", "tek_tarafli_degisiklik_genel", "TBK_20_25", "gecersiz_olabilir"),
    ("diger", "MADDE 5 -", "ceza_kosulu_genel", "TBK_182", "belirsiz"),
    ("diger", "MADDE 6 -", "tek_tarafli_fesih_genel", "TBK_20_25", "belirsiz"),
    ("diger", "MADDE 7 -", "sorumluluk_reddi", "TBK_115", "gecersiz_olabilir"),
    ("diger", "MADDE 8 -", "otomatik_yenileme_genel", "TBK_20_25", "gecerli_ama_riskli"),
    ("diger", "MADDE 9 -", "genel_feragat", "TBK_20_25", "gecersiz_olabilir"),
    ("diger", "MADDE 10 -", "veri_paylasim", "KVKK_5", "belirsiz"),
    ("diger", "MADDE 11 -", "yetkili_mahkeme_genel", "HMK_18", "belirsiz"),
]


@pytest.mark.parametrize("tur,baslangic,kural,ref,gecerlilik", BEKLENEN)
def test_riskli_madde_dogru_kural_ve_kanunla_bulunur(tur, baslangic, kural, ref, gecerlilik):
    ad, rol = SOZLESMELER[tur]
    r = _rapor(ad, tur, rol)
    m = _madde(r, baslangic)
    bulgular = {f["id"].rsplit("-", 1)[0]: f for f in r["bulgular"] if f["madde_id"] == m}
    assert kural in bulgular, f"{kural} bulunamadı; bulunanlar: {list(bulgular)}"
    assert bulgular[kural]["yasal_dayanak"]["id"] == ref
    assert bulgular[kural]["gecerlilik"] == gecerlilik


@pytest.mark.parametrize("tur,baslangic", [
    ("is", "MADDE 1 -"), ("is", "MADDE 2 -"), ("is", "MADDE 3 -"), ("is", "MADDE 4 -"),
    ("is", "MADDE 15 -"), ("is", "MADDE 16 -"),
    ("hizmet", "1. Bu sözleşme"), ("hizmet", "2. Üyelik süresi"), ("hizmet", "13. Üye"),
    ("diger", "MADDE 1 -"), ("diger", "MADDE 2 -"), ("diger", "MADDE 3 -"), ("diger", "MADDE 12 -"),
])
def test_kanuna_uygun_maddede_yanlis_alarm_yok(tur, baslangic):
    ad, rol = SOZLESMELER[tur]
    r = _rapor(ad, tur, rol)
    m = _madde(r, baslangic)
    assert [f["baslik"] for f in r["bulgular"] if f["madde_id"] == m] == []


# ------------------------------------------------------------------ türe göre doğru açıklama
def test_yetki_aciklamasi_ture_gore_degisir():
    kira = kurallar("Uyuşmazlıklarda Ankara mahkemeleri yetkilidir.", "kira")
    hizmet = kurallar("Uyuşmazlıklarda Ankara mahkemeleri yetkilidir.", "hizmet")
    diger = kurallar("Uyuşmazlıklarda Ankara mahkemeleri yetkilidir.", "diger")
    assert (kira, hizmet, diger) == (["yetkili_mahkeme"], ["yetkili_mahkeme_tuketici"], ["yetkili_mahkeme_genel"])
    r = analyzer.analyze(_oku("referans_abonelik_sozlesmesi"), "hizmet", "musteri", "kural")
    f = next(x for x in r["bulgular"] if x["id"].startswith("yetkili_mahkeme_tuketici"))
    assert "sulh hukuk" not in f["neden"] and "tüketici" in f["neden"]


def test_tuketici_disi_sozlesmede_tuketici_kanununa_atif_yapilmaz():
    r = _rapor("referans_serbest_calisan_sozlesmesi", "diger", "taraf")
    for f in r["bulgular"]:
        ids = {f["yasal_dayanak"]["id"]} if f["yasal_dayanak"] else set()
        assert not ids & {"TKHK_48", "TKHK_73", "ABONELIK_YON"}, f["baslik"]


def test_abonelikte_otomatik_uzama_gecersiz_sirketler_arasinda_degil():
    assert kurallar("Sözleşme süre sonunda aynı şartlarla otomatik olarak yenilenir.", "hizmet") == ["otomatik_yenileme"]
    assert kurallar("Sözleşme süre sonunda aynı şartlarla otomatik olarak yenilenir.", "diger") == ["otomatik_yenileme_genel"]


def test_kalan_donem_ucreti_cayma_bedelini_gecersiz_kilar():
    assert kurallar("Müşteri erken çıkarsa kalan ayların ücretinin tamamını cayma bedeli olarak öder.", "hizmet") == ["cayma_kalan_donem"]
    assert kurallar("Taahhüt bozulursa sağlanan indirimler iade edilir.", "hizmet") == ["cayma_bedeli"]


@pytest.mark.parametrize("cumle,tur,beklenen", [
    ("İşçinin ücreti ancak işçinin yazılı kabulüyle değiştirilebilir.", "is", []),
    ("İş sözleşmesi sona erdiğinde işçinin tüm hakları tam olarak ödenir.", "is", []),
    ("İbraname, sözleşmenin sona ermesinden bir ay geçtikten sonra banka yoluyla ödeme yapılarak düzenlenir.", "is", []),
    ("Taraflardan her biri 30 gün önceden yazılı bildirimde bulunarak sözleşmeyi feshedebilir.", "diger", []),
    ("Müşteri dilediği zaman aboneliğini sona erdirebilir.", "hizmet", []),
    ("Sözleşme kendiliğinden uzamaz.", "hizmet", []),
])
def test_yeni_kurallarda_yanlis_alarm_yok(cumle, tur, beklenen):
    assert kurallar(cumle, tur) == beklenen


# ------------------------------------------------------------------ yapay zekâ birleştirmesi (iş sözleşmesi)
def test_is_sozlesmesinde_yapay_zekanin_zayif_degerlendirmesi_duzeltilir(monkeypatch):
    metin = _oku("referans_is_sozlesmesi")
    kural = analyzer.analyze(metin, "is", "calisan", "kural")
    m9 = _madde(kural, "MADDE 9 -")
    ai = [{"id": "ai-1", "madde_id": m9, "madde_baslik": "", "risk": "orta", "kategori": "Hak kaybı",
           "baslik": "İbraname imzalatılıyor", "alinti": "", "alinti_konum": None,
           "sade": "İşe girerken ibraname imzalamanız isteniyor.", "neden": "Bu riskli olabilir.",
           "oneri": "", "alternatif": None, "yasal_dayanak": knowledge.get_ref("TBK_420"),
           "ek_dayanaklar": [], "gecerlilik": "gecerli_ama_riskli", "kaynak": "ai"}]
    monkeypatch.setattr(ai_engine, "is_enabled", lambda: True)
    monkeypatch.setattr(ai_engine, "analyze", lambda *a, **k: {
        "sozlesme_turu": "is", "genel_ozet": "", "bulgular": ai, "eksik_maddeler": [],
        "onemli_tarihler": [], "sorulacak_sorular": []})
    r = analyzer.analyze(metin, "is", "calisan", "ai")
    f = next(x for x in r["bulgular"] if x["madde_id"] == m9 and x["kaynak"] == "ai")
    assert f["yasal_dayanak"]["id"] == "TBK_420_IBRA"
    assert f["gecerlilik"] == "gecersiz_olabilir"
    assert f["risk"] == "yuksek"
    assert "bir ay" in f["neden"]


# ------------------------------------------------------------------ bilgi tabanı
def test_tum_kanun_ozetleri_dogrulanmis_ve_kaynakli():
    for rid, ref in knowledge.legal_refs().items():
        assert ref["dogrulama_tarihi"], f"{rid} kaynağıyla karşılaştırılmamış"


@pytest.mark.parametrize("rid,ifade", [
    ("ABONELIK_YON", "bir yıl ve daha uzun"),
    ("ABONELIK_YON", "kendiliğinden uzama hükmü konulamaz"),
    ("IK_41", "270 saat"),
    ("IK_53", "50 yaş"),
    ("TBK_115", "hafif kusurdan sorumsuzluk"),
    ("TBK_20_25", "TBK m. 24"),
    ("TBK_420_IBRA", "en az bir ay"),
    ("TKHK_73", "yerleşim yerindeki tüketici mahkemesinde"),
    ("TKHK_48", "İş yerinde yüz yüze kurulan"),
    ("IK_17", "kısaltılamaz"),
])
def test_ozetler_kanundaki_kritik_kurali_icerir(rid, ifade):
    assert ifade in knowledge.get_ref(rid)["ozet"]


def test_talimat_tum_turler_icin_kontrol_listesi_icerir():
    s = ai_engine._SYSTEM_ANALYZE
    assert "İş sözleşmelerinde" in s and "Abonelik ve tüketici" in s and "Diğer sözleşmelerde" in s
    assert "TBK_420_IBRA" in s and "TKHK_73" in s
