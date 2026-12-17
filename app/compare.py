"""İki sözleşme taslağını karşılaştırır: hangi maddeler değişti, riskler azaldı mı arttı mı?

Kullanım: karşı taraftan düzeltilmiş taslak gelince, isteklerin karşılanıp karşılanmadığını görmek.
Karşılaştırma kural motoruyla yapılır (hızlı ve her seferinde aynı sonuç).
"""
import re
from difflib import SequenceMatcher

from . import analyzer
from .splitter import split_clauses
from .textutil import normalize_space

_RANK = {None: 0, "dusuk": 1, "orta": 2, "yuksek": 3}
_HEADING = re.compile(r"^\s*(?:madde\s*\d+(?:\.\d+)?|\d{1,2}(?:\.\d{1,2})?[.)\-])\s*[-–:.]?\s*", re.IGNORECASE)
# Benzerlik oranı yalnızca hangi eski maddenin hangi yeni maddeye karşılık geldiğini bulmak için kullanılır.
# "Değişti mi?" sorusu orana göre değil, metnin kendisine göre cevaplanır: uzun bir maddede yalnızca
# "25000" → "35000" değişse bile oran %98'in üstünde kalır ama madde değişmiştir.
MATCH_RATIO = 0.5   # bu benzerliğin altı aynı madde sayılmaz
PREAMBLE_TITLE = "Sözleşme bilgileri"
CLOSING_ID = "imza"
CLOSING_TITLE = "İmza bölümü"
# Son maddenin ardından gelen kapanış cümlesi ve imza alanları. Maddenin parçası sayılırsa iki taslağın son
# maddeleri, konuları farklı olsa bile imza bölümü aynı olduğu için birbiriyle eşleşir.
_CLOSING = re.compile(
    r"(?:(?<=[.!?…])|(?<=\n))\s*(?=(?:(?:İ[şs]\s?bu|Bu)\b[^.\n]{0,160}\bsözleşme[^.]{0,200}\bimzala"
    r"|\(İmza\)|Tarih\s*:|(?:Kiracı|Kiraya Veren|Kiralayan|İşçi|İşveren)\s*:))")
# privacy.mask_personal_data'nın metne yazdığı yer tutucular: [AD_SOYAD], [TC_KIMLIK], [E-POSTA] ...
_MASK_TOKEN = re.compile(r"\[(?:AD_SOYAD|ADRES|TC_KIMLIK|TELEFON|E-POSTA|IBAN)\]")
MSG_MASKED_CHANGE = ("Bu bölümde gizlenen bir kişisel bilgi (ör. ad-soyad, adres, IBAN, telefon) değişti; "
                     "gizlilik nedeniyle değerin kendisi gösterilmiyor.")


MSG_HIDDEN_NOT_COMPARED = (
    "Kişisel bilgiler gizlendiği için ad-soyad, adres, T.C. kimlik no, telefon, e-posta ve IBAN değişiklikleri "
    "burada gösterilemez. Bu bilgileri iki taslakta kendiniz karşılaştırın.")
MSG_INCOMPLETE = (
    "İlk taslaktaki maddelerin çoğu yeni metinde bulunamadı. Yeni taslağın tamamını yapıştırdığınızdan emin olun; "
    "eksik metinde olmayan maddeler silinmiş, riskleri de giderilmiş görünür.")


def _body(text: str) -> str:
    """Madde numarası olmadan, boşlukları sadeleştirilmiş metin (numara kayması fark sayılmasın)."""
    return re.sub(r"\s+", " ", _HEADING.sub("", text)).strip()


def _split_closing(clauses: list) -> list:
    """Son maddeye yapışık imza bölümünü ayrı bir parça yapar."""
    if not clauses or clauses[-1]["preamble"]:
        return clauses
    last = clauses[-1]
    m = _CLOSING.search(last["text"])
    if not m or not last["text"][:m.start()].strip():
        return clauses
    return clauses[:-1] + [
        {**last, "text": last["text"][:m.start()].rstrip()},
        {**last, "id": CLOSING_ID, "text": last["text"][m.end():], "start": last["start"] + m.end()},
    ]


def _move_closing_findings(report: dict, clauses: list) -> None:
    """İmza bölümündeki bulgular (ör. kefil satırı) son maddeye değil, imza bölümüne yazılır."""
    if not clauses or clauses[-1]["id"] != CLOSING_ID:
        return
    start = clauses[-1]["start"]
    for f in report["bulgular"]:
        if f.get("alinti_konum") and f["alinti_konum"]["end"] > start:
            f["madde_id"] = CLOSING_ID


