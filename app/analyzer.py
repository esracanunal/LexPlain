"""Analiz akışını yönetir: maskeleme → maddelere ayırma → yapay zekâ + kural motoru → birleşik rapor."""
import logging
import re

from . import ai_engine, lint, rule_engine
from .privacy import mask_personal_data
from .report import (
    CONTRACT_TYPES, ROLES, WEAK_ROLES, count_by_risk, detect_contract_type, normalize_role,
    risk_label, risk_score, role_voice_problems, sort_findings, suggested_questions,
)
from .splitter import split_clauses
from .textutil import fold_tr, normalize_space, tr_lower

log = logging.getLogger("sade.analyzer")

DISCLAIMER = (
    "LexPlain bilgilendirme amaçlıdır ve hukuki danışmanlık yerine geçmez. Önemli kararlar ve anlaşmazlıklar "
    "için bir avukata ya da baronuzun adli yardım bürosuna başvurun."
)
# Kullanıcıya gösterilen mesajlar teknik ayrıntı içermez; ayrıntılar sunucu kayıtlarına yazılır.
MSG_DETAILED_UNAVAILABLE = (
    "Ayrıntılı inceleme şu an tamamlanamadı. Aşağıda temel kontrol sonuçları yer alıyor; "
    "birkaç dakika sonra yeniden inceletebilirsiniz."
)
MSG_OTHER_BASIC_ONLY = (
    "Bu sözleşme türü için ayrıntılı inceleme şu an yapılamadı. Yalnızca her sözleşmede görülebilen "
    "genel riskli ifadeler kontrol edildi."
)
MSG_NOT_CONTRACT = ("Bu metin bir sözleşmeye benzemiyor; sonuçlar anlamlı olmayabilir. "
                    "Sözleşmenin tamamını eklediğinizden emin olun.")
_CONTRACT_WORDS = re.compile(
    r"sözleşme|madde|taraf|kira|kiracı|ücret|bedel|işçi|işveren|müşteri|abone|hizmet|ödeme|fesih|taahhüt|depozito"
)


MSG_NOT_TURKISH = ("Bu metin Türkçe görünmüyor. LexPlain şu an yalnızca Türkçe sözleşmeleri inceleyebiliyor; "
                   "sonuçlar anlamlı olmayabilir.")
_TR_WORDS = re.compile(r"\b(ve|bir|bu|ile|için|olarak|veya|da|de|her|olan|ise|gibi|kadar|tarafından)\b")
_EN_WORDS = re.compile(r"\b(the|and|of|to|shall|is|in|with|for|by|any|this|be|or|agreement)\b")


def looks_turkish(text: str) -> bool:
    """Sık kullanılan İngilizce kelimeler Türkçe olanlardan belirgin biçimde fazlaysa metin Türkçe sayılmaz."""
    low = tr_lower(text)
    tr, en = len(_TR_WORDS.findall(low)), len(_EN_WORDS.findall(low))
    return not (en >= 5 and en > 2 * tr)


def looks_like_contract(text: str) -> bool:
    """Metinde sözleşmeye özgü kelimelerden en az üç farklısı geçiyor mu?"""
    return len({m.group(0) for m in _CONTRACT_WORDS.finditer(tr_lower(text))}) >= 3


def prepare(text: str, contract_type: str = "otomatik", role: str = "otomatik"):
    clean = normalize_space(text)
    masked, mask_counts = mask_personal_data(clean)
    ctype = contract_type if contract_type in CONTRACT_TYPES else detect_contract_type(masked)
    role = normalize_role(ctype, role)
    clauses = split_clauses(masked)
    return masked, mask_counts, ctype, role, clauses


_RISK_RANK = {"yuksek": 0, "orta": 1, "dusuk": 2}


def _rule_priority(rule_f: dict):
    """Kanuna aykırılık tespiti olan ve riski yüksek kural önce gelir."""
    return (rule_f["gecerlilik"] != "gecersiz_olabilir", _RISK_RANK.get(rule_f["risk"], 9))


