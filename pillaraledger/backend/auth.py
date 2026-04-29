import os
from datetime import datetime, timedelta
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from database import get_db
from models import User

router = APIRouter()

XERO_CLIENT_ID = os.getenv("XERO_CLIENT_ID", "")
XERO_CLIENT_SECRET = os.getenv("XERO_CLIENT_SECRET", "")
XERO_REDIRECT_URI = os.getenv(
    "XERO_REDIRECT_URI", "http://localhost:8000/auth/xero/callback"
)
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:3000")

XERO_AUTH_URL = "https://login.xero.com/identity/connect/authorize"
XERO_TOKEN_URL = "https://identity.xero.com/connect/token"
XERO_CONNECTIONS_URL = "https://api.xero.com/connections"
XERO_USERINFO_URL = "https://identity.xero.com/connect/userinfo"

SCOPES = (
    "openid profile email accounting.transactions accounting.contacts offline_access"
)


@router.get("/auth/xero")
async def xero_login():
    params = {
        "response_type": "code",
        "client_id": XERO_CLIENT_ID,
        "redirect_uri": XERO_REDIRECT_URI,
        "scope": SCOPES,
        "state": "pillaraledger_state",
    }
    return RedirectResponse(url=f"{XERO_AUTH_URL}?{urlencode(params)}")


@router.get("/auth/xero/callback")
async def xero_callback(code: str, state: str = "", db: Session = Depends(get_db)):
    async with httpx.AsyncClient() as client:
        token_response = await client.post(
            XERO_TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": XERO_REDIRECT_URI,
            },
            auth=(XERO_CLIENT_ID, XERO_CLIENT_SECRET),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )

    if token_response.status_code != 200:
        raise HTTPException(
            status_code=400,
            detail=f"Xero token exchange failed: {token_response.text}",
        )

    token_data: dict = token_response.json()
    token_data["expires_at"] = (
        datetime.utcnow() + timedelta(seconds=token_data.get("expires_in", 1800))
    ).isoformat()

    async with httpx.AsyncClient() as client:
        connections_response = await client.get(
            XERO_CONNECTIONS_URL,
            headers={"Authorization": f"Bearer {token_data['access_token']}"},
        )

    if connections_response.status_code != 200:
        raise HTTPException(
            status_code=400,
            detail="Failed to retrieve Xero organisation connections.",
        )

    connections = connections_response.json()
    if not connections:
        raise HTTPException(
            status_code=400,
            detail="No Xero organisations found. Make sure you have at least one organisation.",
        )

    tenant_id: str = connections[0]["tenantId"]
    tenant_name: str = connections[0].get("tenantName", "My Practice")

    async with httpx.AsyncClient() as client:
        userinfo_response = await client.get(
            XERO_USERINFO_URL,
            headers={"Authorization": f"Bearer {token_data['access_token']}"},
        )

    userinfo = userinfo_response.json() if userinfo_response.status_code == 200 else {}
    email: str = userinfo.get("email") or f"user_{tenant_id[:8]}@xero.com"

    user = db.query(User).filter(User.email == email).first()
    if user:
        user.xero_token = token_data
        user.xero_tenant_id = tenant_id
        user.practice_name = user.practice_name or tenant_name
    else:
        user = User(
            email=email,
            xero_token=token_data,
            xero_tenant_id=tenant_id,
            practice_name=tenant_name,
            phone="",
        )
        db.add(user)

    db.commit()
    db.refresh(user)

    return RedirectResponse(url=f"{FRONTEND_URL}/dashboard?user_id={user.id}")


async def get_valid_token(user: User, db: Session) -> str:
    token: dict = user.xero_token
    if not token:
        raise HTTPException(status_code=401, detail="No Xero token. Please reconnect.")

    expires_at = datetime.fromisoformat(
        token.get("expires_at", "2000-01-01T00:00:00")
    )

    if datetime.utcnow() < expires_at - timedelta(minutes=5):
        return token["access_token"]

    # Refresh the access token
    async with httpx.AsyncClient() as client:
        refresh_response = await client.post(
            XERO_TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "refresh_token": token["refresh_token"],
            },
            auth=(XERO_CLIENT_ID, XERO_CLIENT_SECRET),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )

    if refresh_response.status_code != 200:
        raise HTTPException(
            status_code=401,
            detail="Xero token refresh failed. Please reconnect your Xero account.",
        )

    new_token: dict = refresh_response.json()
    new_token["expires_at"] = (
        datetime.utcnow() + timedelta(seconds=new_token.get("expires_in", 1800))
    ).isoformat()

    user.xero_token = new_token
    db.commit()

    return new_token["access_token"]