def _number(text: str):
    m = re.match(r"\s*(?:madde\s*)?(\d+(?:\.\d+)?)", text, re.IGNORECASE)
    return m.group(1) if m else None


def _pair_rewritten(pairs: list, old_clauses: list, new_clauses: list) -> list:
    """Tamamen yeniden yazılan madde "silindi + eklendi" yerine tek bir değişiklik olarak gösterilir.

    Yalnızca numarası aynı olan ve iki taslakta da aynı maddeden sonra gelen çiftler birleştirilir.
    """
    new_of = {id(o): n for o, n, _ in pairs if o and n}
    free_new = {id(n) for o, n, _ in pairs if n and not o}
    extra = {}
    prev_new = -1
    for o in old_clauses:
        if id(o) in new_of:
            prev_new = next(k for k, n in enumerate(new_clauses) if n is new_of[id(o)])
            continue
        if prev_new + 1 < len(new_clauses):
            n = new_clauses[prev_new + 1]
            if id(n) in free_new and _number(o["text"]) and _number(o["text"]) == _number(n["text"]):
                extra[id(o)] = n
                free_new.discard(id(n))
                prev_new += 1
    taken = {id(n) for n in extra.values()}
    return [(o, extra.get(id(o)) if o and not n else n, ratio) for o, n, ratio in pairs
            if not (n and not o and id(n) in taken)]


def _worst(report: dict) -> dict:
    """madde_id -> (en yüksek risk, o bulgunun başlığı)"""
    out = {}
    for f in report["bulgular"]:
        current = out.get(f["madde_id"])
        if current is None or _RANK[f["risk"]] > _RANK[current[0]]:
            out[f["madde_id"]] = (f["risk"], f["baslik"])
    return out


def _findings(report: dict) -> dict:
    """madde_id -> {kural kimliği: başlık}. Karşılaştırma bulgu bazında yapılır: aynı maddedeki iki riskten
    biri giderildiğinde (ör. depozito 4 aydan 2 aya indi) en kötü risk değişmese de bu görünmeli."""
    out = {}
    for f in report["bulgular"]:
        out.setdefault(f["madde_id"], {})[f["id"].rsplit("-", 1)[0]] = f["baslik"]
    return out


def _match(old_clauses: list, new_clauses: list) -> list:
    """Maddeleri metin benzerliğine göre eşleştirir: [(eski|None, yeni|None, oran)]."""
    pairs, used = [], set()
    candidates = []
    # Benzerlik karakter yerine kelime dizileri üzerinden hesaplanır: madde başına birkaç düzine öğe olduğu için
    # çok daha hızlıdır ve "3 aylık" → "4 aylık" gibi tek kelimelik değişiklikleri de kaçırmaz.
    old_bodies = [_body(o["text"]).split() for o in old_clauses]
    new_bodies = [_body(n["text"]).split() for n in new_clauses]
    for j, nb in enumerate(new_bodies):
        # set_seq2 yeni madde için bir kez hazırlanır; real_quick_ratio ve quick_ratio, ratio'nun ucuz üst
        # sınırlarıdır. Eşiğin altında kalan çiftler pahalı hesaba girmez (çok maddeli metinlerde kare büyüme).
        matcher = SequenceMatcher(None, autojunk=False)
        matcher.set_seq2(nb)
        for i, ob in enumerate(old_bodies):
            matcher.set_seq1(ob)
            if matcher.real_quick_ratio() < MATCH_RATIO or matcher.quick_ratio() < MATCH_RATIO:
                continue
            ratio = matcher.ratio()
            if ratio >= MATCH_RATIO:
                candidates.append((ratio, i, j))
    matched_old = set()
    for ratio, i, j in sorted(candidates, reverse=True):
        if i in matched_old or j in used:
            continue
        matched_old.add(i)
        used.add(j)
        pairs.append((old_clauses[i], new_clauses[j], ratio))
    pairs += [(o, None, 0.0) for i, o in enumerate(old_clauses) if i not in matched_old]
    pairs += [(None, n, 0.0) for j, n in enumerate(new_clauses) if j not in used]
    # Yeni taslaktaki sıraya göre (silinenler eski konumlarına yakın)
    order = {id(n): k for k, n in enumerate(new_clauses)}
    old_order = {id(o): k for k, o in enumerate(old_clauses)}
    return sorted(pairs, key=lambda p: (order[id(p[1])] if p[1] else old_order[id(p[0])] - 0.5))


