"""Rapor yapısı için ortak yardımcılar: sözleşme türü/rol tespiti, risk puanı, tarih çıkarımı."""
import re
from datetime import date, timedelta

from .textutil import parse_tr_number, tr_lower

CONTRACT_TYPES = {
    "kira": "Kira sözleşmesi",
    "hizmet": "Hizmet / abonelik sözleşmesi",
    "is": "İş sözleşmesi",
    "diger": "Diğer sözleşme",
}
ROLES = {
    "kira": {"kiraci": "Kiracı", "kiraya_veren": "Kiraya veren (ev sahibi)"},
    "hizmet": {"musteri": "Müşteri / tüketici", "firma": "Hizmet veren firma"},
    "is": {"calisan": "Çalışan", "isveren": "İşveren"},
    "diger": {"taraf": "Sözleşmenin tarafı"},
}
# "Zayıf taraf" rolleri: kurallar bu rollerin aleyhine olan maddeleri arar.
WEAK_ROLES = {"kiraci", "musteri", "calisan", "taraf"}
STRONG_FOR = {"kira": "kiraya_veren", "hizmet": "firma", "is": "isveren", "diger": "taraf"}
WEAK_FOR = {"kira": "kiraci", "hizmet": "musteri", "is": "calisan", "diger": "taraf"}
RISK_ORDER = {"yuksek": 0, "orta": 1, "dusuk": 2}
RISK_WEIGHT = {"yuksek": 18, "orta": 7, "dusuk": 1}
MISSING_WEIGHT = 3
SCORE_SCALE = 60  # bu ham puanda risk puanı ~63 olur

_TYPE_WORDS = {
    "kira": re.compile(r"kiracı|kiraya veren|kiralanan|mecur|kira bedeli|kira sözleşmesi"),
    "hizmet": re.compile(r"hizmet|abone|üyelik|müşteri|paket|taahhüt|tüketici"),
    "is": re.compile(r"işçi|işveren|iş sözleşmesi|personel|çalışan|maaş|mesai|deneme süresi|kıdem"),
}


def detect_contract_type(text: str) -> str:
    from .textutil import fold_tr

    low = fold_tr(tr_lower(text))  # Türkçe karaktersiz yazılmış metinler de tanınsın
    counts = {t: len(re.findall(fold_tr(rx.pattern), low)) for t, rx in _TYPE_WORDS.items()}
    best = max(counts, key=lambda t: counts[t])
    return best if counts[best] >= 2 else "diger"


def normalize_role(contract_type: str, role: str) -> str:
    if role in ROLES[contract_type]:
        return role
    # Rol bu türe ait değilse karşılığını seç: zayıf taraf ↔ zayıf taraf
    weak = not role or role == "otomatik" or role in WEAK_ROLES
    return WEAK_FOR[contract_type] if weak else STRONG_FOR[contract_type]


def risk_score(findings: list, missing: list) -> int:
    """0–100 arası kaba risk göstergesi.

    - Aynı maddeye ait birden fazla bulgu tek sayılır (en yüksek riskli olanı).
    - Ham puan doğrusal toplanmaz; doygunluk eğrisiyle 100'e yaklaşır. Böylece birkaç
      yüksek riskli madde puanı hemen 100'e çıkarmaz, gerçekten çok sorunlu sözleşmeler ayrışır.
    """
    import math

    worst = {}
    for f in findings:
        key = f.get("madde_id")
        w = RISK_WEIGHT.get(f["risk"], 0)
        worst[key] = max(worst.get(key, 0), w)
    raw = sum(worst.values()) + MISSING_WEIGHT * len(missing)
    return round(100 * (1 - math.exp(-raw / SCORE_SCALE)))


def risk_label(score: int) -> str:
    if score >= 70:
        return "Yüksek"
    if score >= 35:
        return "Orta"
    return "Düşük"


def count_by_risk(findings: list) -> dict:
    counts = {"yuksek": 0, "orta": 0, "dusuk": 0}
    for f in findings:
        counts[f["risk"]] = counts.get(f["risk"], 0) + 1
    return counts


