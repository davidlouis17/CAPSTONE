from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from app.auth import reset_all_login_attempts
from app.main import app
from app.seed import seed_database


@pytest.fixture
def w11_client(tmp_path: Path, monkeypatch):
    reset_all_login_attempts()
    test_db = tmp_path / "test_w11.db"
    seed_database(test_db)
    monkeypatch.setattr("app.database.DATABASE_PATH", test_db)
    monkeypatch.setattr("app.config.DATABASE_PATH", test_db)
    monkeypatch.setattr("app.main.DATABASE_PATH", test_db)
    return TestClient(app)


def test_design_tokens_and_wcag_targets(w11_client: TestClient):
    css = w11_client.get("/static/css/custom.css")
    assert css.status_code == 200
    assert "--primitive-black" in css.text
    assert "--color-bg-canvas" in css.text
    assert "--btn-primary-bg" in css.text
    assert "--touch-target-min: 44px" in css.text
    assert ".btn-spinner" in css.text

    js = w11_client.get("/static/js/ui-states.js")
    assert js.status_code == 200
    assert "data-loading-text" in js.text

    cat = w11_client.get("/catalog")
    assert cat.status_code == 200
    assert "min-w-[44px] min-h-[44px]" in cat.text
    assert 'id="a11y-live-status"' in cat.text


def test_loading_states_on_admin_forms(w11_client: TestClient):
    w11_client.post("/admin/login", data={"email": "admin@localthrift.id", "password": "admin123"})
    detail = w11_client.get("/admin/shoes/1")
    assert detail.status_code == 200
    assert 'data-loading-text="Mengunggah & memvalidasi foto..."' in detail.text
    assert 'data-loading-text="Menjalankan evaluasi AI..."' in detail.text
