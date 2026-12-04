"""Issue: zaman aşımı, istek sınırları ve ayar hataları."""
import importlib

from fastapi.testclient import TestClient

from app import ai_engine, config
from app.analyzer import MSG_NOT_CONTRACT as NOT_CONTRACT_MSG
from app.main import app

client = TestClient(app)
SOZLESME = open("samples/ornek_kira_sozlesmesi.txt", encoding="utf-8").read()


def test_sunucu_suresi_arayuzden_kisa():
    js = open("static/js/app.js", encoding="utf-8").read()
    arayuz_ms = int(js.split("REQUEST_TIMEOUT_MS = ")[1].split(";")[0])
    assert ai_engine._deadline() < arayuz_ms / 1000


def test_bos_ayar_degeri_cokertmez(monkeypatch):
    monkeypatch.setenv("AI_TIMEOUT_SECONDS", "")
    monkeypatch.setenv("AI_MAX_ATTEMPTS", "abc")
    monkeypatch.setenv("MAX_UPLOAD_MB", "")
    try:
        yeni = importlib.reload(config)
        assert yeni.AI_TIMEOUT_SECONDS == 60.0
        assert yeni.AI_MAX_ATTEMPTS == 1
        assert yeni.MAX_UPLOAD_BYTES == 8 * 1024 * 1024
    finally:
        monkeypatch.undo()
        importlib.reload(config)


def test_sohbet_gecmisi_sinirli():
    gecmis = [{"rol": "user", "metin": "soru"}, {"rol": "assistant", "metin": "cevap"}] * 15
    r = client.post("/api/ask", json={"metin": SOZLESME, "soru": "Depozito ne olacak?", "gecmis": gecmis})
    assert r.status_code == 422


def test_sohbet_mesaji_cok_uzun_olamaz():
    gecmis = [{"rol": "user", "metin": "a" * 5000}]
    r = client.post("/api/ask", json={"metin": SOZLESME, "soru": "Depozito?", "gecmis": gecmis})
    assert r.status_code == 422


def test_gorunmez_karakterler_uzunluk_sayilmaz():
    r = client.post("/api/analyze", json={"metin": "​" * 60, "mod": "kural"})
    assert r.status_code == 422


def test_sozlesme_olmayan_metin_uyari_alir():
    tarif = "Kek için üç yumurta, bir su bardağı şeker ve iki su bardağı un karıştırılır. Fırında 40 dakika pişirilir."
    r = client.post("/api/analyze", json={"metin": tarif, "mod": "kural", "sozlesme_turu": "kira", "rol": "kiraci"})
    assert r.status_code == 200
    assert NOT_CONTRACT_MSG in r.json()["uyari"]


def test_gercek_sozlesme_uyari_almaz():
    r = client.post("/api/analyze", json={"metin": SOZLESME, "mod": "kural", "sozlesme_turu": "kira", "rol": "kiraci"})
    assert NOT_CONTRACT_MSG not in (r.json().get("uyari") or "")


def test_model_bulunamadi_mesaji_dogru_modeli_soyler():
    from google.genai import errors
    hata = errors.ClientError(404, {"error": {"message": "not found"}})
    mesaj = str(ai_engine._gemini_error(hata, "gemini-yedek-model"))
    assert "gemini-yedek-model" in mesaj