def _apply_rules(ai_f: dict, rules: list) -> None:
    """Yapay zekâ bulgusunu, aynı konuyu bulan doğrulanmış kurallarla düzeltir.

    Kurallar ve bağlı oldukları kanun özetleri elle doğrulanmıştır; yapay zekâ ise bazen yanlış maddeye
    atıf yapar, "geçerli olabilir" der ya da özette olmayan bir şart uydurur. Bu yüzden aynı konuda:
    - kanun atfı kuralınkiyle değiştirilir (diğer kuralların atıfları ek dayanak olur),
    - kural "geçersiz olabilir" diyorsa bulgu da öyle işaretlenir,
    - risk derecesi kuralınkidir (birden fazla kural varsa en yükseği),
    - "Size etkisi" açıklaması kuralların doğrulanmış açıklamasıyla değiştirilir,
    - tek bir kural eşleştiyse başlık da kuralın başlığıyla değiştirilir (birden fazla kural aynı bulguyu
      karşılıyorsa yapay zekânın başlığı hepsini kapsadığı için korunur),
    - yapay zekânın alıntısı metinde bulunamadıysa kuralın doğrulanmış alıntısı kullanılır.
    Yapay zekânın maddeye özgü sade anlatımı, önerisi ve alternatif metni korunur.
    Buraya yalnızca aynı kategorideki kurallar gelir (bkz. _merge).
    """
    rules = sorted(rules, key=_rule_priority)
    top = rules[0]
    refs = [r["yasal_dayanak"] for r in rules if r.get("yasal_dayanak")]
    extras = [x for r in rules for x in r.get("ek_dayanaklar") or []]
    if refs:
        ai_f["yasal_dayanak"] = refs[0]
    seen = {ai_f["yasal_dayanak"]["id"]} if ai_f.get("yasal_dayanak") else set()
    ai_f["ek_dayanaklar"] = []
    for ref in refs[1:] + extras:
        if ref["id"] not in seen:
            seen.add(ref["id"])
            ai_f["ek_dayanaklar"].append(ref)
    if any(r["gecerlilik"] == "gecersiz_olabilir" for r in rules):
        ai_f["gecerlilik"] = "gecersiz_olabilir"
    elif ai_f.get("gecerlilik") not in ("gecersiz_olabilir",):
        ai_f["gecerlilik"] = top["gecerlilik"]
    # Risk derecesini doğrulanmış kural belirler; yapay zekânın tahmini kuralın derecesini ezmez.
    # (Aksi hâlde aynı raporda benzer maddeler farklı dereceler alıyordu.)
    ai_f["risk"] = min((r["risk"] for r in rules), key=lambda x: _RISK_RANK.get(x, 9))
    nedens = list(dict.fromkeys(r["neden"] for r in rules[:2] if r.get("neden")))
    if nedens:
        ai_f["neden"] = " ".join(nedens)
    if len(rules) == 1 and top.get("baslik"):
        ai_f["baslik"] = top["baslik"]
    if not ai_f.get("alinti"):
        quoted = next((r for r in rules if r.get("alinti") and r.get("alinti_konum")), None)
        if quoted:
            ai_f["alinti"], ai_f["alinti_konum"] = quoted["alinti"], quoted["alinti_konum"]
    ai_f["kural_dogrulamasi"] = True


_STOP = {"yazılmamış", "yazılmamıştır", "belirsiz", "belirtilmemiş", "bulunmuyor", "eksik", "veya", "için",
         "hesabı", "maddesi", "hükmü", "yazılı", "sözleşme", "sözleşmede", "olarak", "nasıl"}


def _keywords(text: str) -> set:
    return {w for w in re.findall(r"[a-zçğıöşü]{4,}", tr_lower(text)) if w not in _STOP}


def merge_missing(ai_items: list, rule_items: list) -> list:
    """Yapay zekânın ve kuralların bulduğu eksikleri birleştirir; biri ötekini silmez.

    Kuralın bulduğu eksik, yapay zekânın başlıklarında aynı konudan (ör. "depozito") söz eden bir madde
    yoksa eklenir. Konu, başlıklardaki anlamlı kelimelerin ilk altı harfiyle karşılaştırılır.
    """
    out = list(ai_items)
    ai_words = set()
    for m in ai_items:
        ai_words |= _keywords(m.get("baslik", ""))
    for m in rule_items:
        words = [w for w in re.findall(r"[a-zçğıöşü]{4,}", tr_lower(m.get("baslik", ""))) if w not in _STOP][:4]
        stems = {w[:6] for w in words}
        if not any(a[:6] in stems for a in ai_words):
            out.append(m)
    return out


