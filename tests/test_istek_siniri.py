"""Özellik: IP başına istek sınırı (yayına alma öncesi)."""
from collections import defaultdict, deque

from fastapi.testclient import TestClient

from app import main
from app.ratelimit import MESSAGE, RateLimiter

SOZLESME = open("samples/ornek_kira_sozlesmesi.txt", encoding="utf-8").read()


def test_sinir_kapaliyken_hep_izin_verir():
    limiter = RateLimiter(0)
    assert all(limiter.allow("1.2.3.4") for _ in range(100))


def test_dakikada_n_istek():
    limiter = RateLimiter(5)
    assert [limiter.allow("1.2.3.4") for _ in range(6)] == [True] * 5 + [False]
    assert limiter.allow("5.6.7.8")  # başka adres etkilenmez


def test_api_altinci_istekte_429(monkeypatch):
    limiter = main.app.state.limiters["analyze"]
    monkeypatch.setattr(limiter, "per_minute", 5)
    monkeypatch.setattr(limiter, "_hits", defaultdict(deque))
    client = TestClient(main.app)
    istek = {"metin": SOZLESME, "mod": "kural", "sozlesme_turu": "kira", "rol": "kiraci"}
    kodlar = [client.post("/api/analyze", json=istek, headers={"X-Forwarded-For": "9.9.9.9"}).status_code
              for _ in range(6)]
    assert kodlar == [200] * 5 + [429]
    r = client.post("/api/analyze", json=istek, headers={"X-Forwarded-For": "9.9.9.9"})
    assert r.json()["detail"] == MESSAGE
