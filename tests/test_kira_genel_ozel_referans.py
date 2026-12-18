"""Referans sözleşme: genel ve özel koşullu matbu konut kira sözleşmesi (samples/kira_sozlesmesi_genel_ozel_kosullar.txt).

Bu sözleşme için canlı sitede şu hatalar görüldü:
- tamir maddesi TBK 317'ye bağlandı ve "geçerli olabilir" denildi (doğrusu TBK 301, emredici),
- kira artışı ve yetki maddelerine "geçerli olabilir" denildi; kural motoru doğru sonucu bulduğu hâlde
  yapay zekâ bulgusu onu ezdi,
- yetki maddesinde konut kiracısına "tüketici mahkemesi" denildi (kira davalarına sulh hukuk mahkemesi bakar),
- kefalette "sürenin el yazısıyla yazılması" şartı uyduruldu,
- yanlış endeks (yıllık değişim), dövize bağlı yeniden belirleme, ayıp haklarının kısıtlanması, ispat yükü,
  depozitonun ev sahibine verilmesi ve olağan onarımların kiracıya yüklenmesi hiç bulunamadı.
Bu testler bu sonuçların bir daha bozulmamasını sağlar.
"""
import pytest

from app import ai_engine, analyzer, knowledge

METIN = open("samples/kira_sozlesmesi_genel_ozel_kosullar.txt", encoding="utf-8").read()


def _rapor(rol="kiraci"):
    return analyzer.analyze(METIN, "kira", rol, "kural")


def _madde(rapor, baslangic):
    return next(c["id"] for c in rapor["maddeler"] if c["text"].startswith(baslangic))


def _bulgu(rapor, madde_id, kural_id):
    return next((f for f in rapor["bulgular"]
                 if f["madde_id"] == madde_id and f["id"].rsplit("-", 1)[0] == kural_id), None)


# Madde başlangıcı → (kural, kanun dayanağı, geçerlilik)
BEKLENEN = [
    ("13- Kiralanan şeye ait yakıt", "tum_tamirat_kiraci", "TBK_301", "gecersiz_olabilir"),
    ("13- Kiralanan şeye ait yakıt", "belirsiz_giderler", "TBK_341", "belirsiz"),
    ("9- Kiracı, kiralanandaki", "olagan_onarim_kiraci", "TBK_317", "belirsiz"),
    ("12- Kiralananın iyi ve", "ispat_yuku_kiraci", "TBK_301", "belirsiz"),
    ("14- Kiracı, doğal gaz", "ek_tahliye_sebebi", "TBK_354", "gecersiz_olabilir"),
    ("15- Takip eden yıllarda", "kira_artis_tek_tarafli", "TBK_344", "gecersiz_olabilir"),
    # Yıllık değişim döneme göre sınırın üstünde de altında da kalabilir: madde kendiliğinden geçersiz değildir.
    ("15- Takip eden yıllarda", "kira_artis_yanlis_endeks", "TBK_344", "belirsiz"),
    # Asıl sorun ev sahibinin kirayı tek başına yeniden belirlemesi (TBK 344); 32 sayılı Karar ek dayanak.
    ("15- Takip eden yıllarda", "kira_doviz_artis", "TBK_344", "gecersiz_olabilir"),
    ("18- Kiracı, kendisi veya", "ayip_haklari_kisitli", "TBK_304_307", "gecersiz_olabilir"),
    ("1- Kira bedelleri, her ayın", "muacceliyet", "TBK_346", "gecersiz_olabilir"),
    ("5- İşbu sözleşmeyi Garantör", "kefil_azami_yok", "TBK_583", "gecersiz_olabilir"),
    ("6- Kiracı depozito olarak", "depozito_elden", "TBK_342", "gecersiz_olabilir"),
    ("8- Sözleşmeden doğacak", "yetkili_mahkeme", "HMK_18", "gecersiz_olabilir"),
]


@pytest.mark.parametrize("baslangic,kural,ref,gecerlilik", BEKLENEN)
def test_kural_motoru_riskli_maddeyi_dogru_kanunla_bulur(baslangic, kural, ref, gecerlilik):
    r = _rapor()
    f = _bulgu(r, _madde(r, baslangic), kural)
    assert f, f"{kural} bulunamadı"
    assert f["yasal_dayanak"]["id"] == ref
    assert f["gecerlilik"] == gecerlilik


@pytest.mark.parametrize("baslangic", [
    "19- Kiracı, kiralanana yaptığı faydalı",  # TBK 321'e uygun: değer artışı istenemez
    "1- Kiracı, kiralananı özenle",
    "2- Kiracı, kiralananda ve çevrede",
    "4- Kiracı, kiralananı özenle kullanacak",  # özel koşul 4 kiracı lehine
])
def test_kanuna_uygun_maddede_yanlis_alarm_yok(baslangic):
    r = _rapor()
    m = _madde(r, baslangic)
    assert [f["baslik"] for f in r["bulgular"] if f["madde_id"] == m] == []


