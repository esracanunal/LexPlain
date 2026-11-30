"""API uç noktalarının testleri. Yapay zekâ çağrıları sahte (mock) yanıtla test edilir; internet gerekmez."""
import io
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import ai_engine, config
from app.main import app

client = TestClient(app)
SAMPLES = Path(__file__).resolve().parent.parent / "samples"
KIRA = (SAMPLES / "ornek_kira_sozlesmesi.txt").read_text(encoding="utf-8")


@pytest.fixture
def no_ai(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")
    monkeypatch.setattr(config, "AI_PROVIDER", "")


FAKE_REPORT = {
    "sozlesme_turu": "kira",
    "genel_ozet": "Sözleşmede kiracı aleyhine birçok madde var.",
    "bulgular": [
        {"madde_id": "m3", "risk": "yuksek", "kategori": "Depozito", "baslik": "Depozito fazla",
         "alinti": "4 (dört) aylık kira bedeli tutarında depozito",
         "sade": "4 aylık depozito isteniyor.", "neden": "Sınır 3 ay.", "oneri": "Düşürün.",
         "alternatif": "", "yasal_ref": "TBK_342", "gecerlilik": "gecersiz_olabilir"},
        {"madde_id": "m99", "risk": "yuksek", "kategori": "X", "baslik": "Olmayan madde",
         "alinti": "x", "sade": "", "neden": "", "oneri": "", "yasal_ref": "YOK", "gecerlilik": "belirsiz"},
        {"madde_id": "m5", "risk": "orta", "kategori": "Ceza", "baslik": "Uydurma alıntı",
         "alinti": "metinde olmayan bir cümle", "sade": "s", "neden": "n", "oneri": "o",
         "yasal_ref": "UYDURMA_KANUN", "gecerlilik": "gecersiz_olabilir"},
    ],
    "eksik_maddeler": [{"baslik": "Teslim tutanağı yok", "aciklama": "Ekleyin."}],
    "onemli_tarihler": [{"aciklama": "Yanlış biçim", "tarih": "01/09/2026"}],
    "sorulacak_sorular": ["Depozito nereye yatırılacak?"],
}


@pytest.fixture
def fake_ai(monkeypatch):
    """Yapay zekâ sağlayıcısını taklit eder (Gemini seçili); gönderilen istekleri kaydeder."""
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(config, "AI_PROVIDER", "")
    calls = []

    def fake_json(system, user, schema):
        calls.append({"system": system, "user": user, "schema": schema})
        return FAKE_REPORT

    def fake_text(system, messages):
        calls.append({"system": system, "messages": messages})
        return "Büyük onarımlar **ev sahibine** aittir [m6]."

    monkeypatch.setattr(ai_engine, "_json_call", fake_json)
    monkeypatch.setattr(ai_engine, "_text_call", fake_text)
    return calls


def test_health_and_meta(no_ai):
    health = client.get("/api/health").json()
    assert health["yapay_zeka"] is False and health["saglayici"] is None
    meta = client.get("/api/meta").json()
    assert "kira" in meta["sozlesme_turleri"] and ".pdf" in meta["dosya_turleri"]


def test_index_and_static_served():
    assert "LexPlain" in client.get("/").text
    assert client.get("/static/js/app.js").status_code == 200


def test_samples_endpoint():
    assert "KİRA" in client.get("/api/samples/kira").json()["metin"]
    assert client.get("/api/samples/yok").status_code == 422


def test_analyze_rule_mode(no_ai):
    res = client.post("/api/analyze", json={"metin": KIRA, "rol": "kiraci"})
    assert res.status_code == 200
    data = res.json()
    assert data["mod"] == "kural"
    assert data["sayilar"]["yuksek"] > 0
    assert all("_pos" not in f for f in data["bulgular"])


def test_analyze_validation_errors(no_ai):
    assert client.post("/api/analyze", json={"metin": "çok kısa"}).status_code == 422
    assert client.post("/api/analyze", json={"metin": KIRA, "rol": "hacker"}).status_code == 422
    assert client.post("/api/analyze", json={"metin": "a" * (config.MAX_TEXT_CHARS + 1)}).status_code == 413


def test_ai_requested_without_key_warns(no_ai):
    data = client.post("/api/analyze", json={"metin": KIRA, "mod": "ai"}).json()
    assert data["mod"] == "kural" and data["uyari"]


def test_analyze_with_ai_validates_model_output(fake_ai):
    data = client.post("/api/analyze", json={"metin": KIRA, "rol": "kiraci"}).json()
    assert data["mod"] == "ai"
    ai_findings = [f for f in data["bulgular"] if f["kaynak"] == "ai"]
    # m99 (olmayan madde) atılmalı
    assert {f["madde_id"] for f in ai_findings} == {"m3", "m5"}
    fake = next(f for f in ai_findings if f["madde_id"] == "m5")
    # uydurma kanun referansı silinmeli; doğrulanamayan alıntı için kaynak tahmin edilmemeli
    assert fake["yasal_dayanak"] is None
    assert fake["alinti"] == "" and fake["alinti_konum"] is None
    real = next(f for f in ai_findings if f["madde_id"] == "m3")
    k = real["alinti_konum"]
    assert data["metin"][k["start"]:k["end"]] == real["alinti"]
    assert "4 (dört) aylık kira bedeli tutarında depozito" in real["alinti"]
    # Kural motoru, yapay zekânın değinmediği maddeleri tamamlamalı
    assert any(f["kaynak"] == "kural" and f["madde_id"] == "m11" for f in data["bulgular"])
    # Yanlış biçimli tarih null olmalı
    assert all(d["tarih"] is None or len(d["tarih"]) == 10 for d in data["onemli_tarihler"])
    # Kişisel veri yapay zekâya gönderilmemeli
    sent = fake_ai[0]["user"]
    assert "10000000146" not in sent and "[TC_KIMLIK]" in sent
    # Şema madde kimliklerini ve kanun referanslarını sınırlamalı
    item = fake_ai[0]["schema"]["properties"]["bulgular"]["items"]["properties"]
    assert "m3" in item["madde_id"]["enum"] and "YOK" in item["yasal_ref"]["enum"]


def test_ai_failure_falls_back_to_rules(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")

    def boom(*args, **kwargs):
        raise ai_engine.AIError("Servis kapalı.")

    monkeypatch.setattr(ai_engine, "_json_call", boom)
    data = client.post("/api/analyze", json={"metin": KIRA}).json()
    assert data["mod"] == "kural" and "Ayrıntılı inceleme şu an tamamlanamadı" in data["uyari"]
    assert "Servis kapalı" not in data["uyari"]  # teknik ayrıntı kullanıcıya gösterilmez


def test_ask_with_ai(fake_ai):
    res = client.post("/api/ask", json={"metin": KIRA, "soru": "Kombi bozulursa kim öder?",
                                        "gecmis": [{"rol": "assistant", "metin": "merhaba"},
                                                   {"rol": "user", "metin": "selam"}]})
    data = res.json()
    assert data["mod"] == "ai" and data["ilgili_maddeler"] == ["m6"]
    assert "**" not in data["cevap"]
    msgs = fake_ai[-1]["messages"]
    assert msgs[0]["role"] == "user" and msgs[-1]["content"] == "Kombi bozulursa kim öder?"
    roles = [m["role"] for m in msgs]
    assert all(a != b for a, b in zip(roles, roles[1:]))  # roller sırayla


def test_ask_without_ai(no_ai):
    data = client.post("/api/ask", json={"metin": KIRA, "soru": "Kombi bozulursa kim öder?"}).json()
    assert data["mod"] == "kural" and data["ilgili_maddeler"][0] == "m6"


def test_upload_docx_and_pdf(no_ai):
    import docx

    d = docx.Document()
    for line in KIRA.splitlines():
        d.add_paragraph(line)
    buf = io.BytesIO()
    d.save(buf)
    res = client.post("/api/analyze-file", files={"dosya": ("kontrat.docx", buf.getvalue())}, data={"rol": "kiraci"})
    assert res.status_code == 200 and res.json()["dosya_adi"] == "kontrat.docx"

    # Metin içermeyen (taranmış gibi) PDF anlaşılır hata vermeli
    from pypdf import PdfWriter

    w = PdfWriter()
    w.add_blank_page(width=200, height=200)
    pdf = io.BytesIO()
    w.write(pdf)
    res = client.post("/api/analyze-file", files={"dosya": ("tarama.pdf", pdf.getvalue())})
    assert res.status_code == 422 and "taranmış" in res.json()["detail"]


def test_upload_rejects_bad_files(no_ai):
    assert client.post("/api/analyze-file", files={"dosya": ("virus.exe", b"MZ")}).status_code == 422
    res = client.post("/api/analyze-file", files={"dosya": ("foto.jpg", b"\xff\xd8")})
    assert res.status_code == 422 and "Fotoğraf" in res.json()["detail"]
    assert "GEMINI" not in res.json()["detail"]
    big = b"a" * (config.MAX_UPLOAD_BYTES + 10)
    assert client.post("/api/analyze-file", files={"dosya": ("buyuk.txt", big)}).status_code == 413


def test_api_employment_and_other(no_ai):
    is_text = (SAMPLES / "ornek_is_sozlesmesi.txt").read_text(encoding="utf-8")
    data = client.post("/api/analyze", json={"metin": is_text, "sozlesme_turu": "is", "rol": "calisan"}).json()
    assert data["sozlesme_turu_ad"] == "İş sözleşmesi" and data["sayilar"]["yuksek"] >= 3
    assert client.get("/api/samples/is").status_code == 200
    data = client.post("/api/analyze", json={"metin": KIRA, "sozlesme_turu": "diger", "rol": "taraf",
                                             "rol_aciklama": "Aracı kiralayan kişi"}).json()
    assert data["rol_ad"] == "Aracı kiralayan kişi"
    too_long = client.post("/api/analyze", json={"metin": KIRA, "rol_aciklama": "x" * 200})
    assert too_long.status_code == 422


def test_ai_prompt_includes_role_note(fake_ai):
    client.post("/api/analyze", json={"metin": KIRA, "sozlesme_turu": "diger", "rol": "taraf",
                                      "rol_aciklama": "Kursa kaydolan öğrenci"})
    assert "Kursa kaydolan öğrenci" in fake_ai[0]["user"]
