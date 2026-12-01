import re
import secrets
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, or_, select
from datetime import timedelta
from sqlalchemy.orm import Session, joinedload, selectinload

from app.api.articles import _article_list
from app.core.dependencies import (
    get_current_user,
    get_staff_user,
    get_verified_provider,
)
from app.db.models.article import Article, ArticleStatus
from app.db.models.expert import ConsultationRequest, ConsultationStatus, Expert, ExpertAvailability, ExpertBadgeTier, ExpertStatus
from app.db.models.user import CustomUser
from app.db.models.verification import ExpertVouch, VerificationDocument
from app.db.schemas.common import PaginatedResponse
from app.db.schemas.experts import (
    ExpertApplicationRequest,
    ExpertApplicationResponse,
    ExpertListItem,
    ExpertListQuery,
    ExpertProfileResponse,
    ExpertProfileUpdateRequest,
    ExpertProfileUpdateResponse,
    ExpertPublicProfile,
    ExpertRead,
    ExpertVerificationRequest,
    ExpertVerificationResponse,
    ExpertVouchCreate,
    AvailabilityCreate,
    AvailabilityRead,
    ConsultationCreate,
    ConsultationRead,
)
from app.db.schemas.auth import MessageResponse
from app.db.session import get_db


router = APIRouter(prefix="/api/experts", tags=["experts"])
PAGE_SIZE = 20
_PRIVATE_DOCUMENTS = Path(__file__).resolve().parents[2] / "private_verification_documents"
_ALLOWED_DOCUMENT_TYPES = {"application/pdf", "image/jpeg", "image/png"}
_MAX_DOCUMENT_BYTES = 10 * 1024 * 1024
_PROFESSION_LABELS = {
    "doctor": "Doctor",
    "nurse": "Nurse",
    "lawyer": "Lawyer",
    "financial_advisor": "Financial Advisor",
    "other": "Other",
}
_BADGE_LABELS = {
    ExpertBadgeTier.VERIFIED.value: "Verified Expert",
    ExpertBadgeTier.CREDENTIALLED.value: "Credentialed Expert",
    ExpertBadgeTier.INSTITUTIONAL.value: "Institutional Expert",
}


def _display_profession(profession: str) -> str:
    return _PROFESSION_LABELS.get(profession, profession.replace("_", " ").title())


def _expert_read(expert: Expert) -> ExpertRead:
    return ExpertRead(
        id=expert.id,
        user_id=expert.user_id,
        profession=expert.profession,
        license_number=expert.license_number,
        license_issuer=expert.license_issuer,
        bio=expert.bio,
        expertise_areas=expert.expertise_areas,
        organization=expert.organization,
        location=expert.location,
        languages=expert.languages,
        consultation_methods=expert.consultation_methods,
        status=expert.status,
        badge_tier=expert.badge_tier,
        verified_by_id=expert.verified_by_id,
        verified_at=expert.verified_at,
        rejection_reason=expert.rejection_reason,
        slug=expert.slug,
        is_verified=expert.status == ExpertStatus.VERIFIED.value,
        created_at=expert.created_at,
        updated_at=expert.updated_at,
    )


def _expert_list_item(expert: Expert) -> ExpertListItem:
    published_count = sum(
        article.status == ArticleStatus.PUBLISHED.value
        for article in expert.user.articles
    )
    return ExpertListItem(
        id=expert.id,
        slug=expert.slug,
        name=" ".join(
            part for part in (expert.user.first_name, expert.user.last_name) if part
        )
        or expert.user.email,
        profile_image=expert.user.profile_image,
        profession=expert.profession,
        profession_display=_display_profession(expert.profession),
        bio=expert.bio,
        expertise_areas=expert.expertise_areas,
        organization=expert.organization,
        location=expert.location,
        languages=expert.languages,
        consultation_methods=expert.consultation_methods,
        badge_tier=expert.badge_tier,
        badge_display=_BADGE_LABELS.get(expert.badge_tier, expert.badge_tier.title()),
        article_count=published_count,
        verified_at=expert.verified_at,
    )


