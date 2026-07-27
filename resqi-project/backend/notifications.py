import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

from pywebpush import webpush, WebPushException
from dotenv import load_dotenv

import database

load_dotenv()

VAPID_PRIVATE_KEY = os.getenv("VAPID_PRIVATE_KEY")
VAPID_PUBLIC_KEY = os.getenv("VAPID_PUBLIC_KEY")
VAPID_CLAIM_EMAIL = os.getenv("VAPID_CLAIM_EMAIL", "mailto:example@example.com")

EMAIL_ADDRESS = os.getenv("EMAIL_ADDRESS")
EMAIL_APP_PASSWORD = os.getenv("EMAIL_APP_PASSWORD")


def send_push_to_user(user_id: int, title: str, body: str, actions=None, tag="resqi-alert"):
    if not VAPID_PRIVATE_KEY:
        print("VAPID key missing — skipping push notification.")
        return

    subscriptions = database.get_push_subscriptions(user_id)
    if not subscriptions:
        print(f"No push subscriptions found for user {user_id}.")
        return

    payload = {"title": title, "body": body, "tag": tag, "actions": actions or []}

    for subscription in subscriptions:
        try:
            webpush(
                subscription_info=subscription,
                data=_to_json(payload),
                vapid_private_key=VAPID_PRIVATE_KEY,
                vapid_claims={"sub": VAPID_CLAIM_EMAIL},
            )
        except WebPushException as ex:
            print(f"Push failed for user {user_id}: {ex}")


def _to_json(payload_dict):
    import json
    return json.dumps(payload_dict)


def send_emergency_email(to_email: str, user_name: str, latitude, longitude, risk_level: str, reason: str):
    if not EMAIL_ADDRESS or not EMAIL_APP_PASSWORD:
        print("Email credentials missing — skipping emergency email.")
        return False

    maps_link = f"https://www.google.com/maps?q={latitude},{longitude}" if latitude and longitude else "Location unavailable"

    subject = f"🚨 SOS Alert from {user_name}"
    body = f"""
{user_name} has triggered a safety alert on ResQI.

Reason: {reason}
Risk level: {risk_level}
Last known location: {maps_link}

Please check on them as soon as possible.

— ResQI Automated Safety System
"""

    msg = MIMEMultipart()
    msg["From"] = EMAIL_ADDRESS
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain"))

    try:
        with smtplib.SMTP("smtp.gmail.com", 587) as server:
            server.starttls()
            server.login(EMAIL_ADDRESS, EMAIL_APP_PASSWORD)
            server.send_message(msg)
        return True
    except Exception as error:
        print(f"Failed to send email to {to_email}: {error}")
        return False


def notify_all_emergency_contacts(user_id: int, latitude, longitude, risk_level: str, reason: str):
    user = database.get_user_by_id(user_id)
    contacts = database.get_emergency_contacts(user_id)

    if not contacts:
        print(f"User {user_id} has no emergency contacts on file.")
        return []

    notified = []
    user_name = user["name"] if user else "A ResQI user"

    for contact in contacts:
        success = send_emergency_email(
            contact["contact_email"], user_name, latitude, longitude, risk_level, reason
        )
        if success:
            notified.append(contact["contact_email"])

    return notified