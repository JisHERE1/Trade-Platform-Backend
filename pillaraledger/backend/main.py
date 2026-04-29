from contextlib import asynccontextmanager
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

import models
from auth import router as auth_router
from database import engine, get_db
from email_send import send_chases_for_user
from xero_sync import sync_clients_from_xero


@asynccontextmanager
async def lifespan(app: FastAPI):
    from alembic import command
    from alembic.config import Config

    alembic_cfg = Config("alembic.ini")
    command.upgrade(alembic_cfg, "head")
    yield


app = FastAPI(title="PillaraLedger API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)


# ──────────────────────────────────────────────
# Response schemas
# ──────────────────────────────────────────────


class ClientResponse(BaseModel):
    id: int
    name: str
    email: Optional[str]
    status: str
    unpaid_invoice_count: int
    chases_sent: int
    last_chase_sent: Optional[str]

    class Config:
        from_attributes = True


class DashboardStats(BaseModel):
    to_chase: int
    chases_sent: int
    docs_received: int
    unresponsive: int


class ChaseResult(BaseModel):
    sent: int
    failed: int
    errors: list[str]


# ──────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────


def _get_user_or_404(user_id: int, db: Session) -> models.User:
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    return user


# ──────────────────────────────────────────────
# Endpoints
# ──────────────────────────────────────────────


@app.get("/api/clients", response_model=list[ClientResponse])
async def get_clients(user_id: int, db: Session = Depends(get_db)):
    user = _get_user_or_404(user_id, db)

    try:
        await sync_clients_from_xero(user, db)
    except HTTPException as exc:
        if exc.status_code == 401:
            raise
        # Non-fatal sync error — return cached data
    except Exception:
        pass

    clients = (
        db.query(models.Client)
        .filter(models.Client.user_id == user_id)
        .order_by(
            models.Client.status.asc(),
            models.Client.name.asc(),
        )
        .all()
    )

    return [
        ClientResponse(
            id=c.id,
            name=c.name,
            email=c.email,
            status=c.status,
            unpaid_invoice_count=c.unpaid_invoice_count,
            chases_sent=c.chases_sent,
            last_chase_sent=c.last_chase_sent.isoformat() if c.last_chase_sent else None,
        )
        for c in clients
    ]


@app.post("/api/send-chases", response_model=ChaseResult)
async def send_chases(user_id: int, db: Session = Depends(get_db)):
    user = _get_user_or_404(user_id, db)
    result = await send_chases_for_user(user, db)
    return ChaseResult(**result)


@app.patch("/api/client/{client_id}")
async def mark_client_green(
    client_id: int, user_id: int, db: Session = Depends(get_db)
):
    client = (
        db.query(models.Client)
        .filter(
            models.Client.id == client_id,
            models.Client.user_id == user_id,
        )
        .first()
    )

    if not client:
        raise HTTPException(status_code=404, detail="Client not found.")

    client.status = "green"
    client.docs_received = True
    db.commit()

    return {"message": "Client marked as documents received."}


@app.get("/api/dashboard-stats", response_model=DashboardStats)
async def get_dashboard_stats(user_id: int, db: Session = Depends(get_db)):
    _get_user_or_404(user_id, db)

    amber_count: int = (
        db.query(func.count(models.Client.id))
        .filter(
            models.Client.user_id == user_id,
            models.Client.status == "amber",
        )
        .scalar()
        or 0
    )

    total_chases: int = (
        db.query(func.sum(models.Client.chases_sent))
        .filter(models.Client.user_id == user_id)
        .scalar()
        or 0
    )

    green_count: int = (
        db.query(func.count(models.Client.id))
        .filter(
            models.Client.user_id == user_id,
            models.Client.status == "green",
        )
        .scalar()
        or 0
    )

    red_count: int = (
        db.query(func.count(models.Client.id))
        .filter(
            models.Client.user_id == user_id,
            models.Client.status == "red",
        )
        .scalar()
        or 0
    )

    return DashboardStats(
        to_chase=amber_count,
        chases_sent=total_chases,
        docs_received=green_count,
        unresponsive=red_count,
    )
