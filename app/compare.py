"""İki sözleşme taslağını karşılaştırır: hangi maddeler değişti, riskler azaldı mı arttı mı?

Kullanım: karşı taraftan düzeltilmiş taslak gelince, isteklerin karşılanıp karşılanmadığını görmek.
Karşılaştırma kural motoruyla yapılır (hızlı ve her seferinde aynı sonuç).
"""
import re
from difflib import SequenceMatcher

from . import analyzer

_RANK = {None: 0, "dusuk": 1, "orta": 2, "yuksek": 3}
_HEADING = re.compile(r"^\s*(?:madde\s*\d+(?:\.\d+)?|\d{1,2}(?:\.\d{1,2})?[.)\-])\s*[-–:.]?\s*", re.IGNORECASE)
SAME_RATIO = 0.98   # bu benzerliğin üstü "değişmedi"
MATCH_RATIO = 0.5   # bu benzerliğin altı aynı madde sayılmaz


def _body(text: str) -> str:
    """Madde numarası olmadan, boşlukları sadeleştirilmiş metin (numara kayması fark sayılmasın)."""
    return re.sub(r"\s+", " ", _HEADING.sub("", text)).strip()


def _worst(report: dict) -> dict:
    """madde_id -> (en yüksek risk, o bulgunun başlığı)"""
    out = {}
    for f in report["bulgular"]:
        current = out.get(f["madde_id"])
        if current is None or _RANK[f["risk"]] > _RANK[current[0]]:
            out[f["madde_id"]] = (f["risk"], f["baslik"])
    return out


def _match(old_clauses: list, new_clauses: list) -> list:
    """Maddeleri metin benzerliğine göre eşleştirir: [(eski|None, yeni|None, oran)]."""
    pairs, used = [], set()
    candidates = []
    for i, o in enumerate(old_clauses):
        for j, n in enumerate(new_clauses):
            ratio = SequenceMatcher(None, _body(o["text"]), _body(n["text"])).ratio()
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


def compare(old_text: str, new_text: str, contract_type: str = "otomatik", role: str = "otomatik") -> dict:
    old = analyzer.analyze(old_text, contract_type, role, "kural")
    # Yeni taslak, eskisiyle aynı tür ve rolde incelenir
    new = analyzer.analyze(new_text, old["sozlesme_turu"], old["rol"], "kural")
    old_risk, new_risk = _worst(old), _worst(new)
    old_clauses = [{"id": c["id"], "text": c["text"]} for c in old["maddeler"] if not c["preamble"]]
    new_clauses = [{"id": c["id"], "text": c["text"]} for c in new["maddeler"] if not c["preamble"]]

    changes = []
    for o, n, ratio in _match(old_clauses, new_clauses):
        o_risk = old_risk.get(o["id"]) if o else None
        n_risk = new_risk.get(n["id"]) if n else None
        if o and n and ratio >= SAME_RATIO:
            durum = "degismedi"
        elif o and n:
            durum = "degisti"
        else:
            durum = "silindi" if o else "eklendi"
        risk = _risk_change(o_risk[0] if o_risk else None, n_risk[0] if n_risk else None)
        if durum == "degismedi" and risk == "ayni":
            continue  # yalnızca farklar gösterilir
        changes.append({
            "durum": durum,
            "eski_madde": o["id"] if o else None,
            "yeni_madde": n["id"] if n else None,
            "baslik": (n or o)["text"].split("\n", 1)[0][:80],
            "eski_risk": o_risk[0] if o_risk else None,
            "yeni_risk": n_risk[0] if n_risk else None,
            "risk_degisimi": risk,
            "risk_basligi": (n_risk or o_risk or (None, None))[1],
            "fark": word_diff(o["text"], n["text"]) if (o and n) else None,
            "metin": None if (o and n) else (n or o)["text"],
        })

    count = lambda key: sum(1 for c in changes if c["risk_degisimi"] == key)  # noqa: E731
    return {
        "sozlesme_turu": old["sozlesme_turu"], "rol": old["rol"],
        "eski_puan": old["risk_puani"], "yeni_puan": new["risk_puani"],
        "ozet": {
            "giderilen": count("giderildi"), "azalan": count("azaldi"),
            "artan": count("artti"), "yeni_risk": count("yeni_risk"),
            "degisen_madde": sum(1 for c in changes if c["durum"] != "degismedi"),
        },
        "degisiklikler": changes,
    }
