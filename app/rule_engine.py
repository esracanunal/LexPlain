"""Kural tabanlı analiz motoru.

İki görevi var:
1. API anahtarı yokken uygulamanın tek başına çalışmasını sağlamak (çevrimdışı mod).
2. Yapay zekâ modunda güvenlik ağı olmak: yapay zekânın kaçırdığı bilinen riskli kalıpları eklemek.
"""
import re

from . import knowledge
from .textutil import fold_tr
from .report import (
    CONTRACT_TYPES, ROLES, WEAK_ROLES, count_by_risk, extract_dates, risk_label,
    risk_score, sort_findings, suggested_questions,
)
from .splitter import Clause
from .textutil import WORD_NUMBER_PATTERN, format_tr_number, parse_tl_amount, parse_tr_number, tr_lower

_SENT_BOUNDARY = re.compile(r"[.;:!?\n]")
# Güçlü taraf için karşı tarafın adı (yalın, -den hâli)
COUNTERPARTY = {
    "kiraya_veren": ("kiracı", "kiracıdan"),
    "isveren": ("çalışan", "çalışandan"),
    "firma": ("müşteri", "müşteriden"),
}
# Koddaki özel kontrollerin konu ifadeleri (rules.json'daki kuralların "anahtar" alanının karşılığı)
CUSTOM_TOPICS = {
    "depozito_fazla": r"üç ay|3 ay|yasal sınır|sınırın|aşamaz|aşıyor|fazla|yüksek",
    "kira_artis_yuzde": r"artış|artır|tüfe|zam|yüzde|%",
    "deneme_suresi_uzun": r"deneme",
    "rekabet_suresi_uzun": r"rekabet|rakip",
    "haftalik_saat": r"saat|mesai|çalışma süresi",
}
# Sayı tek başına bir kelime olmalı: "son" içindeki "on", "1,5" içindeki "5" sayı sayılmaz.
_NUM = r"(?<![\wçğıöşü,])(\d+(?:,\d+)?|" + WORD_NUMBER_PATTERN + r")(?![\wçğıöşü]|,\d)"
_DEPOSIT_MONTHS = [
    re.compile(r"(depozito|güvence bedeli|teminat)[^.;]{0,90}?" + _NUM
               + r"\s*(?:\(\s*[\wçğıöşü]+\s*\)\s*)?ay(?:lık)? kira"),
    re.compile(_NUM + r"\s*(?:\(\s*[\wçğıöşü]+\s*\)\s*)?ay(?:lık)? kira[^.;]{0,40}?(depozito|güvence|teminat)"),
]
# "depozito alınmaz" gibi depozito olmadığını söyleyen ifadeler
_NO_DEPOSIT = re.compile(r"(depozito|güvence bedeli|teminat)[^.;]{0,20}(alınmaz|alınmayacak|istenmez|istenmeyecek|yoktur|bulunmamaktadır)")
_TL = r"(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?)\s*(?:tl|₺|türk lirası)"
_RENT_AMOUNT = re.compile(r"aylık kira(?: bedeli)?(?: tutarı)?\s*:?\s*" + _TL)
_DEPOSIT_AMOUNT = re.compile(r"(depozito|güvence bedeli|teminat)[^;]{0,60}?" + _TL)
_LATE_FEE = re.compile(r"gecikme|geç öde|temerrüt|faiz")
_PERCENT_INCREASE = re.compile(r"(%\s?\d+|yüzde\s?\d+)[^.;]{0,60}(artış|artırıl|\bzam\b|zamm)|(artış|artırıl|\bzam\b|zamm)[^.;]{0,60}(%\s?\d+|yüzde\s?\d+)")