def _check_mandatory_refs(f: dict) -> None:
    """Emredici bir hükme atıf yapıp "geçerli ama riskli" diyen yapay zekâ bulgusu kendi içinde çelişir.

    Örnek: "kanuna göre bu şart geçersizdir" diyen TBK 346'yı gösterip maddeye "geçerli" demek.
    Doğru cevabı bilemeyeceğimiz için bulgu "belirsiz" olarak işaretlenir ve kayda geçirilir.
    """
    ref = f.get("yasal_dayanak") or {}
    if ref.get("emredici") and f.get("gecerlilik") == "gecerli_ama_riskli":
        log.info("Çelişkili yapay zekâ bulgusu belirsiz olarak işaretlendi: %s / %s", f.get("baslik"), ref.get("id"))
        f["gecerlilik"] = "belirsiz"


def _merge(ai_report: dict, rule_report: dict) -> list:
    """Yapay zekâ ve kural bulgularını birleştirir.

    1. Yapay zekâ aynı maddede aynı konuya değinmişse kural bulgusu ayrıca eklenmez; onun yerine yapay
       zekâ bulgusu kuralın doğrulanmış kanun atfı, geçerlilik değerlendirmesi ve açıklamasıyla düzeltilir
       (bkz. _apply_rules). Böylece yapay zekânın zayıf ya da yanlış değerlendirmesi doğru kural sonucunu
       ezemez.
    2. Yapay zekânın değinmediği kural bulguları eklenir: kanuna aykırılık tespiti varsa ya da riski
       yüksek veya ortaysa. Düşük riskli bilgi notları, yapay zekâ ayarlı biçimde onları atladığı için
       eklenmez.

    "Aynı konu" kuralın "anahtar" ifadesiyle belirlenir: yapay zekânın başlığında ya da açıklamasında
    bu ifade geçiyorsa konu ele alınmış sayılır. Kategori adı tek başına yeterli değildir; örneğin
    "depozito çok yüksek" ile "depozito iade edilmeyebilir" aynı kategoride ama farklı iki risktir.
    """
    findings = [f for f in ai_report["bulgular"] if (f.get("baslik") or "").strip()]
    for f in findings:
        f.setdefault("ek_dayanaklar", [])

    def ai_text(ai_f) -> str:
        return fold_tr(tr_lower(" ".join(str(ai_f.get(k) or "") for k in ("baslik", "sade", "neden"))))

    def same_topic(rule_f, ai_f):
        if ai_f["madde_id"] != rule_f["madde_id"]:
            return False
        topic = rule_f.get("_anahtar")
        if topic:
            return bool(re.search(fold_tr(topic), ai_text(ai_f)))
        # Konu ifadesi olmayan bulgularda eski davranış: aynı kategori ya da örtüşen alıntı
        if tr_lower(ai_f.get("kategori") or "") == tr_lower(rule_f.get("kategori") or ""):
            return True
        a, b = ai_f.get("alinti_konum"), rule_f.get("alinti_konum")
        return bool(a and b and a["start"] < b["end"] and b["start"] < a["end"])

    ai_findings = list(findings)
    covering: dict[int, list] = {}  # yapay zekâ bulgusu (index) -> aynı konuyu bulan kurallar
    for f in rule_report["bulgular"]:
        hits = [i for i, ai_f in enumerate(ai_findings) if same_topic(f, ai_f)]
        if hits:
            for i in hits:
                covering.setdefault(i, []).append(f)
            continue
        if f["gecerlilik"] == "gecersiz_olabilir" or f["risk"] in ("yuksek", "orta"):
            findings.append(f)
    # Bir yapay zekâ bulgusu birden fazla kuralı karşılayabilir. En öncelikli kuralla AYNI kategoridekiler
    # o bulguya katılır (ör. "cezai şart ve muacceliyet"). Farklı kategorideki bir kural ise farklı bir
    # sorundur: tamir bulgusunun açıklamasında "masraf" geçmesi, "her türlü apartman gideri" riskini
    # ortadan kaldırmaz. Böyle kurallar, başka bir yapay zekâ bulgusuna katılmadıysa ayrı bulgu olarak eklenir.
    absorbed, leftovers = set(), []
    plan = {}
    for i, rules in covering.items():
        rules = sorted(rules, key=_rule_priority)
        same = [r for r in rules if r["kategori"] == rules[0]["kategori"]]
        plan[i] = same
        absorbed.update(id(r) for r in same)
        leftovers.extend(r for r in rules if r not in same)
    for i, rules in plan.items():
        _apply_rules(ai_findings[i], rules)
    added = set()
    for f in leftovers:
        if id(f) in absorbed or id(f) in added:
            continue
        if f["gecerlilik"] == "gecersiz_olabilir" or f["risk"] in ("yuksek", "orta"):
            findings.append(f)
            added.add(id(f))
    for f in ai_findings:
        if not f.get("kural_dogrulamasi"):
            _check_mandatory_refs(f)
    return sort_findings(findings)


