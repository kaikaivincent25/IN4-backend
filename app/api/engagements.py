from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.api.articles import _article_list
from app.core.dependencies import get_current_user, get_optional_user
from app.db.models.article import Article, ArticleStatus
from app.db.models.category import Category
from app.db.models.engagement import ArticleReadingProgress, ArticleStats, ReadingCollection, ReadingCollectionItem, ReadHistory, SavedArticle
from app.db.models.user import CustomUser
from app.db.schemas.common import PaginatedResponse
from app.db.schemas.engagements import (
    ArticleIdRequest,
    ArticleStatsRead,
    EngagementMessageResponse,
    EngagementResponse,
    ReadHistoryRead,
    SavedArticleRead,
    SavedCountResponse,
    SavedStatusResponse,
    TopicPreferencesRequest,
    TopicPreferencesResponse,
    RecommendationsResponse,
    CollectionArticleRequest,
    CollectionArticleRead,
    ReadingCollectionCreate,
    ReadingCollectionRead,
    ReadingProgressRead,
    ReadingProgressRequest,
)
from app.db.session import get_db


router = APIRouter(prefix="/api/engagements", tags=["engagements"])
PAGE_SIZE = 20


def _published_article(article_id: int, db: Session) -> Article:
    article = db.scalar(
        select(Article)
        .options(
            joinedload(Article.author).joinedload(CustomUser.expert_profile),
            joinedload(Article.category),
        )
        .where(
            Article.id == article_id,
            Article.status == ArticleStatus.PUBLISHED.value,
        )
    )
    if article is None:
        raise HTTPException(status_code=404, detail="Published article not found.")
    return article


def _sync_article_stats(article: Article, db: Session) -> ArticleStats:
    total_saves = db.scalar(
        select(func.count(SavedArticle.id)).where(SavedArticle.article_id == article.id)
    ) or 0
    total_reads = db.scalar(
        select(func.count(ReadHistory.id)).where(ReadHistory.article_id == article.id)
    ) or 0
    stats = db.scalar(
        select(ArticleStats)
        .where(ArticleStats.article_id == article.id)
        .with_for_update()
    )
    if stats is None:
        stats = ArticleStats(article_id=article.id)
        db.add(stats)
    stats.total_saves = total_saves
    stats.total_reads = total_reads
    stats.unique_readers = total_reads
    stats.engagement_score = total_saves + total_reads
    article.save_count = total_saves
    return stats


