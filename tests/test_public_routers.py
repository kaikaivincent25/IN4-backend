from collections.abc import Iterator
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Article, Category, CategoryTemplate, CustomUser, Expert
from app.db.models.expert import ExpertAvailability
from app.db.models.community import Conversation, ConversationMessage
from app.core.security import create_token
from sqlalchemy import select
from app.db.session import Base, get_db
from app.main import app


@pytest.fixture()
def client() -> Iterator[TestClient]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    with test_session() as db:
        user = CustomUser(
            email="expert@example.com",
            password="unused-test-hash",
            first_name="Ari",
            last_name="Example",
            is_provider=True,
        )
        category = Category(
            name="Health",
            slug="health",
            description="Health information",
            content_type="medical",
            icon_name="heart",
            color_code="#ff0000",
            order=1,
            is_active=True,
        )
        inactive_category = Category(
            name="Inactive",
            slug="inactive",
            content_type="general",
            order=2,
            is_active=False,
        )
        db.add_all([user, category, inactive_category])
        db.flush()
        db.add_all(
            [
                CategoryTemplate(category_id=category.id, template_json={"sections": ["summary"]}),
                Expert(
                    user_id=user.id,
                    profession="doctor",
                    status="verified",
                    slug="ari-example",
                ),
            ]
        )
        db.flush()
        db.add_all(
            [
                Article(
                    author_id=user.id,
                    category_id=category.id,
                    title="A published article",
                    summary="An informative published article summary.",
                    body="Health information " * 20,
                    status="published",
                    slug="published-article",
                    reading_time=2,
                    view_count=0,
                    save_count=3,
                    published_at=datetime(2026, 10, 16, tzinfo=timezone.utc),
                ),
                Article(
                    author_id=user.id,
                    category_id=category.id,
                    title="A draft article",
                    summary="This article must stay private.",
                    body="Draft content " * 20,
                    status="draft",
                    slug="draft-article",
                    reading_time=1,
                    view_count=0,
                    save_count=0,
                ),
            ]
        )
        db.commit()

    def override_get_db() -> Iterator[Session]:
        with test_session() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_db, None)
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_category_routes_return_active_categories_and_template(client: TestClient) -> None:
    categories = client.get("/api/categories/")

    assert categories.status_code == 200
    assert [item["slug"] for item in categories.json()] == ["health"]
    assert categories.json()[0]["content_type_display"] == "Medical"

    category = client.get("/api/categories/health/")
    assert category.status_code == 200
    assert category.json()["template"] == {"sections": ["summary"]}


def test_category_route_returns_documented_not_found_shape(client: TestClient) -> None:
    response = client.get("/api/categories/missing/")

    assert response.status_code == 404
    assert response.json()["message"] == "Category not found."


def test_article_list_is_paginated_and_hides_unpublished_articles(client: TestClient) -> None:
    response = client.get("/api/articles/")

    assert response.status_code == 200
    assert response.json()["count"] == 1
    assert [item["slug"] for item in response.json()["results"]] == ["published-article"]
    assert response.json()["results"][0]["author_name"] == "Ari Example"


def test_article_filters_search_by_category_and_verified_profession(client: TestClient) -> None:
    response = client.get(
        "/api/articles/?category=health&profession=doctor&search=informative"
    )

    assert response.status_code == 200
    assert response.json()["count"] == 1


def test_article_detail_increments_views_and_includes_nested_author(client: TestClient) -> None:
    response = client.get("/api/articles/published-article/")

    assert response.status_code == 200
    assert response.json()["view_count"] == 1
    assert response.json()["author"]["expert_profile"]["profession"] == "doctor"
    assert response.json()["is_author"] is False


def test_article_list_rejects_invalid_pagination_as_contract_validation_error(
    client: TestClient,
) -> None:
    response = client.get("/api/articles/?page=0")

    assert response.status_code == 400
    assert response.json()["status"] == "error"
    assert "page" in response.json()["errors"]


def test_article_detail_does_not_expose_unpublished_articles(client: TestClient) -> None:
    response = client.get("/api/articles/draft-article/")

    assert response.status_code == 404
    assert response.json()["message"] == "Article not found."


def test_conversation_unread_count_and_opening_thread_marks_messages_read(client: TestClient) -> None:
    override = app.dependency_overrides[get_db]
    with next(override()) as db:
        reader = CustomUser(
            email="reader@example.com",
            password="unused-test-hash",
            first_name="Rae",
            last_name="Reader",
            is_consumer=True,
        )
        db.add(reader)
        db.flush()
        expert = db.scalar(select(CustomUser).where(CustomUser.email == "expert@example.com"))
        article = db.scalar(select(Article).where(Article.slug == "published-article"))
        assert expert is not None
        assert article is not None
        conversation = Conversation(
            article_id=article.id,
            reader_id=reader.id,
            expert_id=expert.id,
        )
        db.add(conversation)
        db.flush()
        db.add(ConversationMessage(
            conversation_id=conversation.id,
            sender_id=expert.id,
            content="Welcome to our conversation.",
        ))
        db.commit()
        conversation_id = conversation.id
        reader_id = reader.id

    headers = {"Authorization": f"Bearer {create_token(reader_id, 'access')}"}
    summary = client.get("/api/community/conversations/unread-summary/", headers=headers)
    assert summary.status_code == 200
    assert summary.json()["unread_count"] == 1

    listing = client.get("/api/community/conversations/", headers=headers)
    assert listing.status_code == 200
    assert listing.json()[0]["unread_count"] == 1

    thread = client.get(f"/api/community/conversations/{conversation_id}/messages/", headers=headers)
    assert thread.status_code == 200
    assert thread.json()["conversation"]["unread_count"] == 0
    assert thread.json()["messages"][0]["read_at"] is not None


def test_public_expert_availability_returns_active_windows(client: TestClient) -> None:
    override = app.dependency_overrides[get_db]
    with next(override()) as db:
        expert = db.scalar(select(Expert).where(Expert.slug == "ari-example"))
        assert expert is not None
        db.add(ExpertAvailability(
            expert_id=expert.id,
            weekday=1,
            start_time="09:00",
            end_time="17:00",
            duration_minutes=30,
            timezone="Africa/Nairobi",
            is_active=True,
        ))
        db.commit()

    response = client.get("/api/experts/ari-example/availability/")

    assert response.status_code == 200
    assert response.json() == [{
        "id": response.json()[0]["id"],
        "weekday": 1,
        "start_time": "09:00",
        "end_time": "17:00",
        "duration_minutes": 30,
        "timezone": "Africa/Nairobi",
        "is_active": True,
    }]


def test_expert_can_get_own_availability_without_slug_route_collision(
    client: TestClient,
) -> None:
    override = app.dependency_overrides[get_db]
    with next(override()) as db:
        expert = db.scalar(select(CustomUser).where(CustomUser.email == "expert@example.com"))
        assert expert is not None
        token = create_token(expert.id, "access")

    response = client.get(
        "/api/experts/me/availability/",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json() == []
