# LexPlain: Yapay Zekâ Destekli Sözleşme Sadeleştirici

Kira kontratı, iş sözleşmesi, abonelik veya hizmet sözleşmesi gibi ağır dilli metinlerdeki **kullanıcı aleyhine maddeleri**
bulur. Bunları **sade Türkçe** ile açıklar, kanuna aykırı olabilecekleri işaretler ve karşı tarafa önerilecek
daha dengeli madde metnini hazırlar.

> **SENG 461: Web Programming with Python and Git** dersi projesi. Backend **FastAPI**, frontend **saf HTML/CSS/JS + Bootstrap**.

## Özellikler

| Özellik | Açıklama |
|---|---|
| Çoklu giriş | Metin yapıştırma, PDF, Word (.docx), TXT, fotoğraf (JPG/PNG, yapay zekâ ile OCR). PDF'te metin katmanı olmayan (taranmış) her sayfa ayrıca okunur; okunamayan sayfa varsa kullanıcı uyarılır |
| Rol seçimi | Kiracı / ev sahibi, çalışan / işveren, müşteri / firma ve "başka bir sözleşme" (rol serbest metinle yazılır): riskler kimin gözünden bakıldığına göre değişir |
| Sözleşme türleri | Kira (TBK), iş (İş Kanunu, TBK hizmet sözleşmesi), hizmet/abonelik (TKHK) için ayrıntılı kurallar; diğer türler yapay zekâ ile |
| Yapay zekâ analizi | **Google Gemini** (varsayılan) veya Anthropic Claude ile madde madde risk tespiti, sade açıklama, öneri ve alternatif metin |
| Halüsinasyon koruması | Kanun atıfları yalnızca doğrulanmış bilgi tabanından (`app/data/legal_refs.json`) seçilebilir; model alıntıları metinde doğrulanır, olmayan madde kimlikleri atılır |
| Kural motoru | API anahtarı olmadan da çalışır; yapay zekâ modunda kaçırılan bilinen kalıpları tamamlar |
| "Geçersiz olabilir" ayrımı | Kanuna aykırı olabilecek maddeler, geçerli ama riskli maddelerden ayrı gösterilir |
| Sözleşmede göster | Her bulgu, sözleşme metnindeki doğrulanmış alıntıya yan panelde (mobilde tam ekran) götürür; eşleşme doğrulanamazsa kaynak tahmin edilmez ve bu açıkça belirtilir |
| Net karar | Sonuç ekranı tek cümlelik bir kararla ve kompakt bir risk dağılımıyla başlar; ayrıntılar akordeon bulgularda |
| Eksik madde tespiti | Depozito iade süresi, teslim tutanağı, ödeme yöntemi gibi olması gereken hükümler |
| Önemli tarihler | Başlangıç/bitiş ve son bildirim günü hesabı, **.ics takvim dosyası** |
| Hesaplayıcılar | Yasal kira artışı (TÜFE), depozito sınırı, erken çıkış maliyeti |
| Soru-cevap | Sözleşme hakkında sohbet; cevaplar madde atıflı, tıklanabilir |
| Pazarlık mesajı | Alternatif metinlerden karşı tarafa gönderilecek hazır değişiklik talebi |
| KVKK | TC kimlik no (algoritma kontrollü), IBAN, cep ve sabit telefon, e-posta analizden **önce** maskelenir; sohbet soruları ve "Diğer" türdeki serbest rol açıklaması da maskelenir; hiçbir şey saklanmaz. Fotoğraflar metne çevrilmek için yapay zekâya gönderilir, maskeleme okunan metne uygulanır. |
| Rapor | Yazdırma / PDF olarak kaydetme |
| Web sitesi | Menü, karşılama bölümü, "Nasıl çalışır?", "Neleri yakalar?", örnek karşılaştırma, sık sorulanlar ve alt bilgi; mobilde açılır menü |

## Kurulum

