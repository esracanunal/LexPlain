"""Sözleşme metnini maddelere ayırır ve her maddenin metindeki konumunu (offset) tutar."""
import re
from dataclasses import dataclass, asdict

# "MADDE 5", "Madde 5 -", "5.", "5)", "5-" ile başlayan satırlar madde başlangıcı sayılır.
# Numaradan sonra büyük harf gelmeli: PDF'te satır başına düşen "5. günü" gibi sıra sayıları madde değildir.
_HEADING = re.compile(
    r"^[ \t]*(?:(?:MADDE|Madde|madde)[ \t]*\d+(?:\.\d+)?"
    r"|\d{1,2}(?:\.\d{1,2})?[\.\)\-][ \t]+(?=[A-ZÇĞİÖŞÜ\"“(]))",
    re.MULTILINE,
)
_SENTENCE_END = re.compile(r"(?<=[.!?;])\s+(?=[A-ZÇĞİÖŞÜ0-9])")


@dataclass
class Clause:
    id: str
    title: str
    text: str
    start: int
    end: int
    preamble: bool = False  # ilk numaralı maddeden önceki başlık/taraf bilgileri

    def to_dict(self):
        return asdict(self)


def _title(text: str) -> str:
    first = text.strip().split("\n", 1)[0].strip()
    return (first[:77] + "…") if len(first) > 80 else first


# "MADDE 1 -", "Madde 2:" gibi açıkça yazılmış başlık: numaradan sonra ayraç ya da satır sonu gelir.
_EXPLICIT = re.compile(r"[ \t]*(?:MADDE|Madde|madde)[ \t]*\d+(?:\.\d+)?[ \t]*(?:[-–—:.)]|\n|$)")


# PDF'ten ya da web sayfasından kopyalanan metinde satır sonları kaybolabilir: "... öder. MADDE 2 - Kiracı ..."
_INLINE = re.compile(r"(?<!\S)(?:MADDE|Madde)[ \t]*(\d+)[ \t]*[-–—:.)](?=\s)")


def _inline_starts(text: str) -> list:
    """Satır içindeki "MADDE n -" başlıkları. Numaralar 1, 2, 3... diye ilerlemeli; böylece
    "Madde 5. uyarınca" gibi atıflar madde başlangıcı sayılmaz."""
    starts, expected = [], 1
    for m in _INLINE.finditer(text):
        if int(m.group(1)) == expected:
            starts.append(m.start())
            expected += 1
    return starts if len(starts) >= 3 else []


def _spans_by_heading(text: str):
    starts = [m.start() for m in _HEADING.finditer(text)]
    if len(starts) < 2:
        starts = _inline_starts(text) or starts
    # Üç başlık yeterli kanıttır. İki başlık ancak ikisi de açıkça "MADDE n -" biçimindeyse kabul edilir;
    # böylece iki maddelik kısa sözleşmeler tek parçaya dönüşmez, "1." ile başlayan sıradan satırlar da
    # madde sanılmaz.
    if len(starts) < 2 or (len(starts) == 2 and not all(_EXPLICIT.match(text, s) for s in starts)):
        return None
    spans = []
    if text[: starts[0]].strip():
        spans.append((0, starts[0], True))  # başlık/taraflar bölümü
    for i, s in enumerate(starts):
        e = starts[i + 1] if i + 1 < len(starts) else len(text)
        spans.append((s, e, False))
    return spans


def _spans_by_paragraph(text: str):
    spans, pos = [], 0
    for block in re.split(r"\n\s*\n", text):
        idx = text.find(block, pos)
        if idx == -1:
            continue
        spans.append((idx, idx + len(block)))
        pos = idx + len(block)
    return spans if len(spans) >= 3 else None


def _spans_by_sentence(text: str, per_chunk: int = 3):
    bounds = [0] + [m.end() for m in _SENTENCE_END.finditer(text)] + [len(text)]
    spans = []
    for i in range(0, len(bounds) - 1, per_chunk):
        spans.append((bounds[i], bounds[min(i + per_chunk, len(bounds) - 1)]))
    return spans


def split_clauses(text: str) -> list[Clause]:
    spans = _spans_by_heading(text) or _spans_by_paragraph(text) or _spans_by_sentence(text)
    clauses = []
    for span in spans:
        start, end = span[0], span[1]
        preamble = len(span) > 2 and span[2]
        chunk = text[start:end]
        # Baştaki/sondaki boşlukları offset'i bozmadan kırp
        lstrip = len(chunk) - len(chunk.lstrip())
        rstrip = len(chunk) - len(chunk.rstrip())
        start, end = start + lstrip, end - rstrip
        body = text[start:end]
        if len(body) < 3:
            continue
        clauses.append(Clause(id=f"m{len(clauses) + 1}", title=_title(body), text=body, start=start, end=end,
                              preamble=preamble))
    return clauses
