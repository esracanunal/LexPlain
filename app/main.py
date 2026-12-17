"""LexPlain: FastAPI uygulaması.

Çalıştırma:  uvicorn app.main:app --reload
Arayüz:      http://127.0.0.1:8000
API belgesi: http://127.0.0.1:8000/docs
"""
import logging
import re
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, field_validator

from . import ai_engine, analyzer, config
from .extract import ExtractionError, SUPPORTED_EXT, extract_images, extract_text_with_notes
from .report import CONTRACT_TYPES, ROLES
from . import compare, ratelimit

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", datefmt="%H:%M:%S")

app = FastAPI(
    title="LexPlain API",
    description="Kira ve hizmet sözleşmelerindeki riskli maddeleri yapay zekâ ile sade Türkçeye çeviren servis.",
    version="1.0.0",
)
ratelimit.install(app)  # yalnızca RATE_LIMIT_* ayarları verilince devreye girer

STATIC_DIR = config.BASE_DIR / "static"
SAMPLES_DIR = config.BASE_DIR / "samples"

ContractType = Literal["otomatik", "kira", "hizmet", "is", "diger"]
Role = Literal["otomatik", "kiraci", "kiraya_veren", "musteri", "firma", "calisan", "isveren", "taraf"]
Mode = Literal["otomatik", "ai", "kural"]


class AnalyzeRequest(BaseModel):
    metin: str = Field(..., description="Sözleşme metni")
    sozlesme_turu: ContractType = "otomatik"
    rol: Role = "otomatik"
    rol_aciklama: str = Field("", max_length=120, description="'Diğer' türde kullanıcının kendi rol tanımı")
    mod: Mode = "otomatik"


class ChatTurn(BaseModel):
    rol: Literal["user", "assistant"]
    metin: str = Field(..., max_length=4000)


class AskRequest(BaseModel):
    metin: str
    soru: str = Field(..., min_length=2, max_length=1000)
    sozlesme_turu: ContractType = "otomatik"
    rol: Role = "otomatik"
    rol_aciklama: str = Field("", max_length=120)
    gecmis: list[ChatTurn] = Field(default_factory=list, max_length=20)

    @field_validator("soru", mode="before")
    @classmethod
    def _strip_question(cls, value):
        # Uzunluk sınırı, baştaki/sondaki boşluklar ve görünmez karakterler atıldıktan sonra uygulanır:
        # "   " gibi boş bir soru 422 döner.
        return _INVISIBLE.sub("", value).strip() if isinstance(value, str) else value


# Görünmez karakterler (sıfır genişlikli boşluk vb.) uzunluk sınırını aşmak için kullanılamasın.
_INVISIBLE = re.compile("[\u200b-\u200f\u2060\ufeff]")


def _check_text(text: str) -> str:
    text = _INVISIBLE.sub("", text or "").strip()
    if len(text) < config.MIN_TEXT_CHARS:
        raise HTTPException(422, "Metin çok kısa. Lütfen sözleşmenin tamamını yapıştırın.")
    if len(text) > config.MAX_TEXT_CHARS:
        raise HTTPException(413, f"Metin çok uzun (en fazla {config.MAX_TEXT_CHARS:,} karakter).".replace(",", "."))
    return text


@app.get("/api/health")
def health():
    return {"durum": "ok", "yapay_zeka": ai_engine.is_enabled(), "saglayici": ai_engine.provider_name(), "model": config.active_model()}


@app.get("/api/meta")
def meta():
    """Arayüzün ihtiyaç duyduğu seçenekler."""
    return {
        "sozlesme_turleri": CONTRACT_TYPES,
        "roller": ROLES,
        "dosya_turleri": sorted(SUPPORTED_EXT),
        "max_mb": config.MAX_UPLOAD_BYTES // (1024 * 1024),
        "yapay_zeka": ai_engine.is_enabled(),
        "saglayici": ai_engine.provider_name(),
    }


@app.post("/api/analyze")
def analyze(req: AnalyzeRequest):
    text = _check_text(req.metin)
    return analyzer.analyze(text, req.sozlesme_turu, req.rol, req.mod, req.rol_aciklama)


@app.post("/api/analyze-file")
async def analyze_file(
    dosya: list[UploadFile] = File(..., description="Tek dosya ya da birden fazla sayfa fotoğrafı"),
    sozlesme_turu: ContractType = Form("otomatik"),
    rol: Role = Form("otomatik"),
    mod: Mode = Form("otomatik"),
    rol_aciklama: str = Form("", max_length=120),
):
    files, total = [], 0
    for upload in dosya:
        data = await upload.read(config.MAX_UPLOAD_BYTES + 1)
        total += len(data)
        if total > config.MAX_UPLOAD_BYTES:
            raise HTTPException(413, f"Dosya çok büyük (toplam en fazla {config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB).")
        files.append((upload.filename or "", data))
    try:
        # Dosya okuma (PDF, OCR) ve analiz uzun sürebilir; ayrı iş parçacığında çalışır ki sunucu bu sırada
        # diğer isteklere cevap verebilsin (async fonksiyon içinde doğrudan çağrılırsa bütün site bekler).
        if len(files) == 1:
            text, notes = await run_in_threadpool(extract_text_with_notes, *files[0])
        else:
            text, notes = await run_in_threadpool(extract_images, files), []
    except ExtractionError as exc:
        raise HTTPException(422, str(exc)) from exc
    text = _check_text(text)
    result = await run_in_threadpool(analyzer.analyze, text, sozlesme_turu, rol, mod, rol_aciklama)
    result["dosya_adi"] = files[0][0] if len(files) == 1 else f"{len(files)} sayfa fotoğraf"
    if notes:
        # Okunamayan sayfalar sessizce atlanmaz; kullanıcı uyarı kutusunda görür.
        result["uyari"] = " ".join(notes + ([result["uyari"]] if result.get("uyari") else []))
    return result


class CompareRequest(BaseModel):
    eski_metin: str = Field(..., description="İlk taslak")
    yeni_metin: str = Field(..., description="Düzeltilmiş taslak")
    sozlesme_turu: ContractType = "otomatik"
    rol: Role = "otomatik"


@app.post("/api/compare")
def compare_drafts(req: CompareRequest):
    """İki taslağı karşılaştırır: değişen/eklenen/silinen maddeler ve risk değişimi."""
    old_text, new_text = _check_text(req.eski_metin), _check_text(req.yeni_metin)
    # Alakasız bir metin, ilk taslaktaki bütün riskleri "giderilmiş" göstermesin.
    if not analyzer.looks_like_contract(new_text):
        raise HTTPException(422, "Yapıştırdığınız metin bir sözleşmeye benzemiyor. Yeni taslağın tamamını yapıştırın.")
    return compare.compare(old_text, new_text, req.sozlesme_turu, req.rol)


@app.post("/api/ask")
def ask(req: AskRequest):
    text = _check_text(req.metin)
    history = [t.model_dump() for t in req.gecmis]
    return analyzer.answer_question(text, req.soru.strip(), req.sozlesme_turu, req.rol, history, req.rol_aciklama)


@app.get("/api/samples/{name}")
def sample(name: Literal["kira", "hizmet", "is"]):
    path = SAMPLES_DIR / f"ornek_{name}_sozlesmesi.txt"
    return {"metin": path.read_text(encoding="utf-8")}


# --- Ön yüz (saf HTML/CSS/JS) ---
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIR / "index.html")