def analyze(text: str, contract_type: str = "otomatik", role: str = "otomatik", mode: str = "otomatik",
            role_note: str = "") -> dict:
    # KVKK: "Diğer" türdeki serbest rol metni de yapay zekâya gider; içindeki kişisel veriler maskelenir.
    role_note = mask_personal_data((role_note or "").strip()[:120])[0]
    masked, mask_counts, ctype, role, clauses = prepare(text, contract_type, role)
    rule_report = rule_engine.analyze(masked, clauses, ctype, role)

    use_ai = mode != "kural" and ai_engine.is_enabled()
    warning = None
    report = rule_report
    if mode == "ai" and not ai_engine.is_enabled():
        warning = MSG_DETAILED_UNAVAILABLE

    if use_ai:
        try:
            ai = ai_engine.analyze(clauses, ctype, role, role_note)
            findings = _merge(ai, rule_report)
            missing = merge_missing(ai["eksik_maddeler"], rule_report["eksik_maddeler"])
            # Hesaplanan hatırlatma tarihleri (kural motoru) + yapay zekânın bulduğu tarihler
            dates = rule_report["onemli_tarihler"] + [
                d for d in ai["onemli_tarihler"]
                if d["tarih"] not in {x["tarih"] for x in rule_report["onemli_tarihler"] if x["tarih"]}
            ]
            score = risk_score(findings, missing)
            report = {
                **rule_report,
                "mod": "ai",
                "genel_ozet": ai["genel_ozet"] or rule_report["genel_ozet"],
                "risk_puani": score,
                "risk_seviyesi": risk_label(score),
                "sayilar": count_by_risk(findings),
                "bulgular": findings,
                "eksik_maddeler": missing,
                "onemli_tarihler": dates,
                # Hazır sorular zayıf taraf (kiracı, çalışan, müşteri) için yazıldı; güçlü tarafa gösterilmez.
                "sorulacak_sorular": ai["sorulacak_sorular"] or (suggested_questions(findings) if role in WEAK_ROLES else []),
            }
            # Ev sahibi, işveren ya da firmaya kiracı/çalışan/müşteri ağzından yazılmış soru gösterilmez;
            # bulgulardaki benzer cümleler düzeltilmek üzere sunucu kaydına yazılır.
            problems = role_voice_problems(report)
            if problems:
                bad_q = {text for field, _, text in problems if field == "soru"}
                report["sorulacak_sorular"] = [q for q in report["sorulacak_sorular"] if q not in bad_q]
                for field, phrase, _ in problems:
                    if field != "soru":
                        log.warning("Rol uyumsuz ifade (%s): '%s' alanında '%s'", role, field, phrase)
        except ai_engine.AIError as exc:
            log.warning("Ayrıntılı inceleme yapılamadı, temel kontrol gösteriliyor: %s", exc)
            warning = MSG_DETAILED_UNAVAILABLE

    if report["mod"] == "kural" and ctype == "diger" and not warning:
        warning = MSG_OTHER_BASIC_ONLY
    if role_note:
        report["rol_ad"] = f"{report['rol_ad']}: {role_note}" if ctype != "diger" else role_note

    if not looks_turkish(masked):
        warning = MSG_NOT_TURKISH  # "sözleşmeye benzemiyor" yerine asıl sebebi söyle
    elif not looks_like_contract(masked):
        warning = f"{MSG_NOT_CONTRACT} {warning}" if warning else MSG_NOT_CONTRACT

    # Bilinen hukuki yanlış kalıplarını (görev/yetki karışıklığı, koşulsuz TÜFE yönü gibi) temizle.
    lint.clean_report(report, ctype)

    for f in report["bulgular"]:
        f.pop("_pos", None)
        f.pop("_anahtar", None)
        f.pop("_not", None)

    return {
        **report,
        "uyari": warning,
        "maskelenen_veriler": mask_counts,
        "metin": masked,
        "maddeler": [c.to_dict() for c in clauses],
        "roller": ROLES[ctype],
        "yasal_uyari": DISCLAIMER,
    }


