"""Bilinen hukuki yanlışlar için son kontrol (lint).

Yapay zekâ bazen kanun özetiyle çelişen ya da koşullu bir sonucu koşulsuz yazan cümleler üretir.
Burada, daha önce canlı raporlarda görülmüş bu tür yanlışlar kalıp olarak tutulur. Raporun yazı
alanlarında bir kalıp bulunursa:
- açıklama alanlarında (sade, neden, oneri, genel özet) o cümle çıkarılır,
- önerilen alternatif metin, eksik madde ve karşı tarafa soru ise tümüyle gösterilmez,
çünkü hatalı bir öneriyi göstermektense hiç göstermemek daha güvenlidir.
Her yeni kalıp bir testle korunur (tests/test_yeniden_tasarim_a.py).
"""
import logging
import re

log = logging.getLogger("sade.lint")

# (kimlik, kalıp, yalnızca bu sözleşme türlerinde [None = hepsi], açıklama)
RULES = [
    ("gorev_yetki", re.compile(r"yetkili[^.]{0,40}sulh hukuk", re.I), None,
     "Görev ile yetki karışmış: sulh hukuk mahkemesi görevli mahkemedir, yetkili mahkeme şehri belirler."),
    ("kira_tuketici_mahkemesi", re.compile(r"tüketici mahkemesi", re.I), {"kira"},
     "Kira uyuşmazlıklarında görevli mahkeme sulh hukuk mahkemesidir."),
    ("tufe_yon", re.compile(r"(çoğu zaman|genellikle|her zaman|daima)[^.]{0,40}(sınırı\s+)?aş", re.I), {"kira"},
     "Yıllık değişim ile 12 aylık ortalama arasındaki fark döneme göre değişir; yön koşulsuz yazılamaz."),
    ("kira_yuzde_25", re.compile(r"(%\s?25|yüzde\s?25|yüzde yirmi beş)[^.]{0,60}(artış|zam|sınır)|"
                                 r"(artış|zam|sınır)[^.]{0,60}(%\s?25|yüzde\s?25|yüzde yirmi beş)", re.I), {"kira"},
     "Konut kirasındaki geçici %25 sınırı 1 Temmuz 2024'te sona erdi."),
]

_SENTENCE = re.compile(r"(?<=[.!?])\s+")


def _hits(text: str, ctype: str) -> list:
    return [rid for rid, rx, types, _ in RULES if (types is None or ctype in types) and rx.search(text or "")]


def _drop_sentences(text: str, ctype: str) -> str:
    kept = [s for s in _SENTENCE.split(text or "") if not _hits(s, ctype)]
    return " ".join(kept).strip()


def clean_report(report: dict, ctype: str) -> list:
    """Raporu yerinde temizler; bulunan sorunların listesini döndürür: [(alan, kural)]."""
    found = []

    def fix_text(owner: dict, key: str, label: str, fallback: str = ""):
        text = owner.get(key) or ""
        hits = _hits(text, ctype)
        if hits:
            found.extend((label, h) for h in hits)
            owner[key] = _drop_sentences(text, ctype) or fallback

    fix_text(report, "genel_ozet", "genel_ozet")
    for f in report.get("bulgular") or []:
        label = f.get("baslik") or f.get("id") or "bulgu"
        fix_text(f, "sade", f"{label} / sade")
        fix_text(f, "neden", f"{label} / neden", "Ayrıntı için bulgunun hukuki dayanak bölümüne bakın.")
        fix_text(f, "oneri", f"{label} / oneri", "Bu maddeyi bir hukukçuyla birlikte gözden geçirin.")
        if f.get("alternatif") and _hits(f["alternatif"], ctype):
            found.extend((f"{label} / alternatif", h) for h in _hits(f["alternatif"], ctype))
            f["alternatif"] = None
    kept = []
    for m in report.get("eksik_maddeler") or []:
        hits = _hits(f"{m.get('baslik', '')} {m.get('aciklama', '')}", ctype)
        found.extend((f"eksik: {m.get('baslik')}", h) for h in hits)
        if not hits:
            kept.append(m)
    report["eksik_maddeler"] = kept
    qs = []
    for q in report.get("sorulacak_sorular") or []:
        hits = _hits(q, ctype)
        found.extend(("soru", h) for h in hits)
        if not hits:
            qs.append(q)
    report["sorulacak_sorular"] = qs
    for label, rule_id in found:
        log.warning("Hatalı ifade çıkarıldı (%s): %s", rule_id, label)
    return found