```bash
git clone https://github.com/esracanunal/LexPlain.git
cd LexPlain
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env              # Windows: copy .env.example .env
# .env içine GEMINI_API_KEY=... yazın (opsiyonel; yoksa temel inceleme modu çalışır)

uvicorn app.main:app --reload
```

- Arayüz: <http://127.0.0.1:8000>

> `static/index.html` dosyasını çift tıklayarak açmayın. Sayfa yalnızca sunucu üzerinden doğru görünür; doğrudan açılırsa ekranda bu uyarı gösterilir.
- Otomatik API belgesi (Swagger): <http://127.0.0.1:8000/docs>

### Yapay zekâ anahtarı

| Sağlayıcı | Anahtar nereden alınır? | .env satırı |
|---|---|---|
| Google Gemini (önerilen) | <https://aistudio.google.com/apikey> | `GEMINI_API_KEY=...` |
| Anthropic Claude | <https://console.anthropic.com> | `ANTHROPIC_API_KEY=...` |

Hangi anahtar varsa o kullanılır; ikisi de varsa Gemini seçilir (`AI_PROVIDER` ile değiştirilebilir).
Model adı `GEMINI_MODEL` ile değiştirilebilir. Google model adlarını zaman zaman günceller; "model bulunamadı"
hatası alırsanız <https://ai.google.dev/gemini-api/docs/models> sayfasındaki güncel bir Flash modelini yazın.

**Anahtarı asla git'e göndermeyin**;
`.env` dosyası `.gitignore` içindedir.

## Testler

```bash
pytest -q
```

200'den fazla test vardır: maskeleme, maddelere ayırma, kural motoru, tarih hesabı, tüm API uç noktaları, dosya
yükleme ve yapay zekâ çıktısının doğrulanması. Yapay zekâ çağrıları **mock** ile taklit edildiği için testler
internet veya API anahtarı gerektirmez.

## Mimari

```
Tarayıcı (HTML/CSS/JS + Bootstrap)
   │  fetch (JSON / multipart)
   ▼
FastAPI  app/main.py
   ├─ extract.py      PDF / DOCX / TXT / fotoğraf → metin
   ├─ privacy.py      KVKK maskeleme
   ├─ splitter.py     maddelere ayırma (konum bilgisiyle)
   ├─ analyzer.py     akış yönetimi + yapay zekâ/kural birleştirme
   │    ├─ ai_engine.py    Gemini / Claude (JSON şemasıyla yapılandırılmış çıktı)
   │    └─ rule_engine.py  düzenli ifade kuralları + özel kontroller
   ├─ report.py       tür/rol tespiti, risk puanı, tarih hesapları
   └─ knowledge.py ← data/legal_refs.json, data/rules.json
```

### Analiz akışı

1. Metin normalleştirilir ve kişisel veriler maskelenir.
2. Metin `MADDE n`, `n.`, `n)` başlıklarına göre (yoksa paragraf/cümle) maddelere bölünür.
3. **Kural motoru** her zaman çalışır.
4. API anahtarı varsa **yapay zekâ** maddeleri kullanıcı rolüne göre inceler. Çıktı bir JSON şemasına
   zorlanır (`tool_choice`). Madde kimlikleri ve kanun referansları `enum` ile sınırlandırılır.
5. Yapay zekâ çıktısı doğrulanır: olmayan madde atılır, metinde geçmeyen alıntı gerçek madde metniyle
   değiştirilir, bilinmeyen kanun referansı silinir.
6. Yapay zekânın hiç değinmediği maddelerdeki kural bulguları rapora eklenir (`kaynak: "kural"`).
7. Risk puanı deterministik olarak hesaplanır. Yapay zekâ hata verirse kural raporu döner ve kullanıcı uyarılır.

### Bilgi tabanı ve doğrulama

Kanun metinlerinin tamamı projede yoktur. `app/data/legal_refs.json` elle yazılmış kısa kanun özetlerini tutar;
yapay zekâ ve kurallar yalnızca bu özetlere atıf yapabilir. Bu yüzden bir özet yanlışsa rapor da yanlış olur.