def answer_question(text: str, question: str, contract_type: str, role: str, history: list,
                    role_note: str = "") -> dict:
    masked, _, ctype, role, clauses = prepare(text, contract_type, role)
    # KVKK: kullanıcının soruya ya da önceki mesajlara yazdığı kişisel veriler de maskelenir.
    question = mask_personal_data(question)[0]
    history = [{**turn, "metin": mask_personal_data(turn.get("metin", ""))[0]} for turn in history]
    role_note = mask_personal_data((role_note or "").strip()[:120])[0]
    if ai_engine.is_enabled():
        try:
            answer = ai_engine.ask(question, clauses, ctype, role, history, role_note)
            return {"cevap": answer, "mod": "ai", "ilgili_maddeler": _cited_ids(answer, clauses)}
        except ai_engine.AIError as exc:
            log.warning("Soru yapay zekâ ile cevaplanamadı: %s", exc)
            return _keyword_answer(question, clauses, masked, ctype, role)
    return _keyword_answer(question, clauses, masked, ctype, role)


def _cited_ids(answer: str, clauses) -> list:
    valid = {c.id for c in clauses}
    return [i for i in dict.fromkeys(re.findall(r"\[(m\d+)\]", answer)) if i in valid]


def _stem(word: str) -> str:
    return word[:5]


def _keyword_answer(question: str, clauses, masked: str, ctype: str, role: str) -> dict:
    """Yapay zekâ yokken: soruyla en çok kelime örtüşen maddeleri bulur."""
    stop = {"nasıl", "neden", "nedir", "olur", "olursa", "benim", "bana", "acaba", "mıyım", "miyim", "zaman", "kadar", "hangi"}
    words = {_stem(w) for w in re.findall(r"[a-zçğıöşü]{4,}", tr_lower(question)) if w not in stop}
    lows = {c.id: tr_lower(c.text) for c in clauses}
    # Nadir kelimeler daha değerli (basit IDF ağırlığı): "kombi" tek maddede geçer, "öder" birçok maddede.
    df = {w: sum(1 for low in lows.values() if w in low) for w in words}
    scored = []
    for c in clauses:
        score = sum(1 / df[w] for w in words if df[w] and w in lows[c.id])
        if score:
            scored.append((score, c))
    scored.sort(key=lambda x: -x[0])
    top = [c for s, c in scored[:2] if s >= scored[0][0] * 0.5] if scored else []
    if not top:
        return {
            "cevap": "Sorunuzla doğrudan ilgili bir madde bulunamadı. Sorunuzu sözleşmedeki kelimelerle "
                     "yeniden yazmayı deneyin.",
            "mod": "kural", "ilgili_maddeler": [],
        }
    ids = " ".join(f"[{c.id}]" for c in top)
    answer = f"Bu konu sözleşmede şu maddelerde geçiyor: {ids}"
    findings = rule_engine.analyze(masked, clauses, ctype, role)["bulgular"]
    if findings:
        notes = [f"{f['sade']} {f['oneri']}" for f in findings if f["madde_id"] == top[0].id][:1]
        if notes:
            answer += "\n\n" + notes[0]
    answer += "\n\nBu cevap, sorunuzdaki kelimelerin geçtiği maddelere göre hazırlandı."
    return {
        "cevap": answer,
        "mod": "kural",
        "ilgili_maddeler": [c.id for c in top],
    }
