import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Minimal env so app imports succeed without real credentials
os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")
os.environ.setdefault("SUPABASE_JWT_SECRET", "test-jwt-secret-for-unit-tests-only")
os.environ.setdefault("GROQ_API_KEY", "test-groq-key")
os.environ.setdefault("FRONTEND_URL", "http://localhost:3000")
os.environ.setdefault("STRIPE_SECRET_KEY", "sk_test_fake")
os.environ.setdefault("STRIPE_WEBHOOK_SECRET", "whsec_test_fake")
os.environ.setdefault("STRIPE_PRICE_PREMIUM_MONTHLY", "price_monthly_test")
os.environ.setdefault("STRIPE_PRICE_PREMIUM_YEARLY", "price_yearly_test")


@pytest.fixture
def auth_headers():
    return {"Authorization": "Bearer fake-token"}


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.auth import get_current_user_id
    from app.main import app

    app.dependency_overrides[get_current_user_id] = lambda: "user-123"
    yield TestClient(app)
    app.dependency_overrides.clear()
