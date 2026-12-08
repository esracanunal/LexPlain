"""Dosya yüklemede ağır işler (dosya okuma, analiz) sunucunun olay döngüsünü kilitlememeli."""
import asyncio

from fastapi.testclient import TestClient

from app import main


def _dongude_mi() -> bool:
    try:
        asyncio.get_running_loop()
        return True
    except RuntimeError:
        return False


def test_dosya_okuma_ve_analiz_ayri_is_parcaciginda_calisir(monkeypatch):
    cagrilar = {}
    asil_okuma, asil_analiz = main.extract_text_with_notes, main.analyzer.analyze

    def okuma(*a, **k):
        cagrilar["okuma"] = _dongude_mi()
        return asil_okuma(*a, **k)

    def analiz(*a, **k):
        cagrilar["analiz"] = _dongude_mi()
        return asil_analiz(*a, **k)

    monkeypatch.setattr(main, "extract_text_with_notes", okuma)
    monkeypatch.setattr(main.analyzer, "analyze", analiz)
    metin = ("MADDE 1 - Taraflar aşağıdadır.\nMADDE 2 - Kiracı kirayı her ayın beşinde öder.\n"
             "MADDE 3 - Diğer hususlarda kanun uygulanır.").encode("utf-8")
    r = TestClient(main.app).post("/api/analyze-file", files={"dosya": ("a.txt", metin, "text/plain")},
                                  data={"sozlesme_turu": "kira", "rol": "kiraci", "mod": "kural"})
    assert r.status_code == 200
    assert cagrilar == {"okuma": False, "analiz": False}  # False: olay döngüsünün dışında, ayrı iş parçacığında
