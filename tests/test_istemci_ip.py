"""İstek sınırı için istemci adresinin sahte X-Forwarded-For başlığıyla değiştirilememesi."""
from types import SimpleNamespace

from app.ratelimit import client_ip


def _istek(headers, host="10.0.0.5"):
    return SimpleNamespace(headers={k.lower(): v for k, v in headers.items()}, client=SimpleNamespace(host=host))


def test_cloudflare_basligi_tercih_edilir():
    r = _istek({"True-Client-IP": "85.105.10.20", "X-Forwarded-For": "1.1.1.1, 85.105.10.20, 10.1.2.3"})
    assert client_ip(r) == "85.105.10.20"


def test_sahte_ilk_deger_kullanilmaz():
    # İstemci "1.1.1.1" yazmış; Render gerçek adresi (176.88.30.40) ve kendi iç adresini sona eklemiş.
    r = _istek({"X-Forwarded-For": "1.1.1.1, 176.88.30.40, 10.1.2.3"})
    assert client_ip(r) == "176.88.30.40"


def test_her_istekte_farkli_sahte_adres_ayni_kisiyi_degistirmez():
    adresler = {client_ip(_istek({"X-Forwarded-For": f"5.5.5.{i}, 176.88.30.40"})) for i in range(10)}
    assert adresler == {"176.88.30.40"}


def test_gecersiz_baslik_yok_sayilir():
    assert client_ip(_istek({"True-Client-IP": "abc", "X-Forwarded-For": "xyz"}, host="127.0.0.1")) == "127.0.0.1"


def test_baslik_yoksa_baglanti_adresi():
    assert client_ip(_istek({}, host="127.0.0.1")) == "127.0.0.1"


def test_cf_connecting_ip_sahte_true_client_ip_ustune_tercih_edilir():
    # İstemci her istekte farklı bir True-Client-IP yazıyor; Cloudflare'in yazdığı CF-Connecting-IP değişmiyor.
    adresler = {client_ip(_istek({"True-Client-IP": f"5.5.5.{i}", "CF-Connecting-IP": "176.88.30.40"}))
                for i in range(10)}
    assert adresler == {"176.88.30.40"}