def test_tamir_bulgusu_ek_dayanaklari_ve_celiskiyi_gosterir():
    r = _rapor()
    f = _bulgu(r, _madde(r, "13- Kiralanan şeye ait yakıt"), "tum_tamirat_kiraci")
    ekler = {x["id"] for x in f["ek_dayanaklar"]}
    assert {"TBK_317", "TBK_346", "TBK_20_25"} <= ekler
    assert "onarımları ev sahibine veriyor" in f["neden"]


def test_kefalet_riski_role_gore_degisir():
    for rol, risk in (("kiraci", "dusuk"), ("kiraya_veren", "yuksek")):
        r = _rapor(rol)
        f = _bulgu(r, _madde(r, "5- İşbu sözleşmeyi Garantör"), "kefil_azami_yok")
        assert f["risk"] == risk, rol
    f = _bulgu(_rapor(), _madde(_rapor(), "5- İşbu sözleşmeyi Garantör"), "kefil_azami_yok")
    assert {"TBK_603", "TBK_598"} <= {x["id"] for x in f["ek_dayanaklar"]}


# ------------------------------------------------------------------ canlı sitedeki hatalı yapay zekâ çıktısı
def _ai(madde_id, baslik, ref, gecerlilik, risk, neden, kategori="Genel", sade="Madde ne diyor."):
    return {"id": f"ai-{madde_id}", "madde_id": madde_id, "madde_baslik": "", "risk": risk, "kategori": kategori,
            "baslik": baslik, "alinti": "", "alinti_konum": None, "sade": sade, "neden": neden,
            "oneri": "Öneri.", "alternatif": None, "yasal_dayanak": knowledge.get_ref(ref),
            "ek_dayanaklar": [], "gecerlilik": gecerlilik, "kaynak": "ai"}


@pytest.fixture
def canli_rapor(monkeypatch):
    kural = _rapor()
    m = lambda b: _madde(kural, b)  # noqa: E731
    bulgular = [
        _ai(m("13- Kiralanan şeye ait yakıt"), "Tüm tamir ve bakım giderlerinin kiracıya yüklenmesi", "TBK_317",
            "gecerli_ama_riskli", "yuksek",
            "Kanuna göre kiracı sadece olağan temizlik ve küçük bakım giderlerinden sorumludur; büyük onarımlar ev sahibine aittir.",
            sade="Binanın ana yapısı, tesisatın eskimesi veya demirbaşların bozulması gibi esaslı onarımları "
                 "kiracıya ödetmeye çalışıyor."),
        _ai(m("1- Kira bedelleri, her ayın"), "Tek kira gecikmesinde tüm borcun istenebilmesi", "TBK_346",
            "gecersiz_olabilir", "yuksek", "Konut kiralarında bu tür muacceliyet şartları kanunen geçersizdir."),
        _ai(m("14- Kiracı, doğal gaz"), "Sözleşmeye ek tahliye sebebi eklenmiş", "TBK_354",
            "gecersiz_olabilir", "orta", "Ek tahliye sebepleri kiracı aleyhine geçersiz sayılabilir."),
        _ai(m("15- Takip eden yıllarda"), "Yasal sınırın üzerinde kira artışı talebi", "TBK_344",
            "gecerli_ama_riskli", "orta", "Konut kiralarında artış oranı TÜFE ile sınırlandırılmıştır.",
            sade="Kira artışının '12 aylık ortalama' yerine 'yıllık değişim' oranıyla yapılması isteniyor."),
        _ai(m("5- İşbu sözleşmeyi Garantör"), "Kefalet limitinin ve süresinin belirsizliği", "TBK_583",
            "gecersiz_olabilir", "orta",
            "Kefalet sözleşmelerinde kefilin sorumlu olacağı azami tutarın ve sürenin el yazısıyla belirtilmesi zorunludur."),
        _ai(m("8- Sözleşmeden doğacak"), "Yetkili mahkeme sınırlaması", "HMK_18", "gecerli_ama_riskli", "dusuk",
            "Tüketici olarak kendi yerleşim yerinizdeki mahkemelerde de dava açma hakkınız vardır."),
    ]

    def sahte(clauses, ctype, role, role_note=""):
        return {"sozlesme_turu": ctype, "genel_ozet": "Özet.", "bulgular": [dict(b) for b in bulgular],
                "eksik_maddeler": [], "onemli_tarihler": [], "sorulacak_sorular": []}

    monkeypatch.setattr(ai_engine, "is_enabled", lambda: True)
    monkeypatch.setattr(ai_engine, "analyze", sahte)
    return analyzer.analyze(METIN, "kira", "kiraci", "ai")