def sort_findings(findings: list) -> list:
    return sorted(findings, key=lambda f: (RISK_ORDER.get(f["risk"], 9), f.get("_pos", 0)))


# ---------- Tarih ve süre çıkarımı ----------
_MONTHS = {"ocak": 1, "şubat": 2, "mart": 3, "nisan": 4, "mayıs": 5, "haziran": 6, "temmuz": 7,
           "ağustos": 8, "eylül": 9, "ekim": 10, "kasım": 11, "aralık": 12}
_DATE_PATTERNS = [
    # 01.09.2026, 1/9/2026, 01-09-2026
    (re.compile(r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{4})(?!\d)"), lambda m: (m[3], m[2], m[1])),
    # 2026-09-01 (ISO)
    (re.compile(r"(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)"), lambda m: (m[1], m[2], m[3])),
    # 1 Eylül 2026
    (re.compile(r"(?<!\d)(\d{1,2})\s+(" + "|".join(_MONTHS) + r")\s+(\d{4})(?!\d)"),
     lambda m: (m[3], _MONTHS[m[2]], m[1])),
]
# Tarihten SONRA gelen ifade (en güvenilir ipucu): "... tarihinden itibaren", "... tarihine kadar"
_START_AFTER = re.compile(r"^\W{0,3}(tarihi(nden|nde)?\s+)?(itibaren|başla|yürürlüğe)")
_END_AFTER = re.compile(r"^\W{0,3}(tarihi(ne|nde)?\s+)?(kadar|sona er|son bul|bit)")
# Tarihten ÖNCE gelen ifade: "başlangıç tarihi: ...", "bitiş tarihi ..."
_START_BEFORE = re.compile(r"(başlangı[çc]ı?|başlama|yürürlük)( tarihi)?\W*$")
_END_BEFORE = re.compile(r"(bitişi?|sona erme|son bulma|bitimi?)( tarihi)?\W*$")

_DUR_NUM = r"(?P<num>\d{1,2}|yirmi dört|on sekiz|on iki|bir|iki|üç|dört|beş|altı|yedi|sekiz|dokuz|on)"
_DUR_UNIT = r"\s*(?:\(\s*[a-zçğıöşü ]+\s*\)\s*)?(?P<unit>yıl|sene|ay)(?:lık|dır|dir|dur|lıktır)?\b"
# Yalnızca sözleşmenin kendi süresini anlatan cümleler: "kira süresi 1 yıl", "1 yıllık kira sözleşmesi"
_DURATION = [
    re.compile(r"(kira|sözleşme(nin)?|abonelik|taahhüt|kiralama|hizmet)\s+(süresi|müddeti)[^.;]{0,30}?(?<![\wçğıöşü])"
               + _DUR_NUM + _DUR_UNIT),
    # "1 yıllık kira sözleşmesi", "12 ay süreli abonelik" (ama "bir aylık kira karşılığı" süre değildir)
    re.compile(r"(?<![\wçğıöşü])" + _DUR_NUM + _DUR_UNIT
               + r"\s+(süreli(dir)?\b|((kira|abonelik|hizmet)\s+)?sözleşme)"),
]
_NOT_DURATION = re.compile(r"deneme|bildirim|ihbar|önceden|içinde|uzar")


def _valid(year, month, day):
    try:
        y, m, d = int(year), int(month), int(day)
        if not 1900 <= y <= 2100:  # 9999 gibi uç yıllar hesaplamayı taşırır
            return None
        return date(y, m, d)
    except (TypeError, ValueError):
        return None


def _find_dates(low: str):
    found = []
    for rx, parts in _DATE_PATTERNS:
        for m in rx.finditer(low):
            d = _valid(*parts(m))
            if d:
                found.append((m.start(), m.end(), d))
    return sorted(found)


def _add_months(d: date, months: int) -> date:
    """d tarihine ay ekler; hedef ayda o gün yoksa ayın son günü döner (31 Ocak + 1 ay = 28/29 Şubat)."""
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    for day in (d.day, 30, 29, 28):
        try:
            return date(year, month, day)
        except ValueError:
            continue
    return date(year, month, 28)


def _end_from_duration(start: date, months: int) -> date:
    """Başlangıç + süre: aynı rakamlı günün bir gün öncesi; ay sonuna kırpıldıysa o günün kendisi."""
    target = _add_months(start, months)
    return target if target.day != start.day else target - timedelta(days=1)


def _duration_months(low: str):
    for rx in _DURATION:
        for m in rx.finditer(low):
            sentence_start = max(low.rfind(".", 0, m.start()), low.rfind(";", 0, m.start())) + 1
            if _NOT_DURATION.search(low[sentence_start:m.end()]):
                continue
            num, unit = m.group("num"), m.group("unit")
            n = parse_tr_number(num)
            if n:
                return n * 12 if unit in ("yıl", "sene") else n, f"{num} {unit}"
    return None, None


def extract_dates(text: str, contract_type: str, today: date | None = None) -> list:
    """Sözleşmedeki tarihleri ve süreyi bulup kritik hatırlatma tarihlerini hesaplar."""
    low = tr_lower(text)
    today = today or date.today()
    items, start, end = [], None, None

    for s_pos, e_pos, d in _find_dates(low):
        after = low[e_pos:e_pos + 40]
        before = low[max(0, s_pos - 70):s_pos]
        if _START_AFTER.search(after) or (not _END_AFTER.search(after) and _START_BEFORE.search(before)):
            start = start or d
            kind = "Başlangıç tarihi"
        elif _END_AFTER.search(after) or _END_BEFORE.search(before):
            end = end or d
            kind = "Bitiş tarihi"
        else:
            kind = "Sözleşmede geçen tarih"
        items.append({"aciklama": kind, "tarih": d.isoformat(), "kaynak": "metin"})

    duration_months, duration_text = _duration_months(low)
    if duration_months:
        items.append({"aciklama": f"Sözleşme süresi: {duration_text}", "tarih": None, "kaynak": "metin"})

    if start and not end and duration_months:
        end = _end_from_duration(start, int(duration_months))
        items.append({"aciklama": "Hesaplanan bitiş tarihi", "tarih": end.isoformat(), "kaynak": "hesap"})

    if end and contract_type == "kira":
        notice = end - timedelta(days=15)
        note = ""
        # Konut kirası her yıl kendiliğinden uzar (TBK m. 347): geçmiş tarihi bir sonraki döneme taşı.
        while notice < today and notice.year < 2100:
            end = _add_months(end, 12)
            notice = end - timedelta(days=15)
            note = " Sözleşme kendiliğinden uzadığı için bir sonraki dönemin tarihi gösteriliyor."
        items.append({
            "aciklama": "Kiracı için son bildirim günü: çıkmak istiyorsanız bu tarihe kadar yazılı bildirim yapın, "
                        "aksi hâlde sözleşme 1 yıl uzar (TBK m. 347)." + note,
            "tarih": notice.isoformat(), "kaynak": "hesap", "hatirlatma": True,
        })
    elif end and contract_type == "hizmet":
        notice = end - timedelta(days=30)
        if notice >= today:
            items.append({
                "aciklama": "Yenileme öncesi kontrol: otomatik yenilemeyi istemiyorsanız iptal talebini bu tarih civarında iletin.",
                "tarih": notice.isoformat(), "kaynak": "hesap", "hatirlatma": True,
            })
    # aynı tarih+açıklama tekrarlarını kaldır
    seen, unique = set(), []
    for it in items:
        key = (it["aciklama"], it["tarih"])
        if key not in seen:
            seen.add(key)
            unique.append(it)
    return unique


_QUESTIONS = {
    "Depozito": "Depozito hangi hesaba yatırılacak ve çıkışta kaç gün içinde iade edilecek?",
    "Kira artışı": "Kira artışı nasıl hesaplanacak? TÜFE 12 aylık ortalamasını geçmeyeceğini yazılı teyit edebilir misiniz?",
    "Bakım ve onarım": "Kombi, tesisat veya çatı gibi büyük arızalarda masrafı kim karşılayacak?",
    "Erken çıkış": "Sözleşme bitmeden çıkmam gerekirse kaç gün önce haber vermem yeterli olur?",
    "Çıkış masrafı": "Evin mevcut durumunu fotoğraflı bir teslim tutanağıyla kayda geçirebilir miyiz?",
    "Ek ödeme": "Aidat dışında ödemem beklenen başka bir gider var mı? Hepsini yazılı olarak sayabilir misiniz?",
    "Tek taraflı değişiklik": "Fiyat değişikliği olursa ne kadar önceden haber verilecek ve cezasız çıkabilecek miyim?",
    "Taahhüt": "Erken iptal edersem ödeyeceğim tutarı ay ay gösteren bir tablo verebilir misiniz?",
    "Fesih": "Sözleşmeyi hangi kanaldan (e-posta, uygulama, telefon) iptal edebilirim?",
    "Kişisel veri": "Verilerim hangi şirketlerle paylaşılacak? Pazarlama iznini vermemem mümkün mü?",
    "Kefalet": "Kefilin sorumlu olacağı azami tutar ne olacak?",
    "Tahliye": "Tahliye taahhüdü imzalamadan sözleşmeyi yapabilir miyiz?",
    "Fazla mesai": "Fazla mesai nasıl ödenecek? Yüzde elli zamlı mı, serbest zaman olarak mı?",
    "Rekabet yasağı": "Rekabet yasağının süresi, şehri ve kapsadığı işler tam olarak ne? Bu süre için bir ödeme yapılacak mı?",
    "Eğitim gideri": "Eğitim masrafının tutarı ne kadar ve çalıştığım süreye göre azalıyor mu?",
    "Ücret kesintisi": "Maaştan hangi durumlarda ve en fazla ne kadar kesinti yapılabilir?",
    "Yıllık izin": "Yıllık izin hakkım kaç gün ve nasıl kullanacağım?",
    "Görev ve yer değişikliği": "Başka bir şehre veya göreve gönderilirsem ne kadar önceden haber verilecek, masrafları kim karşılayacak?",
    "Cezai şart": "Bu ceza karşılıklı mı? İşveren sözleşmeyi bozarsa o da aynı tutarı öder mi?",
    "Deneme süresi": "Deneme süresi tam olarak kaç ay? İki ayı aşan kısmı sözleşmeden çıkarabilir miyiz?",
}


def suggested_questions(findings: list, limit: int = 5) -> list:
    out = []
    for f in findings:
        q = _QUESTIONS.get(f.get("kategori"))
        if q and q not in out:
            out.append(q)
        if len(out) >= limit:
            break
    return out


# Ev sahibi, işveren ya da hizmet veren firmaya hitap eden bir metinde geçmemesi gereken, karşı tarafın
# (kiracı, çalışan, müşteri) ağzından ifadeler. Kendi kurallarımız testlerle, yapay zekânın cevabı ise
# çalışırken bununla denetlenir.
_WEAK_VOICE = re.compile(
    r"\b(sizden\s+[^.]{0,40}isten\w*|ödemeniz|ödeyeceğiniz|öderseniz|ödemezseniz|maaşınız\w*|deneme süreniz|"
    r"depozitonuzu geri|aboneliğiniz\w*|iptal edeceğiniz|çalışmanız|çalışamayacağınız|çıkarsanız|ayrılırsanız|"
    r"sizi bağlamayabilir|imzalamayın)\b",
    re.IGNORECASE,
)


def role_voice_problems(report: dict) -> list:
    """Güçlü taraf raporunda karşı tarafın ağzından yazılmış cümleleri bulur: [(alan, ifade, metin)]."""
    if report.get("rol") in WEAK_ROLES:
        return []
    texts = [("genel_ozet", report.get("genel_ozet") or "")]
    for f in report.get("bulgular") or []:
        texts += [(f"{f.get('baslik')} / {k}", f.get(k) or "") for k in ("baslik", "sade", "neden", "oneri")]
    texts += [(f"eksik: {m.get('baslik')}", f"{m.get('baslik', '')} {m.get('aciklama', '')}")
              for m in report.get("eksik_maddeler") or []]
    texts += [("soru", q) for q in report.get("sorulacak_sorular") or []]
    return [(field, m.group(0), text) for field, text in texts for m in _WEAK_VOICE.finditer(text)]
