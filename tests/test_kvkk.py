"""Issue: KVKK maskeleme eksikleri."""
import pytest

from app import ai_engine, analyzer
from app.privacy import mask_personal_data

SOZLESME = open("samples/ornek_kira_sozlesmesi.txt", encoding="utf-8").read()


@pytest.mark.parametrize("girdi,etiket", [
    ("Sabit hat: 0212 555 44 33", "[TELEFON]"),
    ("İş: (0312) 444 55 66", "[TELEFON]"),
    ("Cep: 0532.123.45.67", "[TELEFON]"),
    ("Cep: 0532 123 45 67", "[TELEFON]"),
    ("TC: 123 456 789 50", "[TC_KIMLIK]"),
    ("TC: 12345678950", "[TC_KIMLIK]"),
    ("IBAN: TR33-0006-1005-1978-6457-8413-26", "[IBAN]"),
    ("IBAN: TR33 0006 1005 1978 6457 8413 26", "[IBAN]"),
])
def test_kisisel_veri_maskelenir(girdi, etiket):
    maskeli, _ = mask_personal_data(girdi)
    assert etiket in maskeli
    assert not any(ch.isdigit() for ch in maskeli.split(":", 1)[1].replace(etiket, ""))


@pytest.mark.parametrize("metin", [
    "Kira bedeli 15.000 TL olup her ayın 5'inde ödenir.",
    "Başlangıç tarihi 01.09.2026, süresi 12 aydır.",
    "Depozito 2 aylık kira tutarı olan 30.000 TL'dir.",
])
def test_tutar_ve_tarih_maskelenmez(metin):
    assert mask_personal_data(metin)[0] == metin


def test_sohbet_sorusu_ve_gecmisi_maskelenir(monkeypatch):
    gonderilen = {}

    def sahte_ask(question, clauses, ctype, role, history, role_note=""):
        gonderilen["soru"] = question
        gonderilen["gecmis"] = history
        return "Cevap."

    monkeypatch.setattr(ai_engine, "is_enabled", lambda: True)
    monkeypatch.setattr(ai_engine, "ask", sahte_ask)
    gecmis = [{"rol": "user", "metin": "IBAN'ım TR330006100519786457841326"},
              {"rol": "assistant", "metin": "Tamam."}]
    analyzer.answer_question(SOZLESME, "TC numaram 10000000146 ve telefonum 0532 123 45 67, ne yapmalıyım?",
                             "kira", "kiraci", gecmis)
    toplam = gonderilen["soru"] + " ".join(t["metin"] for t in gonderilen["gecmis"])
    for veri in ("10000000146", "0532 123 45 67", "TR330006100519786457841326"):
        assert veri not in toplam


def test_gizlilik_notu_fotograflari_acikliyor():
    html = open("static/index.html", encoding="utf-8").read()
    assert "Fotoğraf" in html and "yapay zekâ hizmet" in html
