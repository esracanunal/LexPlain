"""Basit istek sınırı: aynı IP adresinden dakikada en fazla N istek.

Site yayına alındığında (ör. Render) yapay zekâ kotasının birkaç kişi tarafından tüketilmesini önler.
Sınırlar ortam değişkenleriyle açılır; değer verilmezse sınır yoktur (yerel geliştirme):
RATE_LIMIT_ANALYZE (analiz, dosya, karşılaştırma) ve RATE_LIMIT_ASK (soru-cevap).
"""
import os
import threading
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse

MESSAGE = "Çok sık istek gönderdiniz. Bir dakika bekleyip tekrar deneyin."
# Hangi adres hangi sınır grubuna giriyor
LIMITED_PATHS = {"/api/analyze": "analyze", "/api/analyze-file": "analyze", "/api/compare": "analyze", "/api/ask": "ask"}


def _limit(name: str) -> int:
    """Ortam değişkenindeki dakikalık sınır; boş ya da hatalıysa 0 (sınır yok)."""
    try:
        return max(0, int(os.getenv(name, "0") or 0))
    except ValueError:
        return 0


class RateLimiter:
    def __init__(self, per_minute: int, window: float = 60.0):
        self.per_minute = per_minute
        self.window = window
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        if not self.per_minute:
            return True  # sınır kapalı
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > self.window:
                hits.popleft()
            if len(hits) >= self.per_minute:
                return False
            hits.append(now)
            return True


def client_ip(request: Request) -> str:
    """Gerçek istemci adresi. Render gibi servisler isteği bir vekil sunucu üzerinden iletir."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "bilinmiyor"


def install(app) -> dict:
    """Uygulamaya istek sınırı ara katmanını ekler; sınırlayıcıları app.state.limiters'ta tutar."""
    limiters = {"analyze": RateLimiter(_limit("RATE_LIMIT_ANALYZE")), "ask": RateLimiter(_limit("RATE_LIMIT_ASK"))}
    app.state.limiters = limiters

    @app.middleware("http")
    async def rate_limit(request: Request, call_next):
        group = LIMITED_PATHS.get(request.url.path)
        if request.method == "POST" and group and not limiters[group].allow(client_ip(request)):
            return JSONResponse({"detail": MESSAGE}, status_code=429)
        return await call_next(request)

    return limiters