def word_diff(old: str, new: str) -> list:
    """Kelime düzeyinde fark: [{"tip": "ayni"|"eklendi"|"silindi", "metin": ...}]"""
    a, b = old.split(), new.split()
    out = []
    for op, i1, i2, j1, j2 in SequenceMatcher(None, a, b).get_opcodes():
        if op == "equal":
            out.append({"tip": "ayni", "metin": " ".join(a[i1:i2])})
            continue
        if i2 > i1:
            out.append({"tip": "silindi", "metin": " ".join(a[i1:i2])})
        if j2 > j1:
            out.append({"tip": "eklendi", "metin": " ".join(b[j1:j2])})
    return out


def _risk_change(old_risk, new_risk) -> str:
    if old_risk and not new_risk:
        return "giderildi"
    if not old_risk and new_risk:
        return "yeni_risk"
    if _RANK[new_risk] < _RANK[old_risk]:
        return "azaldi"
    if _RANK[new_risk] > _RANK[old_risk]:
        return "artti"
    return "ayni"


def _raw_texts(raw_text: str, clauses: list) -> dict:
    """madde_id -> maskelenmemiş metin.

    Karşılaştırma maskeli metin üzerinden yapılır; bu yüzden yalnızca maskelenen bir bilgi (ör. adres)
    değiştiğinde iki metin aynı görünür. Maskesiz metin aynı biçimde maddelere ayrılabiliyorsa bu tür
    değişiklikleri fark edebilmek için madde madde eşlenir; ayrılamıyorsa boş sözlük döner.
    """
    if _MASK_TOKEN.search(raw_text):
        # Arayüz ilk taslağı analiz sonucundaki (zaten maskelenmiş) metin olarak gönderir. Maskesiz hâli
        # bilinmediği için "gizlenen bilgi değişti" kontrolü yapılamaz; yapılırsa aynı taslakta bile
        # "[AD_SOYAD]" ile gerçek ad farklı görünür ve her seferinde değişiklik bildirilir.
        return {}
    raw = split_clauses(normalize_space(raw_text))
    if [r.preamble for r in raw] != [c["preamble"] for c in clauses if c["id"] != CLOSING_ID]:
        return {}
    raw_all = [{"id": f"m{i}", "text": r.text, "preamble": r.preamble, "start": r.start} for i, r in enumerate(raw)]
    raw_all = _split_closing(raw_all) if clauses and clauses[-1]["id"] == CLOSING_ID else raw_all
    if len(raw_all) != len(clauses):
        return {}
    return {c["id"]: r["text"] for c, r in zip(clauses, raw_all)}