- Her özette `kaynak` (mevzuat.gov.tr bağlantısı), `dogrulama_tarihi` (özetin kanun metniyle en son
  karşılaştırıldığı gün; `null` ise henüz karşılaştırılmadı) ve `emredici` (sözleşmeyle aleyhe değiştirilemeyen
  hüküm) alanları bulunur.
- `rules.json` içindeki bir kural `ref` ile ana dayanağını, `ek_refler` ile diğer dayanaklarını gösterir;
  `rol_risk` ile riskin role göre farklı gösterilmesi sağlanabilir.
- Yapay zekâ bir konuyu bir kuralla aynı maddede bulursa, bulgunun kanun atfı, geçerlilik değerlendirmesi, başlığı
  ve "Size etkisi" açıklaması kuralın doğrulanmış metinleriyle düzeltilir. Emredici bir hükme atıf yapıp
  "geçerli ama riskli" diyen yapay zekâ bulgusu "belirsiz" olarak işaretlenir.
- `tests/test_kira_genel_ozel_referans.py`, gerçek bir matbu kira sözleşmesinde (`samples/kira_sozlesmesi_genel_ozel_kosullar.txt`)
  hangi maddelerin hangi kanun maddesiyle bulunması gerektiğini sabitler.
- `tests/test_tum_turler_referans.py` aynı kontrolü iş (`samples/referans_is_sozlesmesi.txt`), abonelik
  (`samples/referans_abonelik_sozlesmesi.txt`) ve diğer (`samples/referans_serbest_calisan_sozlesmesi.txt`) sözleşmeler
  için yapar; kanuna uygun maddelerde yanlış alarm verilmediğini de denetler.
- Bazı riskler sözleşme türüne göre farklı kanuna dayanır (ör. yetkili mahkeme: kirada HMK, abonelikte TKHK m. 73;
  otomatik uzama: abonelikte yönetmelik yasağı, şirketler arasında genel işlem koşulu). Bu yüzden bu kurallar türlere
  ayrılmıştır (`yetkili_mahkeme`, `yetkili_mahkeme_tuketici`, `yetkili_mahkeme_genel` gibi).

Bir özeti değiştirirken kanunun güncel metnini mevzuat.gov.tr'den kontrol edip `dogrulama_tarihi` alanını güncelleyin.

## API

| Yöntem | Yol | Açıklama |
|---|---|---|
| GET | `/api/health` | Durum, yapay zekâ aktif mi |
| GET | `/api/meta` | Sözleşme türleri, roller, dosya türleri |
| POST | `/api/analyze` | `{metin, sozlesme_turu, rol, mod}` → rapor |
| POST | `/api/analyze-file` | multipart: `dosya` (tek dosya ya da en fazla 10 sayfa fotoğrafı), `sozlesme_turu`, `rol`, `mod` → rapor |
| POST | `/api/compare` | `{eski_metin, yeni_metin, sozlesme_turu, rol}` → değişen maddeler ve risk değişimi |
| POST | `/api/ask` | `{metin, soru, rol, gecmis[]}` → `{cevap, ilgili_maddeler}` |
| GET | `/api/samples/{kira\|hizmet\|is}` | Örnek sözleşmeler |

## Canlı demo (Render)

**Canlı adres:** <https://lexplain-w5ac.onrender.com>

Depoda bir `render.yaml` dosyası var; Render bu dosyaya göre servisi kendisi kurar.