def _ai_bulgusu(rapor, baslangic):
    m = _madde(rapor, baslangic)
    return next(f for f in rapor["bulgular"] if f["madde_id"] == m and f["kaynak"] == "ai")


def test_tamirde_yanlis_atif_ve_gecerlilik_duzeltilir(canli_rapor):
    f = _ai_bulgusu(canli_rapor, "13- Kiralanan şeye ait yakıt")
    assert f["yasal_dayanak"]["id"] == "TBK_301"
    assert f["gecerlilik"] == "gecersiz_olabilir"
    assert "TBK_317" in {x["id"] for x in f["ek_dayanaklar"]}
    assert f["kural_dogrulamasi"] is True


def test_kira_artisinda_gecerlilik_duzeltilir_ve_kacan_sorunlar_eklenir(canli_rapor):
    f = _ai_bulgusu(canli_rapor, "15- Takip eden yıllarda")
    assert f["gecerlilik"] == "gecersiz_olabilir"
    m = _madde(canli_rapor, "15- Takip eden yıllarda")
    kurallar = {x["id"].rsplit("-", 1)[0] for x in canli_rapor["bulgular"] if x["madde_id"] == m and x["kaynak"] == "kural"}
    # Döviz sorunu yapay zekâda yok: ayrı bulgu. Endeks sorunu yapay zekânın bulgusunda anlatılıyor: ona katılır.
    assert "kira_doviz_artis" in kurallar
    assert "kira_artis_yanlis_endeks" in kurallar or "12 aylık ortalamalara göre" in f["neden"]


def test_yetkide_tuketici_mahkemesi_denmez(canli_rapor):
    f = _ai_bulgusu(canli_rapor, "8- Sözleşmeden doğacak")
    assert f["gecerlilik"] == "gecersiz_olabilir"
    assert "üketici" not in f["neden"]
    assert "sulh hukuk" in f["neden"]


def test_kefalette_uydurulan_sure_sarti_duzeltilir(canli_rapor):
    f = _ai_bulgusu(canli_rapor, "5- İşbu sözleşmeyi Garantör")
    assert "sürenin el yazısıyla" not in f["neden"]
    assert "süre" not in f["baslik"]
    assert "TBK m. 603" in f["neden"]
    assert f["risk"] == "dusuk"  # derece kuralınkidir: geçersiz kefalet kiracıyı zorlamaz


@pytest.mark.parametrize("kural", ["ayip_haklari_kisitli", "depozito_elden", "ispat_yuku_kiraci",
                                   "olagan_onarim_kiraci", "belirsiz_giderler"])
def test_yapay_zekanin_kacirdigi_riskler_eklenir(canli_rapor, kural):
    assert any(f["id"].rsplit("-", 1)[0] == kural for f in canli_rapor["bulgular"])


def test_emredici_maddeye_dayanip_gecerli_diyen_bulgu_belirsiz_olur(monkeypatch):
    kural = _rapor()
    m = _madde(kural, "10- Kiralananın mülkiyet")  # hiçbir kuralın tetiklenmediği madde
    bulgu = _ai(m, "Vergi yükümlülüğü", "TBK_346", "gecerli_ama_riskli", "dusuk", "Açıklama.")
    monkeypatch.setattr(ai_engine, "is_enabled", lambda: True)
    monkeypatch.setattr(ai_engine, "analyze", lambda *a, **k: {
        "sozlesme_turu": "kira", "genel_ozet": "", "bulgular": [bulgu], "eksik_maddeler": [],
        "onemli_tarihler": [], "sorulacak_sorular": []})
    r = analyzer.analyze(METIN, "kira", "kiraci", "ai")
    f = next(x for x in r["bulgular"] if x["madde_id"] == m)
    assert f["gecerlilik"] == "belirsiz"


# ------------------------------------------------------------------ bilgi tabanı korumaları
def test_bilgi_tabaninda_bilinen_hatalar_geri_gelmez():
    assert "TKHK" not in knowledge.get_ref("HMK_18")["ozet"]
    assert "sulh hukuk" in knowledge.get_ref("HMK_18")["ozet"]
    assert "Büyük onarım" not in knowledge.get_ref("TBK_317")["ozet"]
    assert "değiştirilemez" in knowledge.get_ref("TBK_301")["ozet"]
    assert "süresinin el yazısıyla yazılmasını şart koşmaz" in knowledge.get_ref("TBK_583")["ozet"]
    assert "isteyemez" in knowledge.get_ref("TBK_321")["ozet"]