def compare(old_text: str, new_text: str, contract_type: str = "otomatik", role: str = "otomatik") -> dict:
    old = analyzer.analyze(old_text, contract_type, role, "kural")
    # Yeni taslak, eskisiyle aynı tür ve rolde incelenir
    new = analyzer.analyze(new_text, old["sozlesme_turu"], old["rol"], "kural")
    old_all, new_all = (
        _split_closing([{k: c[k] for k in ("id", "text", "preamble", "start")} for c in report["maddeler"]])
        for report in (old, new))
    _move_closing_findings(old, old_all)
    _move_closing_findings(new, new_all)
    old_risk, new_risk = _worst(old), _worst(new)
    old_found, new_found = _findings(old), _findings(new)
    old_raw, new_raw = _raw_texts(old_text, old_all), _raw_texts(new_text, new_all)

    # Giriş bölümü (ilk maddeden önceki başlık, taraflar, kira bedeli, tarih, adres) da karşılaştırılır.
    # Her taslakta en fazla bir giriş bölümü olduğu için benzerliğe bakılmadan birbiriyle eşlenir.
    old_pre = next((c for c in old_all if c["preamble"]), None)
    new_pre = next((c for c in new_all if c["preamble"]), None)
    pairs = [(old_pre, new_pre)] if (old_pre or new_pre) else []
    old_body = [c for c in old_all if not c["preamble"] and c["id"] != CLOSING_ID]
    new_body = [c for c in new_all if not c["preamble"] and c["id"] != CLOSING_ID]
    matched = _pair_rewritten(_match(old_body, new_body), old_body, new_body)
    # Yeniden yazılan maddeler de yeni taslaktaki sırada gösterilir.
    position = {id(n): k for k, n in enumerate(new_body)}
    old_position = {id(o): k for k, o in enumerate(old_body)}
    matched.sort(key=lambda p: position[id(p[1])] if p[1] else old_position[id(p[0])] - 0.5)
    pairs += [(o, n) for o, n, _ in matched]
    # İmza bölümü de giriş bölümü gibi yalnızca kendi karşılığıyla eşlenir.
    old_end = next((c for c in old_all if c["id"] == CLOSING_ID), None)
    new_end = next((c for c in new_all if c["id"] == CLOSING_ID), None)
    if old_end or new_end:
        pairs.append((old_end, new_end))

    changes = []
    for o, n in pairs:
        o_risk = old_risk.get(o["id"]) if o else None
        n_risk = new_risk.get(n["id"]) if n else None
        masked_change = False
        if o and n:
            same = _body(o["text"]) == _body(n["text"])
            if same and o["id"] in old_raw and n["id"] in new_raw:
                masked_change = _body(old_raw[o["id"]]) != _body(new_raw[n["id"]])
            durum = "degismedi" if same and not masked_change else "degisti"
        else:
            durum = "silindi" if o else "eklendi"
        risk = _risk_change(o_risk[0] if o_risk else None, n_risk[0] if n_risk else None)
        o_found = old_found.get(o["id"], {}) if o else {}
        n_found = new_found.get(n["id"], {}) if n else {}
        removed = [t for k, t in o_found.items() if k not in n_found]
        added = [t for k, t in n_found.items() if k not in o_found]
        if risk == "ayni" and removed and not added:
            risk = "azaldi"  # en kötü risk aynı kaldı ama maddedeki risklerden biri giderildi
        elif risk == "ayni" and added and not removed:
            risk = "artti"
        if durum == "degismedi" and risk == "ayni" and not removed and not added:
            continue  # yalnızca farklar gösterilir
        is_preamble = (o or n)["preamble"]
        is_closing = (o or n)["id"] == CLOSING_ID
        changes.append({
            "durum": durum,
            "bolum": "bilgiler" if is_preamble else "imza" if is_closing else "madde",
            "eski_madde": o["id"] if o else None,
            "yeni_madde": n["id"] if n else None,
            "baslik": PREAMBLE_TITLE if is_preamble else CLOSING_TITLE if is_closing else (n or o)["text"].split("\n", 1)[0][:80],
            "eski_risk": o_risk[0] if o_risk else None,
            "yeni_risk": n_risk[0] if n_risk else None,
            "risk_degisimi": risk,
            "risk_basligi": (n_risk or o_risk or (None, None))[1],
            "fark": word_diff(o["text"], n["text"]) if (o and n) else None,
            "metin": None if (o and n) else (n or o)["text"],
            "not": MSG_MASKED_CHANGE if masked_change else None,
            "giderilen_bulgular": removed,
            "yeni_bulgular": added,
        })

    old_count = len(old_body)
    missing = sum(1 for o, n, _ in matched if o and not n)
    warnings = []
    if old_count >= 3 and missing * 2 > old_count:
        warnings.append(MSG_INCOMPLETE)
    if _MASK_TOKEN.search(old_text):
        warnings.append(MSG_HIDDEN_NOT_COMPARED)
    return {
        "sozlesme_turu": old["sozlesme_turu"], "rol": old["rol"],
        "eski_puan": old["risk_puani"], "yeni_puan": new["risk_puani"],
        "ozet": {
            # Giderilen ve yeni riskler bulgu sayısıyla; azalan ve artan, risk düzeyi değişen madde sayısıyla
            "giderilen": sum(len(c["giderilen_bulgular"]) for c in changes),
            "azalan": sum(1 for c in changes if c["risk_degisimi"] == "azaldi" and not c["giderilen_bulgular"]),
            "artan": sum(1 for c in changes if c["risk_degisimi"] == "artti" and not c["yeni_bulgular"]),
            "yeni_risk": sum(len(c["yeni_bulgular"]) for c in changes),
            "degisen_madde": sum(1 for c in changes if c["durum"] != "degismedi" and c["bolum"] == "madde"),
            "bilgiler_degisti": any(c["durum"] != "degismedi" and c["bolum"] == "bilgiler" for c in changes),
        },
        "uyarilar": warnings,
        "degisiklikler": changes,
    }