1. <https://render.com> adresinde GitHub hesabınızla oturum açın.
2. **New → Blueprint** seçin ve `LexPlain` deposunu bağlayın.
3. İstendiğinde `GEMINI_API_KEY` değerini girin (yalnızca Render'da saklanır, depoya girmez).
4. Kurulum bitince verilen `https://lexplain-….onrender.com` adresini açın.

Ücretsiz sunucu bir süre kullanılmayınca uyur; ilk açılış 30-60 saniye sürebilir. Yapay zekâ kotasının
tükenmemesi için IP başına dakikada 5 analiz ve 20 soru sınırı açıktır (`RATE_LIMIT_ANALYZE`, `RATE_LIMIT_ASK`).

## Bilgi tabanını genişletme

- **Yeni kanun özeti:** `app/data/legal_refs.json` dosyasına yeni kimlikle ekleyin. Yapay zekâ bunu
  otomatik olarak kullanabilir hâle gelir.
- **Yeni kural:** `app/data/rules.json` → `kurallar` listesine ekleyin. `desenler` alanında her iç liste bir
  **VE** grubudur, gruplar birbirine **VEYA** ile bağlanır. Düzenli ifadeler Türkçe küçük harfe çevrilmiş
  metne uygulanır. `anahtar` alanı kuralın konusunu tanıyan bir düzenli ifadedir: yapay zekâ aynı maddede
  bu konuya değinmişse kural bulgusu tekrar gösterilmez, değinmemişse ayrı bir risk olarak eklenir.
- Her yeni kural için `tests/` altına bir test eklemeyi unutmayın.

## Ekip

| Üye | Sorumluluk |
|---|---|
| Esra | Repo yönetimi, FastAPI uç noktaları (`main.py`), sayfa yapısı ve tasarım (`index.html`, `style.css`), belgeler |
| Cerenay | Türkçe metin yardımcıları, KVKK maskeleme, maddelere ayırma, dosyadan metin çıkarma, arayüz etkileşimi (`app.js`) |
| Emir | Yapay zekâ entegrasyonu (`ai_engine.py`), analiz akışı (`analyzer.py`), sağlayıcı, çekirdek ve API testleri |
| Enes | Mevzuat bilgi tabanı, kural motoru (`rules.json`, `rule_engine.py`), risk puanı ve tarih hesapları (`report.py`) |

## Geliştirme süreci

Proje GitHub üzerinde dal (branch) ve pull request akışıyla geliştirildi:

1. Her özellik `main`'den açılan ayrı bir dalda geliştirilir (`feature/...`, hata düzeltmeleri `fix/...`).
2. Her mantıksal değişiklik ayrı bir commit olur.
3. Dal GitHub'a gönderilip pull request açılır; açıklamada ne eklendiği ve nedeni yazılır.
4. Başka bir ekip üyesi değişikliği inceler ve onaylar (`main` dalı korumalıdır, onaysız birleştirme yapılamaz).
5. PR birleştirilir ve dal silinir.

```bash
git checkout main && git pull
git checkout -b feature/yeni-ozellik
# ... değişiklikler ...
pytest -q
git add <dosyalar> && git commit -m "feat: kısa ve açıklayıcı mesaj"
git push -u origin feature/yeni-ozellik
```

Commit mesajlarında `feat:`, `fix:`, `test:`, `docs:`, `chore:` önekleri kullanılır.

## Sınırlamalar ve yasal uyarı

- Bu uygulama **hukuki danışmanlık değildir**. Hukuki danışmanlık avukatlara ait bir faaliyettir. Uygulama
  bilgilendirme ve farkındalık amacı taşır.
- Mevzuat değişebilir (ör. kira artış sınırları). `legal_refs.json` düzenli olarak güncellenmelidir.
- Kural tabanlı mod yalnızca bilinen kalıpları yakalar. Yapay zekâ modu daha kapsamlıdır ama yine de
  hata yapabilir. Her bulgu orijinal metinle birlikte gösterilir, böylece kullanıcı kontrol edebilir.
- Ad-soyad ve adres yalnızca "Kiracı: …", "Adres: …" gibi etiketli alanlarda maskelenir; metin içinde geçen isimler maskelenmez.
- Geliştirme sürecinde yapay zekâ destekli kodlama araçlarından yardım alınmıştır.

## Geliştirme fikirleri

- Kredi, araç kiralama gibi yeni sözleşme türleri için ayrıntılı kurallar
- İngilizce/Arapça/Rusça açıklama (Türkiye'de kira sözleşmesi imzalayan yabancılar için)
- Kullanıcı hesabı ve geçmiş raporlar (veritabanı)
