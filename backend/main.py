from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.database import Base, SessionLocal, engine
from backend.routers import (
    audit,
    auth,
    billing,
    dashboard,
    doctors,
    orders,
    patients,
    portal,
    results,
    samples,
    tests,
    users,
)
from backend.seed import seed_database


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite schema and seed initial data on startup."""
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="Medical Laboratory Management System API",
    description="REST API backend for patient management, test orders, sample tracking, result reporting, billing, and analytics.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(patients.router)
app.include_router(tests.router)
app.include_router(doctors.router)
app.include_router(orders.router)
app.include_router(samples.router)
app.include_router(results.router)
app.include_router(billing.router)
app.include_router(dashboard.router)
app.include_router(portal.router)
app.include_router(users.router)
app.include_router(audit.router)


@app.get("/health", tags=["Health"])
def health_check():
    """Simple health check endpoint."""
    return {"status": "ok"}
