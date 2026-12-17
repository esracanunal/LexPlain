"""Sohbet cevabında "[TBK_317]" gibi iç kimlikler değil, "TBK m. 317" görünmeli."""
import pytest

from app import ai_engine, knowledge
from app.splitter import split_clauses


@pytest.mark.parametrize("ham,beklenen", [
    ("Büyük onarımlar kiraya verene aittir [TBK_317].", "Büyük onarımlar kiraya verene aittir (TBK m. 317)."),
    ("Bkz. [TBK_325, TBK_346].", "Bkz. (TBK m. 325, TBK m. 346)."),
    ("Süre makul olmalıdır (TBK_325).", "Süre makul olmalıdır (TBK m. 325)."),
    ("İhbar süresi [IK_17].", "İhbar süresi (4857 sayılı İş Kanunu m. 17)."),
    ("Kiracı öder [m3] ve [m7].", "Kiracı öder [m3] ve [m7]."),
    ("Kiracı öder [m3, TBK_317].", "Kiracı öder [m3] (TBK m. 317)."),
    ("Uydurma atıf [TBK_9999].", "Uydurma atıf."),
])
def test_kanun_kimligi_okunur_yazilir(ham, beklenen):
    assert knowledge.humanize_refs(ham) == beklenen


def test_butun_kimlikler_okunur_hale_gelir():
    for kimlik in knowledge.legal_refs():
        assert "_" not in knowledge.humanize_refs(f"Dayanak [{kimlik}]")


def test_sohbet_cevabinda_kod_kalmaz(monkeypatch):
    monkeypatch.setattr(ai_engine, "_text_call", lambda system, messages: "Kiraya veren öder [m1] [TBK_317].")
    maddeler = split_clauses("Kombi arızasını kiraya veren giderir.")
    assert ai_engine.ask("Kombi?", maddeler, "kira", "kiraci", []) == "Kiraya veren öder [m1] (TBK m. 317)."
