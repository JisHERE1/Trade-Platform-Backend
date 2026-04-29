import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session

from auth import get_valid_token
from models import Client, User

XERO_API_BASE = "https://api.xero.com/api.xro/2.0"


async def sync_clients_from_xero(user: User, db: Session) -> None:
    access_token = await get_valid_token(user, db)

    headers = {
        "Authorization": f"Bearer {access_token}",
        "Xero-tenant-id": user.xero_tenant_id,
        "Accept": "application/json",
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        contacts_response = await client.get(
            f"{XERO_API_BASE}/Contacts",
            headers=headers,
            params={"pageSize": "1000", "includeArchived": "false"},
        )

    if contacts_response.status_code == 401:
        raise HTTPException(
            status_code=401,
            detail="Xero access token is invalid or expired.",
        )

    if contacts_response.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail=f"Xero Contacts API error: {contacts_response.status_code}",
        )

    contacts: list[dict] = contacts_response.json().get("Contacts", [])

    async with httpx.AsyncClient(timeout=30.0) as client:
        invoices_response = await client.get(
            f"{XERO_API_BASE}/Invoices",
            headers=headers,
            params={
                "Statuses": "AUTHORISED,SENT",
                "Type": "ACCREC",
                "pageSize": "1000",
            },
        )

    invoices: list[dict] = []
    if invoices_response.status_code == 200:
        invoices = invoices_response.json().get("Invoices", [])

    # Map contact_id → unpaid invoice count
    invoice_counts: dict[str, int] = {}
    for invoice in invoices:
        contact_id = invoice.get("Contact", {}).get("ContactID")
        if contact_id:
            invoice_counts[contact_id] = invoice_counts.get(contact_id, 0) + 1

    for contact in contacts:
        xero_contact_id: str = contact.get("ContactID", "")
        if not xero_contact_id:
            continue

        name: str = contact.get("Name") or "Unknown"
        email: str = contact.get("EmailAddress") or ""
        unpaid_count: int = invoice_counts.get(xero_contact_id, 0)

        existing = (
            db.query(Client)
            .filter(
                Client.user_id == user.id,
                Client.xero_contact_id == xero_contact_id,
            )
            .first()
        )

        if existing:
            existing.name = name
            existing.email = email
            existing.unpaid_invoice_count = unpaid_count
            # Status is managed manually; never auto-downgrade a green client
        else:
            initial_status = "amber" if unpaid_count > 0 else "green"
            new_client = Client(
                user_id=user.id,
                xero_contact_id=xero_contact_id,
                name=name,
                email=email,
                status=initial_status,
                unpaid_invoice_count=unpaid_count,
                chases_sent=0,
                docs_received=False,
            )
            db.add(new_client)

    db.commit()