def test_her_referansin_kaynak_ve_dogrulama_alanlari_var():
    for rid, ref in knowledge.legal_refs().items():
        assert {"kaynak", "dogrulama_tarihi", "emredici"} <= set(ref), rid
    for rid in ("TBK_301", "TBK_317", "TBK_342", "TBK_344", "TBK_346", "TBK_354", "TBK_583", "HMK_18",
                "TBK_304_307", "TBK_321", "TBK_341", "TBK_598", "TBK_603"):
        assert knowledge.get_ref(rid)["dogrulama_tarihi"], rid


def test_kurallarin_ek_dayanaklari_bilgi_tabaninda_var():
    refs = knowledge.legal_refs()
    for rule in knowledge.rules():
        for ek in rule.get("ek_refler") or []:
            assert ek in refs, (rule["id"], ek)


def test_talimat_dogru_atif_ve_sekil_sartlarini_anlatir():
    s = ai_engine._SYSTEM_ANALYZE
    assert "TBK_301" in s and "TBK_304_307" in s
    assert "süre değildir" in s
    assert "12 aylık ortalamalara göre değişimidir" in s and "çoğu zaman sınırı aşan" not in s
    assert "tüketici işlemi değildir" in s


# ------------------------------------------------------------------ yeni kurallar: yanlış alarm ve yakalama
@pytest.mark.parametrize("cumle,beklenen", [
    ("Kira bedeli her yıl TÜFE on iki aylık ortalamalara göre değişim oranında artırılır.", []),
    ("Kira bedeli, bir önceki yılın aynı ayına göre TÜFE değişim oranını ve 12 aylık ortalamayı geçmemek üzere artırılır.", []),
    ("Depozito, kiraya verenin onayı olmadan çekilemeyecek şekilde vadeli tasarruf hesabına yatırılır.", []),
    ("Kiraya veren, kiralananda gerekli onarımları on gün içinde yaptırır.", []),
    ("Kira bedeli döviz kuruna bağlanamaz.", []),
    ("Kiracının ayıplardan doğan kanuni hakları saklıdır.", []),
    ("Kiraya veren, kiracının yazılı bildirimi olmadan sözleşmeyi bozamaz.", []),
    ("Kiracı, olağan kullanımdan doğan temizlik ve küçük bakım giderlerini karşılar.", []),
    ("Depozito kiraya verene elden verilmiştir.", ["depozito_elden"]),
    ("Kira bedeli her yıl Yİ-TÜFE yıllık değişim oranında artırılır.", ["kira_artis_yanlis_endeks"]),
    ("Kiracı, evdeki kusurlar nedeniyle kiradan indirim talep edemez.", ["ayip_haklari_kisitli"]),
    ("Kira bedeli dolar kurundaki artış oranında güncellenir.", ["kira_doviz_artis"]),
])
def test_yeni_kira_kurallari(cumle, beklenen):
    from tests.yardimci import kurallar
    assert kurallar(cumle) == beklenen


# ------------------------------------------------------------------ canlı sitedeki ikinci rapor (18.12.2026)
def test_tamir_bulgusuna_apartman_gideri_aciklamasi_karismaz(canli_rapor):
    """Tamir bulgusunda 'demirbaş' geçiyor diye 'her türlü apartman gideri' riski o bulguya katılmamalı."""
    f = _ai_bulgusu(canli_rapor, "13- Kiralanan şeye ait yakıt")
    assert "aidat" not in f["neden"]
    m = _madde(canli_rapor, "13- Kiralanan şeye ait yakıt")
    assert any(x["id"].rsplit("-", 1)[0] == "belirsiz_giderler" and x["madde_id"] == m for x in canli_rapor["bulgular"])


def test_iki_kural_karsilayan_bulgu_kendi_basligini_korur(canli_rapor):
    """Kira artışı bulgusu hem 'tek taraflı belirleme' hem 'yanlış endeks' kuralını karşılıyor;
    başlık içeriğe uymayan tek bir kuralın başlığıyla değiştirilmemeli."""
    f = _ai_bulgusu(canli_rapor, "15- Takip eden yıllarda")
    assert f["baslik"] == "Yasal sınırın üzerinde kira artışı talebi"
    assert "12 aylık ortalamalara göre" in f["neden"] and "hâkim" in f["neden"]


def test_alintisi_bulunamayan_bulguya_kuralin_alintisi_konur(canli_rapor):
    f = _ai_bulgusu(canli_rapor, "5- İşbu sözleşmeyi Garantör")
    assert f["alinti"] and f["alinti_konum"]
    assert canli_rapor["metin"][f["alinti_konum"]["start"]:f["alinti_konum"]["end"]] == f["alinti"]
