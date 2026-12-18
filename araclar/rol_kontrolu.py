"""Yapay zekâ açıkken rol kontrolü: ev sahibi, işveren ve firma raporlarında yanlış hitap var mı?

Kullanım (proje klasöründe, .env dosyasında API anahtarı varken):
    python araclar/rol_kontrolu.py

Her örnek sözleşmeyi güçlü rolle yapay zekâya inceletir ve karşı tarafın (kiracı, çalışan, müşteri)
ağzından yazılmış cümleleri listeler. Hiçbir şey listelenmezse sorun yok demektir.
Not: Her inceleme yapay zekâ kotasından harcar (toplam 6 istek).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import ai_engine, analyzer  # noqa: E402
from app.report import role_voice_problems  # noqa: E402

DURUMLAR = [
    ("samples/kira_sozlesmesi_genel_ozel_kosullar.txt", "kira", "kiraya_veren"),
    ("samples/ornek_kira_sozlesmesi.txt", "kira", "kiraya_veren"),
    ("samples/ornek_is_sozlesmesi.txt", "is", "isveren"),
    ("samples/referans_is_sozlesmesi.txt", "is", "isveren"),
    ("samples/ornek_hizmet_sozlesmesi.txt", "hizmet", "firma"),
    ("samples/referans_abonelik_sozlesmesi.txt", "hizmet", "firma"),
]


def main() -> int:
    if not ai_engine.is_enabled():
        print("Yapay zekâ kapalı: .env dosyasına API anahtarını ekleyin.")
        return 2
    toplam = 0
    for dosya, tur, rol in DURUMLAR:
        rapor = analyzer.analyze(Path(dosya).read_text(encoding="utf-8"), tur, rol, "ai")
        if rapor["mod"] != "ai":
            print(f"- {dosya} ({rol}): yapay zekâ cevap vermedi, atlandı. {rapor.get('uyari') or ''}")
            continue
        sorunlar = role_voice_problems(rapor)
        toplam += len(sorunlar)
        print(f"- {dosya} ({rol}): {len(rapor['bulgular'])} bulgu, {len(sorunlar)} sorun")
        for alan, ifade, metin in sorunlar:
            print(f"    [{alan}] '{ifade}' → {metin[:140]}")
    print("\nSonuç:", "sorun bulunmadı." if not toplam else f"{toplam} yanlış hitap bulundu (yukarıda).")
    return 1 if toplam else 0


if __name__ == "__main__":
    sys.exit(main())