@router.post(
    "/saved/save/",
    response_model=EngagementResponse,
    status_code=status.HTTP_201_CREATED,
)
def save_article(
    payload: ArticleIdRequest,
    response: Response,
    user: CustomUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EngagementResponse:
    article = _published_article(payload.article_id, db)
    existing = db.scalar(
        select(SavedArticle).where(
            SavedArticle.user_id == user.id,
            SavedArticle.article_id == article.id,
        )
    )
    if existing is not None:
        response.status_code = status.HTTP_200_OK
        return EngagementResponse(
            status="info",
            message="Article is already saved.",
            saved_article=SavedArticleRead(
                id=existing.id,
                article=_article_list(article),
                saved_at=existing.saved_at,
            ),
        )

    saved = SavedArticle(user_id=user.id, article_id=article.id)
    db.add(saved)
    try:
        db.flush()
        _sync_article_stats(article, db)
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(
            select(SavedArticle).where(
                SavedArticle.user_id == user.id,
                SavedArticle.article_id == article.id,
            )
        )
        if existing is None:
            raise
        response.status_code = status.HTTP_200_OK
        saved = existing
    db.refresh(saved)
    return EngagementResponse(
        message="Article saved successfully.",
        saved_article=SavedArticleRead(
            id=saved.id,
            article=_article_list(article),
            saved_at=saved.saved_at,
        ),
    )


@router.post("/saved/unsave/", response_model=EngagementMessageResponse)
def unsave_article(
    payload: ArticleIdRequest,
    user: CustomUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EngagementMessageResponse:
    article = _published_article(payload.article_id, db)
    saved = db.scalar(
        select(SavedArticle)
        .where(
            SavedArticle.user_id == user.id,
            SavedArticle.article_id == article.id,
        )
        .with_for_update()
    )
    if saved is None:
        return EngagementMessageResponse(
            status="info",
            message="Article was not in the reading list.",
        )
    db.delete(saved)
    _sync_article_stats(article, db)
    db.commit()
    return EngagementMessageResponse(message="Article removed from the reading list.")


@router.get("/saved/", response_model=PaginatedResponse[SavedArticleRead])
def list_saved_articles(
    request: Request,
    page: int = 1,
    user: CustomUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaginatedResponse[SavedArticleRead]:
    if page < 1 or page > 10000:
        raise HTTPException(
            status_code=400,
            detail={"message": "Validation failed.", "errors": {"page": ["Page must be between 1 and 10000."]}},
        )
    filters = (
        SavedArticle.user_id == user.id,
        Article.status == ArticleStatus.PUBLISHED.value,
    )
    count = db.scalar(
        select(func.count(SavedArticle.id))
        .join(Article, SavedArticle.article_id == Article.id)
        .where(*filters)
    ) or 0
    records = db.scalars(
        select(SavedArticle)
        .join(Article, SavedArticle.article_id == Article.id)
        .options(
            joinedload(SavedArticle.article)
            .joinedload(Article.author)
            .joinedload(CustomUser.expert_profile),
            joinedload(SavedArticle.article).joinedload(Article.category),
        )
        .where(*filters)
        .order_by(SavedArticle.saved_at.desc(), SavedArticle.id.desc())
        .offset((page - 1) * PAGE_SIZE)
        .limit(PAGE_SIZE)
    ).unique().all()
    return PaginatedResponse[SavedArticleRead](
        count=count,
        next=(
            str(request.url.include_query_params(page=page + 1))
            if page * PAGE_SIZE < count
            else None
        ),
        previous=(
            str(request.url.include_query_params(page=page - 1))
            if page > 1 and count
            else None
        ),
        results=[
            SavedArticleRead(
                id=record.id,
                article=_article_list(record.article),
                saved_at=record.saved_at,
            )
            for record in records
        ],
    )


@router.get("/saved/count/", response_model=SavedCountResponse)
def saved_count(
    user: CustomUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SavedCountResponse:
    count = db.scalar(
        select(func.count(SavedArticle.id))
        .join(Article, SavedArticle.article_id == Article.id)
        .where(
            SavedArticle.user_id == user.id,
            Article.status == ArticleStatus.PUBLISHED.value,
        )
    ) or 0
    return SavedCountResponse(saved_count=count)


def _collection_read(collection: ReadingCollection, db: Session) -> ReadingCollectionRead:
    article_count = db.scalar(
        select(func.count(ReadingCollectionItem.id)).where(
            ReadingCollectionItem.collection_id == collection.id
        )
    ) or 0
    return ReadingCollectionRead(
        id=collection.id,
        name=collection.name,
        description=collection.description,
        article_count=article_count,
        created_at=collection.created_at,
        updated_at=collection.updated_at,
    )


@router.get("/collections/", response_model=list[ReadingCollectionRead])
def list_collections(
    user: CustomUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ReadingCollectionRead]:
    collections = db.scalars(
        select(ReadingCollection)
        .where(ReadingCollection.user_id == user.id)
        .order_by(ReadingCollection.updated_at.desc(), ReadingCollection.id.desc())
    ).all()
    return [_collection_read(collection, db) for collection in collections]


@router.post("/collections/", response_model=ReadingCollectionRead, status_code=status.HTTP_201_CREATED)
def create_collection(
    payload: ReadingCollectionCreate,
    user: CustomUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReadingCollectionRead:
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Collection name cannot be empty.")
    existing = db.scalar(
        select(ReadingCollection.id).where(
            ReadingCollection.user_id == user.id,
            func.lower(ReadingCollection.name) == name.lower(),
        )
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail="A collection with this name already exists.")
    collection = ReadingCollection(
        user_id=user.id,
        name=name,
        description=payload.description.strip() if payload.description else None,
    )
    db.add(collection)
    db.commit()
    db.refresh(collection)
    return _collection_read(collection, db)


@router.delete("/collections/{collection_id}/", response_model=EngagementMessageResponse)
def delete_collection(
    collection_id: int,
    user: CustomUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EngagementMessageResponse:
    collection = db.scalar(
        select(ReadingCollection).where(
            ReadingCollection.id == collection_id,
            ReadingCollection.user_id == user.id,
        )
    )
    if collection is None:
        raise HTTPException(status_code=404, detail="Reading collection not found.")
    db.delete(collection)
    db.commit()
    return EngagementMessageResponse(message="Reading collection deleted.")


@router.get("/collections/{collection_id}/articles/", response_model=list[CollectionArticleRead])
def list_collection_articles(
    collection_id: int,
    user: CustomUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CollectionArticleRead]:
    collection = db.scalar(
        select(ReadingCollection).where(
            ReadingCollection.id == collection_id,
            ReadingCollection.user_id == user.id,
        )
    )
    if collection is None:
        raise HTTPException(status_code=404, detail="Reading collection not found.")
    items = db.scalars(
        select(ReadingCollectionItem)
        .options(
            joinedload(ReadingCollectionItem.article)
            .joinedload(Article.author)
            .joinedload(CustomUser.expert_profile),
            joinedload(ReadingCollectionItem.article).joinedload(Article.category),
        )
        .where(ReadingCollectionItem.collection_id == collection.id)
        .order_by(ReadingCollectionItem.added_at.desc(), ReadingCollectionItem.id.desc())
    ).unique().all()
    return [
        CollectionArticleRead(
            id=item.id,
            article=_article_list(item.article),
            added_at=item.added_at,
        )
        for item in items
        if item.article.status == ArticleStatus.PUBLISHED.value
    ]


@router.post("/collections/{collection_id}/articles/", response_model=CollectionArticleRead, status_code=status.HTTP_201_CREATED)
def add_collection_article(
    collection_id: int,
    payload: CollectionArticleRequest,
    user: CustomUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CollectionArticleRead:
    collection = db.scalar(
        select(ReadingCollection).where(
            ReadingCollection.id == collection_id,
            ReadingCollection.user_id == user.id,
        )
    )
    if collection is None:
        raise HTTPException(status_code=404, detail="Reading collection not found.")
    article = _published_article(payload.article_id, db)
    existing = db.scalar(
        select(ReadingCollectionItem).where(
            ReadingCollectionItem.collection_id == collection.id,
            ReadingCollectionItem.article_id == article.id,
        )
    )
    if existing is not None:
        return CollectionArticleRead(
            id=existing.id,
            article=_article_list(article),
            added_at=existing.added_at,
        )
    item = ReadingCollectionItem(collection_id=collection.id, article_id=article.id)
    db.add(item)
    collection.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(item)
    return CollectionArticleRead(
        id=item.id,
        article=_article_list(article),
        added_at=item.added_at,
    )


@router.delete("/collections/{collection_id}/articles/{article_id}/", response_model=EngagementMessageResponse)
def remove_collection_article(
    collection_id: int,
    article_id: int,
    user: CustomUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EngagementMessageResponse:
    collection = db.scalar(
        select(ReadingCollection).where(
            ReadingCollection.id == collection_id,
            ReadingCollection.user_id == user.id,
        )
    )
    if collection is None:
        raise HTTPException(status_code=404, detail="Reading collection not found.")
    item = db.scalar(
        select(ReadingCollectionItem).where(
            ReadingCollectionItem.collection_id == collection.id,
            ReadingCollectionItem.article_id == article_id,
        )
    )
    if item is None:
        return EngagementMessageResponse(status="info", message="Article was not in this collection.")
    db.delete(item)
    db.commit()
    return EngagementMessageResponse(message="Article removed from the collection.")


@router.put("/progress/", response_model=ReadingProgressRead)
def update_reading_progress(
    payload: ReadingProgressRequest,
    user: CustomUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReadingProgressRead:
    article = _published_article(payload.article_id, db)
    progress = db.scalar(
        select(ArticleReadingProgress).where(
            ArticleReadingProgress.user_id == user.id,
            ArticleReadingProgress.article_id == article.id,
        )
    )
    percent = max(0, min(100, payload.progress_percent))
    if progress is None:
        progress = ArticleReadingProgress(
            user_id=user.id,
            article_id=article.id,
            progress_percent=percent,
            completed=percent >= 100,
        )
        db.add(progress)
    else:
        progress.progress_percent = max(progress.progress_percent, percent)
        progress.completed = progress.completed or percent >= 100
    db.commit()
    db.refresh(progress)
    return ReadingProgressRead(
        article_id=article.id,
        progress_percent=progress.progress_percent,
        completed=progress.completed,
        updated_at=progress.updated_at,
    )


@router.get("/progress/{article_id}/", response_model=ReadingProgressRead)
def get_reading_progress(
    article_id: int,
    user: CustomUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReadingProgressRead:
    article = _published_article(article_id, db)
    progress = db.scalar(
        select(ArticleReadingProgress).where(
            ArticleReadingProgress.user_id == user.id,
            ArticleReadingProgress.article_id == article.id,
        )
    )
    if progress is None:
        return ReadingProgressRead(
            article_id=article.id,
            progress_percent=0,
            completed=False,
            updated_at=datetime.now(timezone.utc),
        )
    return ReadingProgressRead(
        article_id=article.id,
        progress_percent=progress.progress_percent,
        completed=progress.completed,
        updated_at=progress.updated_at,
    )


@router.get("/preferences/topics/", response_model=TopicPreferencesResponse)
def get_topic_preferences(
    user: CustomUser = Depends(get_current_user),
) -> TopicPreferencesResponse:
    return TopicPreferencesResponse(category_slugs=user.topic_preferences or [])


@router.put("/preferences/topics/", response_model=TopicPreferencesResponse)
def update_topic_preferences(
    payload: TopicPreferencesRequest,
    user: CustomUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TopicPreferencesResponse:
    valid_slugs = set(
        db.scalars(
            select(Category.slug).where(Category.is_active.is_(True), Category.slug.in_(payload.category_slugs))
        ).all()
    )
    slugs = [slug for slug in payload.category_slugs if slug in valid_slugs]
    user.topic_preferences = list(dict.fromkeys(slugs))
    db.commit()
    db.refresh(user)
    return TopicPreferencesResponse(category_slugs=user.topic_preferences)


@router.get("/recommendations/", response_model=RecommendationsResponse)
def recommendations(
    user: CustomUser | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> RecommendationsResponse:
    article_query = (
        select(Article)
        .options(
            joinedload(Article.author).joinedload(CustomUser.expert_profile),
            joinedload(Article.category),
        )
        .where(Article.status == ArticleStatus.PUBLISHED.value)
    )

    category_scores: dict[str, int] = {}
    excluded_ids: set[int] = set()
    source = "popular"
    reason = "Popular and recently published stories from across IN4."

    if user is not None:
        preferred = user.topic_preferences or []
        for slug in preferred:
            category_scores[slug] = category_scores.get(slug, 0) + 8
        if preferred:
            source = "topics"
            reason = "Picked for the topics you selected."

        saved_category_rows = db.execute(
            select(Category.slug)
            .join(Article, Article.category_id == Category.id)
            .join(SavedArticle, SavedArticle.article_id == Article.id)
            .where(SavedArticle.user_id == user.id)
        ).scalars().all()
        for slug in saved_category_rows:
            category_scores[slug] = category_scores.get(slug, 0) + 3

        history_category_rows = db.execute(
            select(Category.slug)
            .join(Article, Article.category_id == Category.id)
            .join(ReadHistory, ReadHistory.article_id == Article.id)
            .where(ReadHistory.user_id == user.id)
        ).scalars().all()
        for slug in history_category_rows:
            category_scores[slug] = category_scores.get(slug, 0) + 2

        excluded_ids.update(
            db.scalars(select(SavedArticle.article_id).where(SavedArticle.user_id == user.id)).all()
        )
        excluded_ids.update(
            db.scalars(select(ReadHistory.article_id).where(ReadHistory.user_id == user.id)).all()
        )
        if category_scores and not preferred:
            source = "history"
            reason = "Selected from the topics you have read or saved."

    if excluded_ids:
        article_query = article_query.where(Article.id.not_in(excluded_ids))

    candidates = db.scalars(
        article_query.order_by(
            Article.published_at.desc(),
            Article.save_count.desc(),
            Article.view_count.desc(),
            Article.id.desc(),
        ).limit(60)
    ).unique().all()

    def score(article: Article) -> tuple[int, float]:
        return (
            category_scores.get(article.category.slug, 0)
            + article.save_count
            + article.view_count // 10,
            article.published_at.timestamp() if article.published_at else 0,
        )

    candidates.sort(key=lambda article: score(article), reverse=True)
    results = [_article_list(article) for article in candidates[:6]]
    headline = "Recommended for you" if user is not None and category_scores else "Worth reading"
    return RecommendationsResponse(headline=headline, reason=reason, results=results)


@router.get("/saved/check/", response_model=SavedStatusResponse)
def check_saved(
    article_id: int,
    user: CustomUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SavedStatusResponse:
    article = _published_article(article_id, db)
    exists = db.scalar(
        select(SavedArticle.id).where(
            SavedArticle.user_id == user.id,
            SavedArticle.article_id == article.id,
        )
    )
    return SavedStatusResponse(is_saved=exists is not None)


@router.post(
    "/history/record/",
    response_model=EngagementMessageResponse,
    status_code=status.HTTP_201_CREATED,
)
def record_read(
    payload: ArticleIdRequest,
    user: CustomUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EngagementMessageResponse:
    article = _published_article(payload.article_id, db)
    history = db.scalar(
        select(ReadHistory)
        .where(
            ReadHistory.user_id == user.id,
            ReadHistory.article_id == article.id,
        )
        .with_for_update()
    )
    created = history is None
    now = datetime.now(timezone.utc)
    if created:
        history = ReadHistory(
            user_id=user.id,
            article_id=article.id,
            read_at=now,
        )
        db.add(history)
        db.flush()
    else:
        history.read_at = now
    _sync_article_stats(article, db)
    db.commit()
    return EngagementMessageResponse(
        message="Read history recorded." if created else "Read history updated."
    )


@router.get("/history/", response_model=PaginatedResponse[ReadHistoryRead])
def list_read_history(
    request: Request,
    page: int = 1,
    user: CustomUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaginatedResponse[ReadHistoryRead]:
    if page < 1 or page > 10000:
        raise HTTPException(
            status_code=400,
            detail={"message": "Validation failed.", "errors": {"page": ["Page must be between 1 and 10000."]}},
        )
    filters = (
        ReadHistory.user_id == user.id,
        Article.status == ArticleStatus.PUBLISHED.value,
    )
    count = db.scalar(
        select(func.count(ReadHistory.id))
        .join(Article, ReadHistory.article_id == Article.id)
        .where(*filters)
    ) or 0
    records = db.scalars(
        select(ReadHistory)
        .join(Article, ReadHistory.article_id == Article.id)
        .options(
            joinedload(ReadHistory.article)
            .joinedload(Article.author)
            .joinedload(CustomUser.expert_profile),
            joinedload(ReadHistory.article).joinedload(Article.category),
        )
        .where(*filters)
        .order_by(ReadHistory.read_at.desc(), ReadHistory.id.desc())
        .offset((page - 1) * PAGE_SIZE)
        .limit(PAGE_SIZE)
    ).unique().all()
    return PaginatedResponse[ReadHistoryRead](
        count=count,
        next=(
            str(request.url.include_query_params(page=page + 1))
            if page * PAGE_SIZE < count
            else None
        ),
        previous=(
            str(request.url.include_query_params(page=page - 1))
            if page > 1 and count
            else None
        ),
        results=[
            ReadHistoryRead(
                id=record.id,
                article=_article_list(record.article),
                read_at=record.read_at,
            )
            for record in records
        ],
    )


@router.get("/stats/", response_model=PaginatedResponse[ArticleStatsRead])
def list_public_stats(
    request: Request,
    page: int = 1,
    db: Session = Depends(get_db),
) -> PaginatedResponse[ArticleStatsRead]:
    if page < 1 or page > 10000:
        raise HTTPException(
            status_code=400,
            detail={"message": "Validation failed.", "errors": {"page": ["Page must be between 1 and 10000."]}},
        )
    filters = Article.status == ArticleStatus.PUBLISHED.value
    count = db.scalar(
        select(func.count(ArticleStats.id))
        .join(Article, ArticleStats.article_id == Article.id)
        .where(filters)
    ) or 0
    stats = db.scalars(
        select(ArticleStats)
        .join(Article, ArticleStats.article_id == Article.id)
        .where(filters)
        .order_by(ArticleStats.engagement_score.desc(), ArticleStats.article_id)
        .offset((page - 1) * PAGE_SIZE)
        .limit(PAGE_SIZE)
    ).all()
    return PaginatedResponse[ArticleStatsRead](
        count=count,
        next=(
            str(request.url.include_query_params(page=page + 1))
            if page * PAGE_SIZE < count
            else None
        ),
        previous=(
            str(request.url.include_query_params(page=page - 1))
            if page > 1 and count
            else None
        ),
        results=[ArticleStatsRead.model_validate(row) for row in stats],
    )


@router.get("/stats/{article_id}/", response_model=ArticleStatsRead)
def get_public_stats(
    article_id: int,
    db: Session = Depends(get_db),
) -> ArticleStatsRead:
    stats = db.scalar(
        select(ArticleStats)
        .join(Article, ArticleStats.article_id == Article.id)
        .where(
            ArticleStats.article_id == article_id,
            Article.status == ArticleStatus.PUBLISHED.value,
        )
    )
    if stats is None:
        raise HTTPException(status_code=404, detail="Article statistics not found.")
    return ArticleStatsRead.model_validate(stats)
