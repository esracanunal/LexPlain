"""Basit istek sınırı: aynı IP adresinden dakikada en fazla N istek.

Site yayına alındığında (ör. Render) yapay zekâ kotasının birkaç kişi tarafından tüketilmesini önler.
Sınırlar ortam değişkenleriyle açılır; değer verilmezse sınır yoktur (yerel geliştirme):
RATE_LIMIT_ANALYZE (analiz, dosya, karşılaştırma) ve RATE_LIMIT_ASK (soru-cevap).
"""
import ipaddress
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


def _public_ip(value: str) -> str | None:
    """Geçerli ve özel ağa ait olmayan bir IP adresiyse adresi, değilse None döndürür."""
    try:
        ip = ipaddress.ip_address(value.strip())
    except ValueError:
        return None
    return None if (ip.is_private or ip.is_loopback or ip.is_link_local) else str(ip)


def client_ip(request: Request) -> str:
    """Gerçek istemci adresi.

    X-Forwarded-For başlığının İLK değeri istemcinin kendisi tarafından yazılabilir; Render'ın vekil
    sunucusu bu başlığı silmez, yalnızca sonuna ekler. İlk değere güvenmek, her istekte farklı bir
    adres yazarak sınırın aşılmasına izin verir. Bu yüzden sırasıyla:
    1. CF-Connecting-IP: Render'ın önündeki Cloudflare her istekte kendisi yazar; istemcinin gönderdiği değerin
       üzerine yazıldığı için değiştirilemez. True-Client-IP ise yalnızca bazı Cloudflare ayarlarında yazılır;
       yazılmadığı durumda istemcinin gönderdiği değer olduğu gibi geçebilir, bu yüzden ancak ikinci sırada bakılır.
    2. X-Forwarded-For listesinde SAĞDAN sola ilk genel (özel ağ dışı) adres: en yakın vekilin eklediği.
    3. Bağlantının kendi adresi (yerel geliştirme).
    """
    for header in ("cf-connecting-ip", "true-client-ip"):
        ip = _public_ip(request.headers.get(header, ""))
        if ip:
            return ip
    for part in reversed(request.headers.get("x-forwarded-for", "").split(",")):
        ip = _public_ip(part)
        if ip:
            return ip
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
