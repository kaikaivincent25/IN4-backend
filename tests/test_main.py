from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_health_check() -> None:
    response = client.get("/api/health/")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_auth_responses_are_not_cacheable() -> None:
    response = client.post("/api/auth/login/", json={"email": "unknown@example.com", "password": "wrong-password"})

    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["pragma"] == "no-cache"
    assert response.headers["x-permitted-cross-domain-policies"] == "none"


def test_frontend_origin_can_preflight_login() -> None:
    response = client.options(
        "/api/auth/login/",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert response.headers["access-control-allow-credentials"] == "true"


def test_vercel_origin_can_preflight_login() -> None:
    response = client.options(
        "/api/auth/login/",
        headers={
            "Origin": "https://in4-web.vercel.app",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "https://in4-web.vercel.app"
    assert response.headers["access-control-allow-credentials"] == "true"
