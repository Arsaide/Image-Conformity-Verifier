"""FastAPI application: image verification service."""
import os
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app import schemas, verification
from app.database import get_db, init_db
from app.models import ReferenceImage, Verification

# --- Configuration ---
DATA_DIR = Path(os.getenv("DATA_DIR", "./data"))
REFERENCES_DIR = DATA_DIR / "references"
QUERIES_DIR = DATA_DIR / "queries"
ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tiff"}
MAX_FILE_SIZE = 20 * 1024 * 1024  # 20 MB

REFERENCES_DIR.mkdir(parents=True, exist_ok=True)
QUERIES_DIR.mkdir(parents=True, exist_ok=True)

# --- App setup ---
app = FastAPI(
    title="Image Conformity Verifier",
    description="Система верифікації відповідності зображень на основі перцептивних хешів.",
    version="1.0.0",
)

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


@app.on_event("startup")
def _startup() -> None:
    init_db()


# --- Helpers ---
def _validate_upload(upload: UploadFile) -> str:
    if not upload.filename:
        raise HTTPException(400, "Файл не надано")
    ext = Path(upload.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            400,
            f"Непідтримуваний формат '{ext}'. Дозволені: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )
    return ext


def _save_upload(upload: UploadFile, target_dir: Path, ext: str) -> Path:
    stored_name = f"{uuid.uuid4().hex}{ext}"
    target = target_dir / stored_name
    size = 0
    with target.open("wb") as out:
        while True:
            chunk = upload.file.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_FILE_SIZE:
                out.close()
                target.unlink(missing_ok=True)
                raise HTTPException(
                    413, f"Файл перевищує максимальний розмір {MAX_FILE_SIZE // (1024 * 1024)} МБ"
                )
            out.write(chunk)
    return target


def _verification_to_out(v: Verification) -> schemas.VerificationOut:
    return schemas.VerificationOut(
        id=v.id,
        reference_id=v.reference_id,
        reference_name=v.reference.name if v.reference else None,
        query_filename=v.query_filename,
        file_sha256=v.file_sha256,
        phash=v.phash,
        phash_distance=v.phash_distance,
        similarity=v.similarity,
        histogram_similarity=v.histogram_similarity,
        verdict=v.verdict,
        threshold=v.threshold,
        notes=v.notes,
        created_at=v.created_at,
    )


# --- Web UI ---
@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse("index.html", {"request": request})


# --- References API ---
@app.post(
    "/api/references",
    response_model=schemas.ReferenceImageOut,
    status_code=201,
    tags=["references"],
)
def create_reference(
    file: UploadFile = File(...),
    name: Optional[str] = Form(None),
    db: Session = Depends(get_db),
) -> schemas.ReferenceImageOut:
    """Завантажити еталонне зображення в систему."""
    ext = _validate_upload(file)
    ref_name = (name or Path(file.filename).stem).strip()
    if not ref_name:
        raise HTTPException(400, "Поле 'name' не може бути порожнім")

    existing = db.query(ReferenceImage).filter(ReferenceImage.name == ref_name).first()
    if existing:
        raise HTTPException(409, f"Еталон з ім'ям '{ref_name}' вже існує")

    target = _save_upload(file, REFERENCES_DIR, ext)
    try:
        fp = verification.compute_fingerprint(target)
    except Exception as exc:
        target.unlink(missing_ok=True)
        raise HTTPException(400, f"Не вдалося обробити зображення: {exc}") from exc

    ref = ReferenceImage(
        name=ref_name,
        original_filename=file.filename,
        stored_filename=target.name,
        file_sha256=fp.sha256,
        phash=fp.phash,
        dhash=fp.dhash,
        ahash=fp.ahash,
        width=fp.width,
        height=fp.height,
        size_bytes=fp.size_bytes,
    )
    db.add(ref)
    db.commit()
    db.refresh(ref)
    return schemas.ReferenceImageOut.model_validate(ref)


@app.get(
    "/api/references",
    response_model=list[schemas.ReferenceImageOut],
    tags=["references"],
)
def list_references(db: Session = Depends(get_db)) -> list[schemas.ReferenceImageOut]:
    refs = db.query(ReferenceImage).order_by(ReferenceImage.created_at.desc()).all()
    return [schemas.ReferenceImageOut.model_validate(r) for r in refs]


@app.get(
    "/api/references/{ref_id}",
    response_model=schemas.ReferenceImageOut,
    tags=["references"],
)
def get_reference(ref_id: int, db: Session = Depends(get_db)) -> schemas.ReferenceImageOut:
    ref = db.get(ReferenceImage, ref_id)
    if not ref:
        raise HTTPException(404, "Еталон не знайдено")
    return schemas.ReferenceImageOut.model_validate(ref)


@app.delete(
    "/api/references/{ref_id}",
    status_code=204,
    tags=["references"],
)
def delete_reference(ref_id: int, db: Session = Depends(get_db)) -> None:
    ref = db.get(ReferenceImage, ref_id)
    if not ref:
        raise HTTPException(404, "Еталон не знайдено")
    stored = REFERENCES_DIR / ref.stored_filename
    stored.unlink(missing_ok=True)
    db.delete(ref)
    db.commit()
    return None


# --- Verification API ---
@app.post(
    "/api/verify",
    response_model=schemas.VerifyResponse,
    tags=["verify"],
)
def verify_image(
    file: UploadFile = File(...),
    reference_id: Optional[int] = Form(None),
    threshold: float = Form(verification.DEFAULT_THRESHOLD),
    db: Session = Depends(get_db),
) -> schemas.VerifyResponse:
    """
    Верифікувати зображення. Якщо вказано reference_id — порівнює з конкретним еталоном.
    Інакше — порівнює з усіма еталонами, повертає всі результати + кращий збіг.
    """
    if not 0.0 <= threshold <= 1.0:
        raise HTTPException(400, "Поріг має бути в діапазоні [0.0, 1.0]")

    ext = _validate_upload(file)
    query_path = _save_upload(file, QUERIES_DIR, ext)

    try:
        query_fp = verification.compute_fingerprint(query_path)
    except Exception as exc:
        query_path.unlink(missing_ok=True)
        raise HTTPException(400, f"Не вдалося обробити зображення: {exc}") from exc

    # Pick references
    if reference_id is not None:
        ref = db.get(ReferenceImage, reference_id)
        if not ref:
            query_path.unlink(missing_ok=True)
            raise HTTPException(404, "Еталон не знайдено")
        references = [ref]
    else:
        references = db.query(ReferenceImage).all()

    if not references:
        query_path.unlink(missing_ok=True)
        raise HTTPException(404, "В системі немає жодного еталона для верифікації")

    matches: list[schemas.VerifyResultMatch] = []
    for ref in references:
        distance = verification.hamming_distance(query_fp.phash, ref.phash)
        similarity = verification.similarity_from_distance(distance)
        hist_sim = verification.histogram_similarity(
            query_path, REFERENCES_DIR / ref.stored_filename
        )
        sha_match = query_fp.sha256 == ref.file_sha256
        verdict_label = "MATCH" if sha_match else verification.verdict_for(similarity, threshold)

        matches.append(
            schemas.VerifyResultMatch(
                reference_id=ref.id,
                reference_name=ref.name,
                phash_distance=distance,
                similarity=similarity,
                histogram_similarity=hist_sim,
                sha256_match=sha_match,
                verdict=verdict_label,
            )
        )

    matches.sort(key=lambda m: m.similarity, reverse=True)
    best = matches[0] if matches else None

    # Persist single verification record for the best match (or first if reference_id was given)
    record_target = best if best else None
    if record_target is not None:
        record = Verification(
            reference_id=record_target.reference_id,
            query_filename=file.filename,
            stored_filename=query_path.name,
            file_sha256=query_fp.sha256,
            phash=query_fp.phash,
            phash_distance=record_target.phash_distance,
            similarity=record_target.similarity,
            histogram_similarity=record_target.histogram_similarity,
            verdict=record_target.verdict,
            threshold=threshold,
        )
        db.add(record)
        db.commit()

    return schemas.VerifyResponse(
        query_filename=file.filename,
        query_phash=query_fp.phash,
        query_sha256=query_fp.sha256,
        threshold=threshold,
        matches=matches,
        best_match=best,
    )


# --- History API ---
@app.get(
    "/api/history",
    response_model=list[schemas.VerificationOut],
    tags=["history"],
)
def list_history(
    limit: int = 50,
    db: Session = Depends(get_db),
) -> list[schemas.VerificationOut]:
    limit = max(1, min(limit, 500))
    records = (
        db.query(Verification)
        .order_by(Verification.created_at.desc())
        .limit(limit)
        .all()
    )
    return [_verification_to_out(v) for v in records]


@app.delete(
    "/api/history",
    status_code=204,
    tags=["history"],
)
def clear_history(db: Session = Depends(get_db)) -> None:
    """Видалити всю історію верифікацій (файли запитів теж)."""
    records = db.query(Verification).all()
    for rec in records:
        (QUERIES_DIR / rec.stored_filename).unlink(missing_ok=True)
        db.delete(rec)
    db.commit()
    return None


# --- Health ---
@app.get("/api/health", tags=["meta"])
def health() -> dict:
    return {"status": "ok", "time": datetime.utcnow().isoformat() + "Z"}