def _slug_base(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", normalized.lower()).strip("-")
    return slug or "expert"


def _unique_slug(db: Session, base: str) -> str:
    slug = base
    suffix = 2
    while db.scalar(select(Expert.id).where(Expert.slug == slug)) is not None:
        slug = f"{base}-{suffix}"
        suffix += 1
    return slug


@router.get("/", response_model=PaginatedResponse[ExpertListItem])
def list_experts(
    request: Request,
    query: ExpertListQuery = Depends(),
    db: Session = Depends(get_db),
) -> PaginatedResponse[ExpertListItem]:
    filters = [Expert.status == ExpertStatus.VERIFIED.value]
    if query.profession:
        filters.append(Expert.profession == query.profession)
    if query.search:
        term = f"%{query.search.strip()}%"
        filters.append(
            or_(
                Expert.profession.ilike(term),
                Expert.bio.ilike(term),
                Expert.expertise_areas.ilike(term),
                Expert.organization.ilike(term),
                Expert.location.ilike(term),
                CustomUser.first_name.ilike(term),
                CustomUser.last_name.ilike(term),
            )
        )
    count = db.scalar(
        select(func.count(Expert.id))
        .join(CustomUser, Expert.user_id == CustomUser.id)
        .where(*filters)
    ) or 0
    experts = db.scalars(
        select(Expert)
        .join(CustomUser, Expert.user_id == CustomUser.id)
        .options(joinedload(Expert.user).selectinload(CustomUser.articles))
        .where(*filters)
        .order_by(Expert.verified_at.desc(), Expert.id.desc())
        .offset((query.page - 1) * PAGE_SIZE)
        .limit(PAGE_SIZE)
    ).unique().all()
    return PaginatedResponse[ExpertListItem](
        count=count,
        next=(
            str(request.url.include_query_params(page=query.page + 1))
            if query.page * PAGE_SIZE < count
            else None
        ),
        previous=(
            str(request.url.include_query_params(page=query.page - 1))
            if query.page > 1 and count
            else None
        ),
        results=[_expert_list_item(expert) for expert in experts],
    )


@router.post(
    "/apply/",
    response_model=ExpertApplicationResponse,
    status_code=status.HTTP_201_CREATED,
)
def apply_as_expert(
    payload: ExpertApplicationRequest,
    user: CustomUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ExpertApplicationResponse:
    if db.scalar(select(Expert.id).where(Expert.user_id == user.id)) is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An expert application already exists for this account.",
        )

    name = " ".join(part for part in (user.first_name, user.last_name) if part)
    expert = Expert(
        user_id=user.id,
        profession=payload.profession.strip(),
        license_number=payload.license_number.strip(),
        license_issuer=payload.license_issuer.strip(),
        bio=payload.bio,
        expertise_areas=payload.expertise_areas,
        organization=payload.organization,
        location=payload.location,
        languages=payload.languages,
        consultation_methods=payload.consultation_methods,
        status=ExpertStatus.AWAITING_PAYMENT.value,
        badge_tier=ExpertBadgeTier.VERIFIED.value,
        slug=_unique_slug(db, _slug_base(name or payload.profession)),
    )
    db.add(expert)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(expert)
    return ExpertApplicationResponse(
        message="Expert application saved. Complete M-Pesa payment to submit it for review.",
        expert_id=expert.id,
    )


@router.post("/{expert_id}/documents/", status_code=status.HTTP_201_CREATED)
async def upload_verification_document(
    expert_id: int,
    file: UploadFile = File(...),
    user: CustomUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str | int]:
    expert = db.scalar(select(Expert).where(Expert.id == expert_id, Expert.user_id == user.id))
    if expert is None:
        raise HTTPException(status_code=404, detail="Expert application not found.")
    if expert.status == ExpertStatus.VERIFIED.value:
        raise HTTPException(status_code=400, detail="Verified applications cannot add review documents.")
    if file.content_type not in _ALLOWED_DOCUMENT_TYPES:
        raise HTTPException(status_code=400, detail="Upload a PDF, JPEG, or PNG document.")
    content = await file.read(_MAX_DOCUMENT_BYTES + 1)
    if not content or len(content) > _MAX_DOCUMENT_BYTES:
        raise HTTPException(status_code=413, detail="Each document must be smaller than 10 MB.")
    signatures = {
        "application/pdf": content.startswith(b"%PDF-"),
        "image/jpeg": content.startswith(b"\xff\xd8\xff"),
        "image/png": content.startswith(b"\x89PNG\r\n\x1a\n"),
    }
    if not signatures.get(file.content_type, False):
        raise HTTPException(status_code=400, detail="The file content does not match its document type.")
    key = secrets.token_hex(24)
    _PRIVATE_DOCUMENTS.mkdir(parents=True, exist_ok=True)
    document_path = (_PRIVATE_DOCUMENTS / key).resolve()
    private_root = _PRIVATE_DOCUMENTS.resolve()
    if private_root not in document_path.parents:
        raise HTTPException(status_code=500, detail="Could not prepare the verification document.")
    document_path.write_bytes(content)
    document = VerificationDocument(
        expert_id=expert.id,
        original_name=Path(file.filename or "document").name[:255],
        content_type=file.content_type,
        storage_key=key,
    )
    db.add(document)
    try:
        db.commit()
    except Exception:
        db.rollback()
        document_path.unlink(missing_ok=True)
        raise
    return {"status": "success", "document_id": document.id, "message": "Verification document uploaded."}


@router.get("/{expert_id}/documents/{document_id}/")
def download_verification_document(
    expert_id: int,
    document_id: int,
    staff_user: CustomUser = Depends(get_staff_user),
    db: Session = Depends(get_db),
) -> FileResponse:
    document = db.scalar(select(VerificationDocument).where(
        VerificationDocument.id == document_id,
        VerificationDocument.expert_id == expert_id,
    ))
    if document is None:
        raise HTTPException(status_code=404, detail="Verification document not found.")
    path = (_PRIVATE_DOCUMENTS / document.storage_key).resolve()
    private_root = _PRIVATE_DOCUMENTS.resolve()
    if private_root not in path.parents:
        raise HTTPException(status_code=404, detail="Verification document file is unavailable.")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Verification document file is unavailable.")
    return FileResponse(
        path,
        media_type=document.content_type,
        filename=document.original_name,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/{expert_id}/documents/")
def list_verification_documents(
    expert_id: int,
    staff_user: CustomUser = Depends(get_staff_user),
    db: Session = Depends(get_db),
) -> dict[str, list[dict[str, str | int]]]:
    documents = db.scalars(select(VerificationDocument).where(
        VerificationDocument.expert_id == expert_id,
    ).order_by(VerificationDocument.uploaded_at)).all()
    return {"documents": [{
        "id": document.id,
        "filename": document.original_name,
        "content_type": document.content_type,
        "uploaded_at": document.uploaded_at.isoformat(),
    } for document in documents]}


@router.post("/{expert_id}/vouches/", status_code=status.HTTP_201_CREATED)
def vouch_for_expert(
    expert_id: int,
    payload: ExpertVouchCreate,
    user: CustomUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str | int]:
    expert = db.get(Expert, expert_id)
    if expert is None:
        raise HTTPException(status_code=404, detail="Professional profile not found.")
    if expert.user_id == user.id:
        raise HTTPException(status_code=400, detail="You cannot vouch for your own profile.")
    relationship_type = payload.relationship_type.strip()
    note = payload.note.strip() if payload.note else None
    if not relationship_type:
        raise HTTPException(status_code=400, detail="Provide a relationship (up to 80 characters).")
    if db.scalar(select(ExpertVouch.id).where(ExpertVouch.expert_id == expert_id, ExpertVouch.vouched_by_id == user.id)):
        raise HTTPException(status_code=409, detail="You have already vouched for this professional.")
    vouch = ExpertVouch(expert_id=expert_id, vouched_by_id=user.id, relationship_type=relationship_type, note=note)
    db.add(vouch)
    db.commit()
    return {"status": "success", "vouch_id": vouch.id, "message": "Your vouch has been recorded."}


@router.get("/me/", response_model=ExpertProfileResponse)
def get_my_expert_profile(
    user: CustomUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ExpertProfileResponse:
    expert = db.scalar(select(Expert).where(Expert.user_id == user.id))
    if expert is None:
        raise HTTPException(status_code=404, detail="Expert profile not found.")
    return ExpertProfileResponse(expert=_expert_read(expert))


def _consultation_read(request: ConsultationRequest) -> ConsultationRead:
    expert_name = " ".join(part for part in (request.expert.user.first_name, request.expert.user.last_name) if part) or request.expert.user.email
    requester_name = " ".join(part for part in (request.requester.first_name, request.requester.last_name) if part) or request.requester.email
    return ConsultationRead(
        id=request.id,
        expert_id=request.expert_id,
        expert_name=expert_name,
        requester_id=request.requester_id,
        requester_name=requester_name,
        starts_at=request.starts_at,
        duration_minutes=request.duration_minutes,
        consultation_method=request.consultation_method,
        topic=request.topic,
        notes=request.notes,
        status=request.status,
        expert_note=request.expert_note,
        created_at=request.created_at,
    )


@router.get("/{slug}/availability/", response_model=list[AvailabilityRead])
def public_availability(slug: str, db: Session = Depends(get_db)) -> list[AvailabilityRead]:
    expert = db.scalar(select(Expert).where(Expert.slug == slug, Expert.status == ExpertStatus.VERIFIED.value))
    if expert is None:
        raise HTTPException(status_code=404, detail="Expert not found.")
    rows = db.scalars(
        select(ExpertAvailability)
        .where(ExpertAvailability.expert_id == expert.id, ExpertAvailability.is_active.is_(True))
        .order_by(ExpertAvailability.weekday, ExpertAvailability.start_time)
    ).all()
    return [AvailabilityRead.model_validate(row) for row in rows]


@router.get("/me/availability/", response_model=list[AvailabilityRead])
def get_my_availability(
    user: CustomUser = Depends(get_verified_provider),
    db: Session = Depends(get_db),
) -> list[AvailabilityRead]:
    expert = db.scalar(select(Expert).where(Expert.user_id == user.id))
    rows = db.scalars(
        select(ExpertAvailability)
        .where(ExpertAvailability.expert_id == expert.id)
        .order_by(ExpertAvailability.weekday, ExpertAvailability.start_time)
    ).all()
    return [AvailabilityRead.model_validate(row) for row in rows]


@router.post("/me/availability/", response_model=AvailabilityRead, status_code=status.HTTP_201_CREATED)
def add_my_availability(
    payload: AvailabilityCreate,
    user: CustomUser = Depends(get_verified_provider),
    db: Session = Depends(get_db),
) -> AvailabilityRead:
    expert = db.scalar(select(Expert).where(Expert.user_id == user.id))
    if db.scalar(
        select(ExpertAvailability.id).where(
            ExpertAvailability.expert_id == expert.id,
            ExpertAvailability.weekday == payload.weekday,
            ExpertAvailability.start_time == payload.start_time,
            ExpertAvailability.end_time == payload.end_time,
        )
    ):
        raise HTTPException(status_code=409, detail="This availability window already exists.")
    row = ExpertAvailability(
        expert_id=expert.id,
        weekday=payload.weekday,
        start_time=payload.start_time,
        end_time=payload.end_time,
        duration_minutes=payload.duration_minutes,
        timezone=payload.timezone,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return AvailabilityRead.model_validate(row)


@router.delete("/me/availability/{availability_id}/", response_model=dict)
def delete_my_availability(
    availability_id: int,
    user: CustomUser = Depends(get_verified_provider),
    db: Session = Depends(get_db),
) -> dict:
    expert = db.scalar(select(Expert).where(Expert.user_id == user.id))
    row = db.scalar(select(ExpertAvailability).where(ExpertAvailability.id == availability_id, ExpertAvailability.expert_id == expert.id))
    if row is None:
        raise HTTPException(status_code=404, detail="Availability window not found.")
    db.delete(row)
    db.commit()
    return {"status": "success", "message": "Availability window removed."}


@router.post("/consultations/", response_model=ConsultationRead, status_code=status.HTTP_201_CREATED)
def create_consultation(
    payload: ConsultationCreate,
    user: CustomUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConsultationRead:
    expert = db.get(Expert, payload.expert_id)
    if expert is None or expert.status != ExpertStatus.VERIFIED.value:
        raise HTTPException(status_code=404, detail="Verified expert not found.")
    if expert.user_id == user.id:
        raise HTTPException(status_code=400, detail="You cannot request a consultation with yourself.")
    starts_at = payload.starts_at
    if starts_at.tzinfo is None:
        starts_at = starts_at.replace(tzinfo=timezone.utc)
    if starts_at <= datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Consultation time must be in the future.")
    ends_at = starts_at + timedelta(minutes=payload.duration_minutes)
    overlapping = db.scalars(
        select(ConsultationRequest).where(
            ConsultationRequest.expert_id == expert.id,
            ConsultationRequest.status.in_(["pending", "confirmed"]),
            ConsultationRequest.starts_at < ends_at,
        )
    ).all()
    for existing in overlapping:
        existing_end = existing.starts_at + timedelta(minutes=existing.duration_minutes)
        if existing_end > starts_at:
            raise HTTPException(status_code=409, detail="This time overlaps an existing consultation request.")
    request = ConsultationRequest(
        expert_id=expert.id,
        requester_id=user.id,
        starts_at=starts_at,
        duration_minutes=payload.duration_minutes,
        consultation_method=payload.consultation_method.strip(),
        topic=payload.topic.strip(),
        notes=payload.notes.strip() if payload.notes else None,
        status=ConsultationStatus.PENDING.value,
    )
    db.add(request)
    db.commit()
    db.refresh(request)
    request.expert = expert
    request.requester = user
    return _consultation_read(request)


@router.get("/consultations/me/", response_model=list[ConsultationRead])
def my_consultations(
    user: CustomUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ConsultationRead]:
    expert = db.scalar(select(Expert).where(Expert.user_id == user.id))
    if expert is None:
        filters = ConsultationRequest.requester_id == user.id
    else:
        filters = or_(ConsultationRequest.requester_id == user.id, ConsultationRequest.expert_id == expert.id)
    rows = db.scalars(
        select(ConsultationRequest)
        .options(joinedload(ConsultationRequest.expert).joinedload(Expert.user), joinedload(ConsultationRequest.requester))
        .where(filters)
        .order_by(ConsultationRequest.starts_at.desc())
    ).unique().all()
    return [_consultation_read(row) for row in rows]


@router.patch("/consultations/{request_id}/{action}/", response_model=ConsultationRead)
def update_consultation_status(
    request_id: int,
    action: str,
    expert_note: str | None = None,
    user: CustomUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConsultationRead:
    if action not in {"confirm", "decline", "cancel", "complete"}:
        raise HTTPException(status_code=400, detail="Invalid consultation action.")
    request = db.scalar(
        select(ConsultationRequest)
        .options(joinedload(ConsultationRequest.expert).joinedload(Expert.user), joinedload(ConsultationRequest.requester))
        .where(ConsultationRequest.id == request_id)
    )
    if request is None:
        raise HTTPException(status_code=404, detail="Consultation request not found.")
    expert = db.get(Expert, request.expert_id)
    is_expert = expert is not None and expert.user_id == user.id
    is_requester = request.requester_id == user.id
    if action in {"confirm", "decline"} and not is_expert:
        raise HTTPException(status_code=403, detail="Only the expert can confirm or decline this request.")
    if action in {"cancel", "complete"} and not (is_expert or is_requester):
        raise HTTPException(status_code=403, detail="You cannot update this consultation request.")
    next_status = {
        "confirm": ConsultationStatus.CONFIRMED.value,
        "decline": ConsultationStatus.DECLINED.value,
        "cancel": ConsultationStatus.CANCELLED.value,
        "complete": ConsultationStatus.COMPLETED.value,
    }[action]
    request.status = next_status
    if expert_note is not None:
        request.expert_note = expert_note.strip() or None
    db.commit()
    db.refresh(request)
    return _consultation_read(request)


@router.put("/me/", response_model=ExpertProfileUpdateResponse)
def update_my_expert_profile(
    payload: ExpertProfileUpdateRequest,
    user: CustomUser = Depends(get_verified_provider),
    db: Session = Depends(get_db),
) -> ExpertProfileUpdateResponse:
    expert = db.scalar(select(Expert).where(Expert.user_id == user.id))
    if expert is None:
        raise HTTPException(status_code=404, detail="Expert profile not found.")
    for field in ("bio", "expertise_areas", "organization", "location", "languages", "consultation_methods"):
        if field in payload.model_fields_set:
            setattr(expert, field, getattr(payload, field))
    db.commit()
    db.refresh(expert)
    return ExpertProfileUpdateResponse(
        message="Expert profile updated.",
        expert=_expert_read(expert),
    )


@router.get("/staff/applications/")
def list_expert_applications(
    _staff: CustomUser = Depends(get_staff_user),
    db: Session = Depends(get_db),
) -> dict[str, list[dict]]:
    experts = db.scalars(
        select(Expert)
        .join(CustomUser, Expert.user_id == CustomUser.id)
        .options(joinedload(Expert.user))
        .where(Expert.status == ExpertStatus.PENDING.value)
        .order_by(Expert.created_at.desc(), Expert.id.desc())
    ).unique().all()
    return {
        "applications": [
            {
                "id": expert.id,
                "user_id": expert.user_id,
                "name": " ".join(
                    part for part in (expert.user.first_name, expert.user.last_name) if part
                ) or expert.user.email,
                "email": expert.user.email,
                "profession": expert.profession,
                "license_number": expert.license_number,
                "license_issuer": expert.license_issuer,
                "bio": expert.bio,
                "expertise_areas": expert.expertise_areas,
                "organization": expert.organization,
                "location": expert.location,
                "languages": expert.languages,
                "consultation_methods": expert.consultation_methods,
                "status": expert.status,
                "created_at": expert.created_at.isoformat(),
            }
            for expert in experts
        ]
    }


@router.patch("/{expert_id}/verify/", response_model=ExpertVerificationResponse)
def verify_expert(
    expert_id: int,
    payload: ExpertVerificationRequest,
    staff_user: CustomUser = Depends(get_staff_user),
    db: Session = Depends(get_db),
) -> ExpertVerificationResponse:
    expert = db.get(Expert, expert_id)
    if expert is None:
        raise HTTPException(status_code=404, detail="Expert application not found.")
    if expert.status == ExpertStatus.AWAITING_PAYMENT.value:
        raise HTTPException(status_code=409, detail="Verification payment is required before review.")
    if payload.status == ExpertStatus.VERIFIED.value and db.scalar(
        select(func.count(VerificationDocument.id)).where(VerificationDocument.expert_id == expert.id)
    ) == 0:
        raise HTTPException(status_code=400, detail="At least one supporting document is required before verification.")
    expert.status = payload.status
    expert.verified_by_id = staff_user.id
    expert.verified_at = (
        datetime.now(timezone.utc)
        if payload.status == ExpertStatus.VERIFIED.value
        else None
    )
    expert.rejection_reason = (
        payload.rejection_reason
        if payload.status == ExpertStatus.REJECTED.value
        else None
    )
    if payload.badge_tier is not None:
        expert.badge_tier = payload.badge_tier.value
    user = db.get(CustomUser, expert.user_id)
    user.is_provider = payload.status == ExpertStatus.VERIFIED.value
    db.commit()
    db.refresh(expert)
    return ExpertVerificationResponse(
        message="Expert verification updated.",
        expert=_expert_read(expert),
    )


@router.get("/{slug}/", response_model=ExpertPublicProfile)
def get_expert_profile(slug: str, db: Session = Depends(get_db)) -> ExpertPublicProfile:
    expert = db.scalar(
        select(Expert)
        .join(CustomUser, Expert.user_id == CustomUser.id)
        .options(
            joinedload(Expert.user).selectinload(CustomUser.articles).joinedload(Article.category),
        )
        .where(
            Expert.slug == slug,
            Expert.status == ExpertStatus.VERIFIED.value,
        )
    )
    if expert is None:
        raise HTTPException(status_code=404, detail="Expert not found.")

    published_articles = [
        article
        for article in expert.user.articles
        if article.status == ArticleStatus.PUBLISHED.value
    ]
    published_articles.sort(
        key=lambda article: (article.published_at is not None, article.published_at, article.id),
        reverse=True,
    )
    badge = _BADGE_LABELS.get(expert.badge_tier, expert.badge_tier.title())
    vouches = db.scalars(select(ExpertVouch).where(ExpertVouch.expert_id == expert.id).options(
        joinedload(ExpertVouch.vouched_by),
    ).order_by(ExpertVouch.created_at.desc())).all()
    return ExpertPublicProfile(
        id=expert.id,
        slug=expert.slug,
        name=" ".join(
            part
            for part in (expert.user.first_name, expert.user.last_name)
            if part
        )
        or expert.user.email,
        profile_image=expert.user.profile_image,
        profession=expert.profession,
        profession_display=_display_profession(expert.profession),
        bio=expert.bio,
        expertise_areas=expert.expertise_areas,
        organization=expert.organization,
        location=expert.location,
        languages=expert.languages,
        consultation_methods=expert.consultation_methods,
        badge_tier=expert.badge_tier,
        badge_display=badge,
        article_count=len(published_articles),
        verified_at=expert.verified_at,
        vouch_count=len(vouches),
        vouches=[{
            "name": " ".join(part for part in (v.vouched_by.first_name, v.vouched_by.last_name) if part) or "IN4 member",
            "relationship_type": v.relationship_type,
            "note": v.note,
            "created_at": v.created_at,
        } for v in vouches],
        articles=[_article_list(article) for article in published_articles],
    )
