"""Export OpenAPI schema to openapi.json (run from repo root)."""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "export-placeholder")
os.environ.setdefault("GROQ_API_KEY", "export-placeholder")
os.environ.setdefault("STRIPE_SECRET_KEY", "sk_test_export")
os.environ.setdefault("STRIPE_WEBHOOK_SECRET", "whsec_export")
os.environ.setdefault("STRIPE_PRICE_PREMIUM_MONTHLY", "price_monthly_export")
os.environ.setdefault("STRIPE_PRICE_PREMIUM_YEARLY", "price_yearly_export")

from app.main import app  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "openapi.json"
OUT.write_text(json.dumps(app.openapi(), indent=2), encoding="utf-8")
print(f"Wrote {OUT}")
