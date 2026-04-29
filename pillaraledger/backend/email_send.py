import os
from datetime import datetime

import anthropic
import sendgrid
from sendgrid.helpers.mail import Mail
from sqlalchemy.orm import Session

from models import Client, EmailLog, User

CHASE_PROMPTS = {
    1: (
        "You are a professional assistant at a UK accounting practice. "
        "Write a short, warm, friendly email to {client_name} reminding them that we need their "
        "documents and records for their {year_end} year-end accounts. "
        "There is no urgency yet — keep the tone helpful and light. "
        "Do not use bullet points. "
        "Sign off warmly from {practice_name} and include the phone number {phone}. "
        "Keep the email under 120 words."
    ),
    2: (
        "You are a professional assistant at a UK accounting practice. "
        "Write a polite but noticeably more urgent follow-up email to {client_name} about their "
        "{year_end} year-end accounts. They have not yet provided their documents. "
        "Mention the HMRC self-assessment filing deadline of {deadline} and that we need their "
        "records by {due_date} to complete the work in time. "
        "Do not use bullet points. "
        "Sign off professionally from {practice_name} and include the phone number {phone}. "
        "Keep the email under 140 words."
    ),
    3: (
        "You are a professional assistant at a UK accounting practice. "
        "Write a firm, urgent final-notice email to {client_name} about their {year_end} year-end "
        "accounts. Documents are now seriously overdue. "
        "State clearly that the HMRC filing deadline is {deadline}, that late filing penalties "
        "begin at £100 and escalate significantly, and that documents must arrive by {due_date} "
        "to avoid those penalties. "
        "Do not use bullet points. "
        "Sign off firmly from {practice_name} and include the phone number {phone}. "
        "Keep the email under 180 words."
    ),
}

CHASE_SUBJECTS = {
    1: "Documents needed for your year-end accounts",
    2: "HMRC deadline approaching — documents still outstanding",
    3: "FINAL NOTICE: Documents required to avoid HMRC penalties",
}


async def _generate_email_body(
    chase_number: int,
    client_name: str,
    year_end: str,
    practice_name: str,
    phone: str,
    deadline: str,
    due_date: str,
) -> str:
    prompt = CHASE_PROMPTS[chase_number].format(
        client_name=client_name,
        year_end=year_end,
        practice_name=practice_name,
        phone=phone,
        deadline=deadline,
        due_date=due_date,
    )

    async_client = anthropic.AsyncAnthropic(api_key=os.getenv("ANTHROPIC_API_KEY", ""))
    message = await async_client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=400,
        messages=[{"role": "user", "content": prompt}],
    )
    return message.content[0].text


def _send_via_sendgrid(to_email: str, subject: str, body: str, from_email: str) -> bool:
    sg = sendgrid.SendGridAPIClient(api_key=os.getenv("SENDGRID_API_KEY", ""))
    message = Mail(
        from_email=from_email,
        to_emails=to_email,
        subject=subject,
        plain_text_content=body,
    )
    try:
        response = sg.send(message)
        return response.status_code in (200, 201, 202)
    except Exception:
        return False


async def send_chases_for_user(user: User, db: Session) -> dict:
    targets = (
        db.query(Client)
        .filter(
            Client.user_id == user.id,
            Client.status.in_(["amber", "red"]),
        )
        .all()
    )

    current_year = datetime.utcnow().year
    year_end = f"5 April {current_year}"
    deadline = f"31 January {current_year + 1}"
    due_date = f"1 December {current_year}"
    practice_name = user.practice_name or "Our Practice"
    phone = user.phone or "our office"
    from_email = os.getenv("SENDGRID_FROM_EMAIL", "noreply@pillaraledger.com")

    sent_count = 0
    failed_count = 0
    errors: list[str] = []

    for client in targets:
        if not client.email:
            errors.append(f"{client.name}: no email address on record")
            continue

        if client.chases_sent >= 3:
            continue

        chase_number = min(client.chases_sent + 1, 3)

        try:
            body = await _generate_email_body(
                chase_number=chase_number,
                client_name=client.name,
                year_end=year_end,
                practice_name=practice_name,
                phone=phone,
                deadline=deadline,
                due_date=due_date,
            )

            subject = f"{CHASE_SUBJECTS[chase_number]} | {practice_name}"
            success = _send_via_sendgrid(
                to_email=client.email,
                subject=subject,
                body=body,
                from_email=from_email,
            )

            if success:
                client.chases_sent += 1
                client.last_chase_sent = datetime.utcnow()
                if client.chases_sent >= 2:
                    client.status = "red"

                log = EmailLog(
                    user_id=user.id,
                    client_id=client.id,
                    email_body=body,
                    sent_at=datetime.utcnow(),
                    chase_number=chase_number,
                )
                db.add(log)
                sent_count += 1
            else:
                failed_count += 1
                errors.append(f"{client.name}: SendGrid delivery failed")

        except anthropic.APIError as exc:
            failed_count += 1
            errors.append(f"{client.name}: AI generation error — {exc}")
        except Exception as exc:
            failed_count += 1
            errors.append(f"{client.name}: unexpected error — {exc}")

    db.commit()

    return {"sent": sent_count, "failed": failed_count, "errors": errors}
