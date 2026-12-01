"""Türkçe metin yardımcıları."""
import re

_TR_UPPER_MAP = str.maketrans({"I": "ı", "İ": "i"})


def tr_lower(text: str) -> str:
    """Türkçe kurallarına uygun küçük harfe çevirme (I→ı, İ→i)."""
    return text.translate(_TR_UPPER_MAP).lower()


_FOLD = str.maketrans("çğıöşüâîû", "cgiosuaiu")


def fold_tr(text: str) -> str:
    """Türkçe karakterleri sadeleştirir (ç→c, ı→i, ş→s…). Uzunluğu korur; konumlar değişmez.

    Türkçe karaktersiz yazılmış metinlerin ("Kiraci erken cikarsa") kurallarla eşleşebilmesi için
    hem metne hem kalıplara uygulanır.
    """
    return text.translate(_FOLD)


# Satır başında yeni bir madde / liste öğesi başlıyorsa önceki satıra eklenmez.
_LINE_HEADING = re.compile(
    r"^\s*(?:(?:MADDE|Madde|madde)\s*\d+|\d{1,2}(?:\.\d{1,2})?[.)\-]\s+[A-ZÇĞİÖŞÜ\"“(]|[-•*]\s)"
)
# "Kiracı: Ayşe Yılmaz" gibi form satırları (madde başlıkları hariç)
_FORM_FIELD = re.compile(r"^(?!\s*(?:MADDE|Madde|madde|\d))[^:\n]{2,30}:\s*\S")


def _is_title(line: str) -> bool:
    letters = [c for c in line if c.isalpha()]
    return bool(letters) and len(line) < 80 and all(c.isupper() for c in letters)


def join_wrapped_lines(text: str) -> str:
    """PDF/Word'den gelen, paragraf içindeki satır kırılmalarını birleştirir.

    Kırılma kelimelerin arasına girince ("tahliye\ntaahhüdü") kurallar eşleşmez. Boş satırlar,
    madde başlıkları, büyük harfli başlıklar ve "Etiket: değer" satırları korunur.
    """
    out = []
    for line in text.split("\n"):
        prev = out[-1] if out else ""
        joinable = (
            prev.strip() and line.strip()
            and not _LINE_HEADING.match(line)
            and not _is_title(prev) and not _is_title(line)
            and not _FORM_FIELD.match(prev)  # "Adres: …" satırından sonraki cümle o alana eklenmez
        )
        if not joinable:
            out.append(line)
        elif re.search(r"[a-zçğıöşü]-$", prev) and line.lstrip()[:1].islower():
            out[-1] = prev[:-1] + line.lstrip()  # satır sonu hecelemesi: "tah-\nliye"
        else:
            out[-1] = prev.rstrip() + " " + line.lstrip()
    return "\n".join(out)


def normalize_space(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = join_wrapped_lines(text)
    return text.strip()


_WORD_NUMBERS = {
    "bir": 1, "iki": 2, "üç": 3, "dört": 4, "beş": 5, "altı": 6,
    "yedi": 7, "sekiz": 8, "dokuz": 9, "on": 10, "on iki": 12,
}


def parse_tr_number(token: str):
    """'3', 'üç', '(3)', 'üç (3)' gibi ifadeleri sayıya çevirir; çeviremezse None."""
    token = tr_lower(token).strip(" ()")
    if token.isdigit():
        return int(token)
    return _WORD_NUMBERS.get(token)