def _sentence_around(text: str, pos: int, max_len: int = 260):
    """pos konumundaki karakteri içeren cümleyi ve metindeki (başlangıç, bitiş) konumunu döndürür.

    Dönen konum, gösterilen alıntının metinde birebir karşılığıdır; böylece arayüz yalnızca
    doğru bölümü işaretleyebilir.
    """
    left = max((m.end() for m in _SENT_BOUNDARY.finditer(text, 0, pos) if _is_sentence_end(text, m)), default=0)
    m = next((x for x in _SENT_BOUNDARY.finditer(text, pos) if _is_sentence_end(text, x)), None)
    right = m.end() if m else len(text)
    # baştaki/sondaki boşlukları konumu bozmadan kırp
    while left < right and text[left].isspace():
        left += 1
    while right > left and text[right - 1].isspace():
        right -= 1
    if right - left > max_len:
        left = max(left, pos - max_len // 2)
        right = min(right, left + max_len)
        # kelime ortasından başlama/bitme
        while left > 0 and not text[left - 1].isspace() and left < pos:
            left += 1
        while right < len(text) and not text[right].isspace() and right > pos:
            right -= 1
    return text[left:right], left, right


_SENTENCE_SPLIT = re.compile(r"[.;!?](?=\s|$)|\n\s*\n")
# Nokta her zaman cümle sonu değildir: "2. ayın", "vb. tüm", "m. 344", "No. 5"
_ABBREVIATIONS = {"vb", "vs", "m", "md", "mad", "no", "örn", "bkz", "sn", "dr", "av", "tic", "ltd", "şti", "a.ş", "sok", "cad", "mah", "apt"}


def _is_sentence_end(text: str, m) -> bool:
    if m.group(0) != ".":
        return True
    before = re.search(r"([\wçğıöşüÇĞİÖŞÜ.]+)$", text[:m.start()])
    word = before.group(1).lower().strip(".") if before else ""
    if word.isdigit() and len(word) <= 2:  # sıra sayısı: "2. ay"
        nxt = re.match(r"\s*(\S)", text[m.end():])
        return bool(nxt and nxt.group(1).isupper())
    if word in _ABBREVIATIONS:
        return False
    nxt = re.match(r"\s*(\S)", text[m.end():])
    # Küçük harfle devam ediyorsa cümle bitmemiştir (orijinal metinde büyük/küçük harf bilgisi kullanılır)
    return not (nxt and nxt.group(1).isalpha() and nxt.group(1).islower())


def _sentence_spans(text: str):
    """Metni cümlelere böler; (başlangıç, bitiş) konumlarını döndürür.

    Büyük/küçük harf ayrımı gerektiği için orijinal metin verilmelidir (tr_lower uzunluğu korur,
    bu yüzden konumlar küçük harfli metinde de geçerlidir).
    """
    spans, start = [], 0
    for m in _SENTENCE_SPLIT.finditer(text):
        if not _is_sentence_end(text, m):
            continue
        spans.append((start, m.end()))
        start = m.end()
    if start < len(text):
        spans.append((start, len(text)))
    return spans


def _match_rule(rule, low: str, original: str | None = None):
    """Kuralın bir desen grubundaki TÜM ifadeler AYNI cümlede geçiyorsa o cümledeki konumu döndürür.

    Ayrı cümlelerdeki kelimeleri birleştirmek (ör. elektrik faturası cezası + kira) yanlış alarma
    yol açtığı için eşleşme cümle düzeyinde aranır. "haric" ifadesi cümlede geçiyorsa (ör. maddenin
    aslında kullanıcı lehine olduğu "kiracı sorumlu değildir") kural uygulanmaz.
    """
    for s_start, s_end in _sentence_spans(original if original is not None else low):
        sentence = low[s_start:s_end]
        if rule.get("_haric") and rule["_haric"].search(sentence):
            continue
        for group in rule["_groups"]:
            first = None
            for rx in group:
                m = rx.search(sentence)
                if not m:
                    break
                first = m.start() if first is None else first
            else:
                return s_start + first
    return None


def _finding(rule_like: dict, clause: Clause, pos: int, role: str) -> dict:
    ref = knowledge.get_ref(rule_like.get("ref"))
    extra_refs = [r for r in (knowledge.get_ref(x) for x in rule_like.get("ek_refler") or []) if r]
    f = {
        "id": f"{rule_like['id']}-{clause.id}",
        "madde_id": clause.id,
        "madde_baslik": clause.title,
        "risk": rule_like["risk"],
        "kategori": rule_like["kategori"],
        "baslik": rule_like["baslik"],
        "alinti": "",
        "alinti_konum": None,
        "sade": rule_like["sade"],
        "neden": rule_like["neden"],
        "oneri": rule_like["oneri"],
        "alternatif": rule_like.get("alternatif"),
        "yasal_dayanak": ref,
        # Bulgunun dayandığı diğer kanun maddeleri (ör. kefalette TBK 583'e ek olarak 603 ve 598)
        "ek_dayanaklar": extra_refs,
        "gecerlilik": rule_like.get("gecerlilik", "belirsiz"),
        "kaynak": "kural",
        "_pos": clause.start + pos,
        # Bulgunun konusunu tanıyan ifade; yapay zekâ bulgularıyla birleştirirken tekrarı önler.
        "_anahtar": rule_like.get("anahtar") or CUSTOM_TOPICS.get(rule_like["id"]),
    }
    quote, q_start, q_end = _sentence_around(clause.text, pos)
    f["alinti"] = quote
    f["alinti_konum"] = {"start": clause.start + q_start, "end": clause.start + q_end}
    if role not in WEAK_ROLES:
        # Güçlü taraf (ev sahibi / firma / işveren) için: kanuna aykırı madde koruma sağlamaz.
        # Kuralların metni karşı tarafın gözünden yazıldığı için ("Sizden ... isteniyor") güçlü taraf
        # için maddenin konusunu söyleyen ayrı başlık ve açıklama kullanılır ("guclu" alanı).
        # Kanun özeti burada tekrarlanmaz; bulgunun "Hukuki dayanak" bölümünde zaten gösterilir.
        # Yüksek risk ortaya iner; düşük risk yükseltilmez.
        strong = rule_like.get("guclu") or {}
        other, other_from = COUNTERPARTY.get(role, ("karşı taraf", "karşı taraftan"))
        f["risk"] = "orta" if f["risk"] == "yuksek" else f["risk"]
        f["baslik"] = strong.get("baslik") or rule_like["baslik"]
        f["sade"] = strong.get("sade") or f["sade"]
        if rule_like["kategori"] == "Kefalet" and f["gecerlilik"] == "gecersiz_olabilir":
            f["neden"] = ("Kefalet kanundaki şekil şartlarını taşımıyorsa geçersiz olur. Bu durumda bir uyuşmazlıkta "
                          "kefile başvuramayabilirsiniz; bu risk en çok sizi etkiler.")
            f["oneri"] = "Kefilin azami tutarı, tarihi ve müteselsil kefil olduğunu kendi el yazısıyla yazmasını sağlayın."
        elif f["gecerlilik"] == "gecersiz_olabilir":
            f["neden"] = (f"Bu madde lehinize görünse de kanunun {other} için koyduğu sınırı aşıyor olabilir. "
                          f"Bir uyuşmazlıkta mahkeme maddeyi geçersiz sayarsa ona dayanarak {other_from} "
                          "bir şey isteyemezsiniz.")
            f["oneri"] = "Bu maddeye güvenmeyin; yasal sınırlar içinde kalacak biçimde yeniden yazın."
        else:
            f["neden"] = ("Bu madde yasal sınırlara yakın ya da açık olmayan biçimde yazılmış. Bir uyuşmazlıkta "
                          "mahkeme maddeyi sizin beklediğiniz gibi yorumlamayabilir.")
            f["oneri"] = "Maddeyi açık ve yasal sınırlar içinde kalacak biçimde yeniden yazın."
        # Kurala özel, bu rolün ağzından yazılmış açıklama varsa genel cümlenin yerine o kullanılır.
        if strong.get("neden"):
            f["neden"] = strong["neden"]
    # Riskin asıl sahibi role göre değişebilir (ör. geçersiz kefalet kiracıdan çok ev sahibini etkiler).
    role_risk = (rule_like.get("rol_risk") or {}).get(role)
    if role_risk in ("yuksek", "orta", "dusuk"):
        f["risk"] = role_risk
    return f


_PAREN = r"\s*(?:\(\s*[\wçğıöşü]+\s*\)\s*)?"
# Sayı, anahtar kelimeden önce de sonra da gelebilir ("4 aylık deneme süresi" / "deneme süresi 4 aydır")
_PROBATION = [
    re.compile(r"deneme (?:süresi|kaydı|dönemi)[^.;]{0,60}?" + _NUM + _PAREN + r"(ay|hafta|gün)"),
    re.compile(_NUM + _PAREN + r"(ay|hafta|gün)\w*[^.;]{0,25}?deneme"),
]
_UNIT_MONTHS = {"ay": 1, "hafta": 1 / 4.3, "gün": 1 / 30}
_NONCOMPETE_YEARS = [
    re.compile(r"(?:rekabet|rakip)[^.;]{0,120}?" + _NUM + _PAREN + r"(yıl|sene)"),
    re.compile(_NUM + _PAREN + r"(yıl|sene)\w*[^.;]{0,140}?(?:rekabet|rakip)"),
]
_WEEKLY_HOURS = re.compile(r"haftalık[^.;]{0,30}?(\d{2})\s*saat|haftada[^.;]{0,20}?(\d{2})\s*saat")
# "Haftada 6 gün, günde 11 saat" gibi gün × saat yazımı
_DAYS_PER_WEEK = re.compile(r"haftada[^.;]{0,15}?" + _NUM + r"\s*gün")
_HOURS_PER_DAY = re.compile(r"(?:günde|günlük)[^.;]{0,15}?" + _NUM + r"\s*saat")


def _first_number(m):
    return next((parse_tr_number(g) for g in m.groups() if g and parse_tr_number(g) is not None), None)


def _employment_checks(clause: Clause, low: str, role: str) -> list:
    out = []
    m = next((x for x in (rx.search(low) for rx in _PROBATION) if x), None)
    if m:
        n = _first_number(m)
        unit = m.group(m.lastindex)
        months = (n or 0) * _UNIT_MONTHS[unit]
        if n and months > 2:
            shown = f"{format_tr_number(n)} {unit}"
            out.append(_finding({
                "id": "deneme_suresi_uzun", "risk": "yuksek", "kategori": "Deneme süresi",
                "baslik": f"Deneme süresi yasal sınırın üstünde ({shown})",
                "sade": f"Deneme süreniz {shown} olarak yazılmış. Bu sürede işveren sizi tazminatsız ve haber vermeden çıkarabilir.",
                "guclu": {"sade": f"Çalışanın deneme süresi {shown} olarak yazılmış."},
                "neden": "Deneme süresi en çok iki ay olabilir (yalnızca toplu iş sözleşmesiyle dört aya kadar). Fazlası geçersizdir; iki ay dolunca deneme süresi biter.",
                "oneri": "Deneme süresinin en fazla 2 ay olarak düzeltilmesini isteyin.",
                "alternatif": "İş sözleşmesinde 2 (iki) aylık deneme süresi uygulanır.",
                "ref": "IK_15", "gecerlilik": "gecersiz_olabilir",
            }, clause, m.start(), role))
    m = next((x for x in (rx.search(low) for rx in _NONCOMPETE_YEARS) if x), None)
    if m:
        n = _first_number(m)
        if n and n > 2:
            out.append(_finding({
                "id": "rekabet_suresi_uzun", "risk": "yuksek", "kategori": "Rekabet yasağı",
                "baslik": f"Rekabet yasağı {format_tr_number(n)} yıl: kural olarak sınır 2 yıl",
                "sade": f"İşten ayrıldıktan sonra {format_tr_number(n)} yıl boyunca rakip işlerde çalışamayacağınız yazıyor.",
                "guclu": {"sade": f"Çalışanın ayrıldıktan sonra {format_tr_number(n)} yıl boyunca rakip işlerde çalışamayacağı yazılmış."},
                "neden": "Rekabet yasağının süresi özel durumlar dışında iki yılı aşamaz; hâkim aşırı yasağı daraltabilir.",
                "oneri": "Süreyi en fazla 1-2 yıla indirin; şehir ve iş alanını da sınırlayın.",
                "alternatif": None, "ref": "TBK_445", "gecerlilik": "gecersiz_olabilir",
            }, clause, m.start(), role))
    days, hours = _DAYS_PER_WEEK.search(low), _HOURS_PER_DAY.search(low)
    if days and hours:
        m = days
        n = (parse_tr_number(days.group(1)) or 0) * (parse_tr_number(hours.group(1)) or 0)
    else:
        m = _WEEKLY_HOURS.search(low)
        n = _first_number(m) if m else None
    if m:
        n = int(n) if n else n
        if n and n > 45:
            out.append(_finding({
                "id": "haftalik_saat", "risk": "orta", "kategori": "Fazla mesai",
                "baslik": f"Haftalık {n} saat çalışma: sınır 45 saat",
                "sade": f"Haftada {n} saat çalışmanız bekleniyor.",
                "guclu": {"sade": f"Çalışandan haftada {n} saat çalışması bekleniyor."},
                "neden": "Haftalık çalışma süresi en çok 45 saattir; aşan her saat fazla çalışmadır ve en az yüzde elli zamlı ödenmelidir.",
                "oneri": "Fazla saatlerin fazla mesai olarak ayrıca ödeneceğini yazdırın.",
                "alternatif": None, "ref": "IK_41", "gecerlilik": "belirsiz",
            }, clause, m.start(), role))
    return out


def _deposit_months(low: str, rent):
    """Depozitonun kaç aylık kiraya denk geldiğini döndürür: (ay, eşleşme) ya da (None, None)."""
    if _NO_DEPOSIT.search(low):
        return None, None
    for rx in _DEPOSIT_MONTHS:
        m = rx.search(low)
        if not m or "peşin" in m.group(0):
            continue
        months = next((parse_tr_number(g) for g in m.groups() if parse_tr_number(g or "") is not None), None)
        if months:
            return months, m
    m = _DEPOSIT_AMOUNT.search(low)
    if m and rent:
        amount = parse_tl_amount(m.group(2))
        if amount:
            return round(amount / rent, 1), m
    return None, None


def find_rent(low_full: str):
    """Sözleşmedeki aylık kira tutarı (TL) ya da None."""
    m = _RENT_AMOUNT.search(low_full)
    return parse_tl_amount(m.group(1)) if m else None


def _custom_checks(contract_type: str, clause: Clause, low: str, role: str, rent=None) -> list:
    out = []
    if contract_type == "is":
        return _employment_checks(clause, low, role)
    if contract_type != "kira":
        return out
    months, m = _deposit_months(low, rent)
    if m:
        if months > 3:
            months = format_tr_number(months)
            out.append(_finding({
                "id": "depozito_fazla", "risk": "yuksek", "kategori": "Depozito",
                "baslik": f"Depozito yasal sınırın üstünde ({months} aylık kira)",
                "sade": f"Sizden {months} aylık kira tutarında depozito isteniyor.",
                "guclu": {"sade": f"Kiracıdan {months} aylık kira tutarında depozito isteniyor."},
                "neden": "Konut kiralarında güvence bedeli üç aylık kira bedelini aşamaz; aşan kısım için talep geçersizdir.",
                "oneri": "Depozitoyu en fazla 3 aylık kiraya düşürün ve vadeli banka hesabına yatırılmasını isteyin.",
                "alternatif": "Kiracı, üç aylık kira bedelini aşmamak üzere ……… TL güvence bedelini, kiracı adına açılacak vadeli tasarruf hesabına yatırır.",
                "ref": "TBK_342", "gecerlilik": "gecersiz_olabilir",
            }, clause, m.start(), role))
    m = _PERCENT_INCREASE.search(low)
    if m and "tüfe" not in low and "üfe" not in low and not _LATE_FEE.search(m.group(0)):
        out.append(_finding({
            "id": "kira_artis_yuzde", "risk": "orta", "kategori": "Kira artışı",
            "baslik": "Sabit yüzdeyle kira artışı",
            "sade": "Kiranın her yıl sabit bir yüzdeyle artırılacağı yazıyor.",
            "neden": "Konutta yenilenen dönem artışı, son 12 aylık TÜFE ortalamasını geçemez. Yazılan oran bu sınırı aşarsa aşan kısım geçersiz olur.",
            "oneri": "Oranı TÜFE ile sınırlayın: 'yazılı oran ile TÜFE 12 aylık ortalamasından düşük olanı'. Kira hesaplayıcıyla kontrol edin.",
            "alternatif": "Yenilenen kira dönemlerinde kira bedeli, %… oranını ve bir önceki kira yılının TÜFE on iki aylık ortalamalara göre değişim oranını geçmemek üzere artırılır.",
            "ref": "TBK_344", "gecerlilik": "belirsiz",
        }, clause, m.start(), role))
    return out


_STRONG_PARTY_MISSING = {
    "kiraya_veren": [
        ("depozito|güvence bedeli|teminat", "Güvence bedeli (depozito) alınmamış",
         "Sözleşmede depozito yok. Kanun 3 aylık kiraya kadar güvence bedeli almanıza izin veriyor."),
        ("kefil", "Kefil bulunmuyor",
         "Kira ödenmezse başvurabileceğiniz bir kefil yok. Kefalet için kefilin azami tutarı el yazısıyla yazması gerekir."),
        ("teslim tutana|demirbaş|teslim belgesi|mevcut durum", "Teslim tutanağı ve demirbaş listesi yok",
         "Evin teslim anındaki durumu yazılı değil. Çıkışta hasar konusunda anlaşmazlık olursa bunu ispat etmeniz zorlaşır."),
    ],
    "firma": [
        ("kişisel veri|kvkk|aydınlatma", "KVKK aydınlatma metni yok",
         "Müşteri verilerini işliyorsanız aydınlatma metni ve gerekiyorsa ayrı açık rıza almalısınız."),
    ],
    "isveren": [
        ("gizli|\\bsır(lar)?(ı|ın|ları|larını)?\\b", "Gizlilik maddesi yok",
         "Çalışanın ticari sırları ve müşteri bilgilerini koruma yükümlülüğü yazılmamış."),
        ("kişisel veri|kvkk|aydınlatma", "KVKK aydınlatma metni yok",
         "Çalışan verilerini işlediğiniz için aydınlatma metni vermeniz gerekir."),
    ],
}


def _missing(contract_type: str, low_full: str, role: str) -> list:
    out = []
    if role in WEAK_ROLES:
        for c in knowledge.missing_checks():
            if contract_type not in c["turler"]:
                continue
            if c["_kosul"] and not c["_kosul"].search(low_full):
                continue
            if c["id"] == "eksik_depozito_iade":
                # depozito geçiyor ama 'iade' kelimesi depozito ile aynı bağlamda yoksa
                hits = [m.start() for m in c["_kosul"].finditer(low_full)]
                if any(c["_aranan"].search(low_full[max(0, h - 200): h + 250]) for h in hits):
                    continue
            elif c["_aranan"].search(low_full):
                continue
            out.append({"baslik": c["baslik"], "aciklama": c["aciklama"]})
    for pattern, title, desc in _STRONG_PARTY_MISSING.get(role, []):
        if not re.search(fold_tr(pattern), low_full):
            out.append({"baslik": title, "aciklama": desc})
    # Kefil varsa ama eşinin yazılı rızasından söz edilmiyorsa (TBK m. 584): kefalet geçersiz olabilir.
    if role == "kiraya_veren" and re.search(fold_tr(r"kefil|garantör"), low_full) \
            and not re.search(fold_tr(r"\beş(i|inin)? (yazılı )?(rıza|onay|muvafakat)|\beş rızası"), low_full):
        out.append({"baslik": "Kefilin eşinin yazılı rızası yok",
                     "aciklama": "Kefil evliyse, eşinin sözleşmeden önce ya da imza sırasında verdiği yazılı rıza "
                                 "olmadan kefalet kural olarak geçersizdir (TBK m. 584). Kefil evliyse eşinin rızasını yazılı alın."})
    return out


_REPAIR_TO_TENANT = {"tum_tamirat_kiraci", "olagan_onarim_kiraci"}
# "Kiralayan da gerekli onarımları ... yaptıracaktır" gibi, onarımı ev sahibine veren ifade
_LANDLORD_REPAIRS = re.compile(fold_tr(
    r"(kiraya veren|kiralayan|ev sahibi|mal sahibi)\w*[^.;]{0,40}(onarım|tamir)\w*[^.;]{0,120}"
    r"(yapar|yaptırır|yapacak|yaptıracak|karşılar|karşılayacak|ait)"))


def _note_repair_conflict(findings: list, clauses: list) -> None:
    """Onarımı kiracıya yükleyen madde ile ev sahibine veren madde aynı sözleşmede varsa bulguya not ekler.

    Matbu sözleşmelerde genel koşullar ile özel koşullar sık sık çelişir. Çelişki kiracının lehine
    yorumlanabileceği için bunu ayrı bir risk olarak değil, ilgili bulgunun açıklaması olarak gösteririz.
    """
    targets = [f for f in findings if f["id"].rsplit("-", 1)[0] in _REPAIR_TO_TENANT]
    if not targets:
        return
    other = next((c for c in clauses if not c.preamble
                  and _LANDLORD_REPAIRS.search(fold_tr(tr_lower(c.text)))
                  and all(c.id != f["madde_id"] for f in targets)), None)
    if not other:
        return
    title = other.title if len(other.title) <= 70 else other.title[:67].rstrip() + "…"
    note = (f"Ayrıca sözleşmenin başka bir maddesi (“{title}”) onarımları ev sahibine veriyor. "
            "Önceden hazırlanmış metinlerde birbiriyle çelişen maddeler, metni hazırlayan aleyhine yorumlanır "
            "(TBK m. 20–25).")
    ref = knowledge.get_ref("TBK_20_25")
    for f in targets:
        f["neden"] = f"{f['neden']} {note}"
        f["_not"] = note
        if ref and all(r["id"] != ref["id"] for r in f["ek_dayanaklar"]):
            f["ek_dayanaklar"].append(ref)


def analyze(text: str, clauses: list, contract_type: str, role: str) -> dict:
    findings = []
    fired_once = set()
    rent = find_rent(tr_lower(text)) if contract_type == "kira" else None
    for clause in clauses:
        if clause.preamble:
            continue  # başlık, taraf ve form alanları madde değildir
        low = tr_lower(clause.text)
        findings.extend(_custom_checks(contract_type, clause, low, role, rent))
        for rule in knowledge.rules():
            if contract_type not in rule["turler"]:
                continue
            # Güçlü taraf için yalnızca "kanuna aykırı olabilir" kuralları anlamlıdır
            # Güçlü tarafta yalnızca kanuna aykırı maddeler aranır; kuralda bu rol için ayrıca yazılmış
            # bir açıklama varsa (guclu.neden) madde o rol için de önemli demektir.
            if role not in WEAK_ROLES and rule.get("gecerlilik") != "gecersiz_olabilir" \
                    and not (rule.get("guclu") or {}).get("neden"):
                continue
            if rule.get("tek_sefer") and rule["id"] in fired_once:
                continue  # yaygın maddeler sözleşme başına bir kez gösterilir
            pos = _match_rule(rule, fold_tr(low), clause.text)
            if pos is not None:
                findings.append(_finding(rule, clause, pos, role))
                fired_once.add(rule["id"])
    # Aynı maddede daha temel/özel bir bulgu varsa diğeri gereksizdir (anahtar, değer varken atılır)
    superseded = {
        "rekabet_yasagi": "rekabet_suresi_uzun",
        "kira_doviz_artis": "kira_doviz",
        "olagan_onarim_kiraci": "tum_tamirat_kiraci",
        "cayma_bedeli": "cayma_kalan_donem",
        "ceza_kosulu_tuketici": "cayma_kalan_donem",
    }
    present = {(f["madde_id"], f["id"].split("-")[0]) for f in findings}
    findings = [f for f in findings
                if (f["madde_id"], superseded.get(f["id"].split("-")[0], "")) not in present]
    if contract_type == "kira":
        _note_repair_conflict(findings, clauses)
    findings = sort_findings(findings)

    low_full = fold_tr(tr_lower(text))
    missing = _missing(contract_type, low_full, role)
    score = risk_score(findings, missing)
    counts = count_by_risk(findings)
    return {
        "mod": "kural",
        "sozlesme_turu": contract_type,
        "sozlesme_turu_ad": CONTRACT_TYPES[contract_type],
        "rol": role,
        "rol_ad": ROLES[contract_type][role],
        "genel_ozet": _summary(contract_type, role, len(clauses), counts, missing, findings),
        "risk_puani": score,
        "risk_seviyesi": risk_label(score),
        "sayilar": counts,
        "bulgular": findings,
        "eksik_maddeler": missing,
        "onemli_tarihler": extract_dates(text, contract_type),
        "sorulacak_sorular": suggested_questions(findings) if role in WEAK_ROLES else [],
    }


def _summary(contract_type, role, n_clauses, counts, missing, findings) -> str:
    """Karar kartındaki kısa, sade özet. Sayılar arayüzde ayrıca gösterildiği için tekrar edilmez."""
    if not findings:
        return ("Kontrolde dikkat gerektiren bir ifade bulunamadı. İmzalamadan önce metni yine de "
                "dikkatle okuyun.")
    invalid = sum(1 for f in findings if f["gecerlilik"] == "gecersiz_olabilir")
    if role not in WEAK_ROLES:
        if invalid:
            return (f"{invalid} madde yasaya aykırı olabilir. Bir anlaşmazlıkta bu maddelere dayanamayabilirsiniz; "
                    "yasal sınırlar içinde yeniden yazmanız önerilir.")
        return (f"{len(findings)} madde yasal sınırlara yakın ya da belirsiz. Bir anlaşmazlıkta sorun çıkmaması için "
                "bu maddeleri gözden geçirmeniz önerilir.")
    top = findings[0]["baslik"].rstrip(".")
    parts = [f"En önemli sorun: {tr_lower(top[0]) + top[1:]}."]
    if invalid:
        parts.append(f"{invalid} madde yasaya aykırı olabilir; imzalasanız bile sizi bağlamayabilir.")
    if missing:
        parts.append(f"Ayrıca sizi koruyan {len(missing)} hüküm sözleşmede yok.")
    return " ".join(parts)
