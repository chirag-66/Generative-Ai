from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Depends, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from data_sources import collect_environment_data
from risk_engine import assess_risk
import database
import auth
import notifications
import routing
import agent
import scheduler

app = FastAPI(title="ResQI")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

database.init_db()
scheduler.start_scheduler()


def get_current_user(authorization: Optional[str] = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Not logged in")
    token = authorization.replace("Bearer ", "").strip()
    user = auth.get_current_user(token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid or expired session")
    return user


class SignupRequest(BaseModel):
    name: str
    email: str
    password: str


class LoginRequest(BaseModel):
    email: str
    password: str


@app.post("/api/auth/signup")
def signup(payload: SignupRequest):
    try:
        token = auth.signup(payload.name, payload.email, payload.password)
        return {"token": token}
    except auth.AuthError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/auth/login")
def login(payload: LoginRequest):
    try:
        token = auth.login(payload.email, payload.password)
        return {"token": token}
    except auth.AuthError as e:
        raise HTTPException(status_code=401, detail=str(e))


@app.post("/api/auth/logout")
def logout(authorization: Optional[str] = Header(None)):
    if authorization and authorization.startswith("Bearer "):
        token = authorization.replace("Bearer ", "").strip()
        auth.logout(token)
    return {"ok": True}


@app.get("/api/auth/me")
def me(user=Depends(get_current_user)):
    return {"id": user["id"], "name": user["name"], "email": user["email"]}


class ContactRequest(BaseModel):
    contact_name: str
    contact_email: str


@app.post("/api/contacts")
def add_contact(payload: ContactRequest, user=Depends(get_current_user)):
    contact_id = database.add_emergency_contact(user["id"], payload.contact_name, payload.contact_email)
    return {"id": contact_id}


@app.get("/api/contacts")
def list_contacts(user=Depends(get_current_user)):
    return database.get_emergency_contacts(user["id"])


@app.delete("/api/contacts/{contact_id}")
def remove_contact(contact_id: int, user=Depends(get_current_user)):
    database.delete_emergency_contact(contact_id, user["id"])
    return {"ok": True}


class PushSubscriptionRequest(BaseModel):
    subscription: dict


@app.post("/api/push/subscribe")
def subscribe_push(payload: PushSubscriptionRequest, user=Depends(get_current_user)):
    database.save_push_subscription(user["id"], payload.subscription)
    return {"ok": True}


@app.get("/api/push/vapid-public-key")
def get_vapid_public_key():
    return {"publicKey": notifications.VAPID_PUBLIC_KEY}


class LocationRequest(BaseModel):
    latitude: float
    longitude: float


@app.post("/api/location")
def update_location(payload: LocationRequest, user=Depends(get_current_user)):
    database.update_user_location(user["id"], payload.latitude, payload.longitude)
    return {"ok": True}


@app.get("/api/status")
def get_status(lat: Optional[float] = None, lon: Optional[float] = None, authorization: Optional[str] = Header(None)):
    user = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization.replace("Bearer ", "").strip()
        user = auth.get_current_user(token)

    if lat is not None and lon is not None:
        latitude, longitude = lat, lon
    elif user:
        saved_location = database.get_user_location(user["id"])
        if saved_location:
            latitude, longitude = saved_location["latitude"], saved_location["longitude"]
        else:
            latitude, longitude = 28.6139, 77.2090
    else:
        latitude, longitude = 28.6139, 77.2090

    if user:
        database.update_user_location(user["id"], latitude, longitude)

    env_data = collect_environment_data(latitude, longitude)
    risk = assess_risk(env_data)

    database.save_snapshot(env_data, risk, user_id=user["id"] if user else None)

    if user and risk["risk_level"] == "HIGH" and not database.has_recent_pending_checkin(user["id"]):
        notifications.send_push_to_user(
            user["id"],
            "⚠️ ResQI Safety Alert",
            f"Risk level is HIGH. {', '.join(risk['reasons'])}. Are you safe?",
            actions=[{"action": "safe", "title": "I'm safe"}, {"action": "need_help", "title": "I need help"}]
        )
        database.create_pending_checkin(user["id"], "HIGH", ", ".join(risk["reasons"]))

    return {**env_data, **risk}


@app.get("/api/history")
def history(limit: int = 20, authorization: Optional[str] = Header(None)):
    user = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization.replace("Bearer ", "").strip()
        user = auth.get_current_user(token)

    user_id = user["id"] if user else None
    return database.get_history(user_id=user_id, limit=limit)


class SafetyResponseRequest(BaseModel):
    status: str
    risk_level: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None


@app.post("/api/safety-response")
def submit_safety_response(payload: SafetyResponseRequest, user=Depends(get_current_user)):
    database.save_safety_response(
        user["id"], payload.status, payload.risk_level, payload.latitude, payload.longitude
    )
    database.resolve_pending_checkins(user["id"])

    if payload.status == "need_help":
        notified = notifications.notify_all_emergency_contacts(
            user["id"], payload.latitude, payload.longitude, payload.risk_level,
            "User responded 'I need help' to a safety check-in."
        )
        database.log_sos_event(user["id"], "manual_response", payload.latitude, payload.longitude, notified)

    return {"ok": True}


@app.get("/api/safety-responses")
def safety_responses(limit: int = 20, user=Depends(get_current_user)):
    return database.get_safety_responses(user_id=user["id"], limit=limit)


class SosRequest(BaseModel):
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    risk_level: Optional[str] = "UNKNOWN"


@app.post("/api/sos")
def trigger_sos(payload: SosRequest, user=Depends(get_current_user)):
    notified = notifications.notify_all_emergency_contacts(
        user["id"], payload.latitude, payload.longitude, payload.risk_level,
        "User manually triggered the SOS button."
    )
    database.log_sos_event(user["id"], "manual_button", payload.latitude, payload.longitude, notified)
    return {"ok": True, "notified_contacts": notified}


@app.get("/api/sos-history")
def sos_history(limit: int = 20, user=Depends(get_current_user)):
    return database.get_sos_events(user_id=user["id"], limit=limit)


class SafeRouteRequest(BaseModel):
    latitude: float
    longitude: float
    hazard_latitude: Optional[float] = None
    hazard_longitude: Optional[float] = None


@app.post("/api/safe-route")
def safe_route(payload: SafeRouteRequest, user=Depends(get_current_user)):
    result = routing.get_evacuation_route(
        payload.latitude, payload.longitude,
        payload.hazard_latitude, payload.hazard_longitude
    )
    return result


class AgentBriefingRequest(BaseModel):
    latitude: Optional[float] = None
    longitude: Optional[float] = None


@app.post("/api/agent-briefing")
def agent_briefing(payload: AgentBriefingRequest, user=Depends(get_current_user)):
    lat = payload.latitude if payload.latitude is not None else 28.6139
    lon = payload.longitude if payload.longitude is not None else 77.2090

    env_data = collect_environment_data(lat, lon)
    risk = assess_risk(env_data)

    result = agent.run_agent(env_data, risk)

    if result.get("should_escalate"):
        notified = notifications.notify_all_emergency_contacts(
            user["id"], lat, lon, risk["risk_level"],
            f"AI agent flagged this as requiring escalation: {result.get('briefing')}"
        )
        database.log_sos_event(user["id"], "agent_escalation", lat, lon, notified)
        result["notified_contacts"] = notified

    return {**result, "risk_level": risk["risk_level"], "risk_score": risk["risk_score"]}


@app.post("/api/agent-briefing-test")
def agent_briefing_test(scenario: str = "earthquake", user=Depends(get_current_user)):
    env_data, risk = agent.get_test_scenario(scenario)
    result = agent.run_agent(env_data, risk)

    if result.get("should_escalate"):
        notified = notifications.notify_all_emergency_contacts(
            user["id"], 28.6139, 77.2090, risk["risk_level"],
            f"[TEST SCENARIO: {scenario}] {result.get('briefing')}"
        )
        database.log_sos_event(user["id"], f"agent_escalation_test_{scenario}", 28.6139, 77.2090, notified)
        result["notified_contacts"] = notified

    return {**result, "risk_level": risk["risk_level"], "risk_score": risk["risk_score"]}


@app.post("/api/simulate-high-risk")
def simulate_high_risk(user=Depends(get_current_user)):
    location = database.get_user_location(user["id"])
    lat = location["latitude"] if location else 28.6139
    lon = location["longitude"] if location else 77.2090

    notifications.send_push_to_user(
        user["id"],
        "⚠️ ResQI Safety Alert (TEST)",
        "Simulated HIGH risk detected. This is a test push notification.",
        actions=[{"action": "safe", "title": "I'm safe"}, {"action": "need_help", "title": "I need help"}]
    )

    database.create_pending_checkin(user["id"], "HIGH", "Simulated HIGH risk test")

    return {
        "risk_level": "HIGH",
        "risk_score": 9,
        "reasons": ["Simulated test scenario — forced for testing"],
        "weather": {"temperature": 30, "humidity": 50, "wind_speed": 10, "rain": 0, "weather_code": 95},
        "earthquakes": [],
        "collected_at": "2026-01-01T00:00:00+00:00",
        "latitude": lat,
        "longitude": lon
    }


app.mount("/", StaticFiles(directory=Path(__file__).resolve().parent.parent / "frontend", html=True), name="frontend")