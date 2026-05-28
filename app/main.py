from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.models import HealthResponse
from app.routers import account, billing, conversations

app = FastAPI(
    title="ArgueBetter API",
    version="1.0.0",
    description="Backend for ArgueBetter conversation practice",
)

origins = [o.strip() for o in settings.cors_origins.split(",")]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", response_model=HealthResponse)
async def health():
    return HealthResponse()


app.include_router(conversations.router)
app.include_router(account.router)
app.include_router(billing.router)
