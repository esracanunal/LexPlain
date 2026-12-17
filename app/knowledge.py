"""Doğrulanmış mevzuat referansları ve kural tabanı (JSON dosyalarından yüklenir).

Yapay zekâ kanun maddesi uyduramasın diye, raporlarda yalnızca buradaki referans
kimlikleri kullanılır. Bilgi tabanını güncellemek için app/data/*.json dosyalarını düzenleyin.
"""
import json
import re
from functools import lru_cache

from .config import BASE_DIR
from .textutil import fold_tr

DATA_DIR = BASE_DIR / "app" / "data"


@lru_cache(maxsize=1)
def legal_refs() -> dict:
    return json.loads((DATA_DIR / "legal_refs.json").read_text(encoding="utf-8"))


def get_ref(ref_id):
    if not ref_id:
        return None
    ref = legal_refs().get(ref_id)
    return {"id": ref_id, **ref} if ref else None


_SHORT_LAW = {"TBK": "TBK", "TKHK": "TKHK", "HMK": "HMK", "KVKK": "KVKK"}
_CODE = re.compile(r"\b[A-Z]+(?:_[A-Z0-9]+)+\b")
_CODE_GROUP = re.compile(r"\[\s*((?:m\d+|[A-Z]+(?:_[A-Z0-9]+)+)(?:\s*[,;]\s*(?:m\d+|[A-Z]+(?:_[A-Z0-9]+)+))*)\s*\]")


def readable_ref(ref_id: str) -> str | None:
    """Bilgi tabanındaki kimliği okunur hâle getirir: "TBK_317" -> "TBK m. 317"."""
    ref = legal_refs().get(ref_id)
    if not ref:
        return None
    law = _SHORT_LAW.get(ref_id.split("_")[0], ref["kanun"])
    return f"{law} {ref['madde']}" if ref["madde"].startswith("m.") else law


def humanize_refs(text: str) -> str:
    """Sohbet cevabındaki kanun kimliklerini okunur yazar; bilgi tabanında olmayan kimliği çıkarır.

    Madde atıfları ([m3]) arayüzde düğmeye dönüştüğü için olduğu gibi kalır.
    """
    def _group(m):
        ids = re.split(r"\s*[,;]\s*", m.group(1))
        laws = [readable_ref(i) for i in ids if not re.fullmatch(r"m\d+", i)]
        parts = [f"[{i}]" for i in ids if re.fullmatch(r"m\d+", i)]
        laws = [law for law in laws if law]
        if laws:
            parts.append(f"({', '.join(laws)})")
        return " ".join(parts)

    text = _CODE_GROUP.sub(_group, text)
    text = _CODE.sub(lambda m: readable_ref(m.group(0)) or m.group(0), text)
    return re.sub(r"[ \t]+([.,;])", r"\1", text)


@lru_cache(maxsize=1)
def _raw_rules() -> dict:
    return json.loads((DATA_DIR / "rules.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def rules() -> list:
    """Kuralları düzenli ifadeleri derlenmiş hâlde döndürür."""
    compiled = []
    for rule in _raw_rules()["kurallar"]:
        r = dict(rule)
        # Kalıplar Türkçe karakterleri sadeleştirilmiş metne uygulanır (bkz. textutil.fold_tr)
        r["_groups"] = [[re.compile(fold_tr(p)) for p in group] for group in rule["desenler"]]
        r["_haric"] = re.compile(fold_tr(rule["haric"])) if rule.get("haric") else None
        compiled.append(r)
    return compiled


@lru_cache(maxsize=1)
def missing_checks() -> list:
    checks = []
    for item in _raw_rules()["eksik_kontrolleri"]:
        c = dict(item)
        c["_kosul"] = re.compile(fold_tr(item["kosul"])) if item.get("kosul") else None
        c["_aranan"] = re.compile(fold_tr(item["aranan"]))
        checks.append(c)
    return checks
