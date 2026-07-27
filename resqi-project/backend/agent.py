import os
from typing import TypedDict, Optional
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import StateGraph, END

load_dotenv()

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")

llm = (
    ChatGoogleGenerativeAI(model="gemini-flash-latest", google_api_key=GOOGLE_API_KEY, temperature=0)
    if GOOGLE_API_KEY else None
)

class AgentState(TypedDict):
    environment_data: dict
    risk_assessment: dict
    briefing: Optional[str]
    recommended_action: Optional[str]
    should_escalate: Optional[bool]


def analyze_node(state: AgentState) -> AgentState:
    env = state["environment_data"]
    risk = state["risk_assessment"]
    weather = env.get("weather", {})
    nearby_quakes = [eq for eq in env.get("earthquakes", []) if eq.get("nearby")]

    prompt = f"""You are a calm, expert disaster-safety advisor speaking directly to a person who may be in danger. Based on the data below, respond with exactly this format and nothing else:

BRIEFING: <a 2-3 sentence plain-language safety briefing for this specific person, based on their actual data>
ACTION: <one clear, specific, imperative recommended action>
ESCALATE: <true or false — true ONLY if this is genuinely serious and actionable danger requiring immediate notification of emergency contacts>

Data:
Risk level: {risk.get('risk_level')}
Risk score: {risk.get('risk_score')}
Risk factors: {risk.get('reasons')}
Temperature: {weather.get('temperature')}°C
Wind speed: {weather.get('wind_speed')} km/h
Rain: {weather.get('rain')} mm
Nearby significant earthquakes (within 500km): {len(nearby_quakes)}
"""

    if llm is None:
        state["briefing"] = "AI agent not configured (missing GOOGLE_API_KEY)."
        state["recommended_action"] = "Follow standard precautions for the current risk level."
        state["should_escalate"] = False
        return state

    try:
        response = llm.invoke(prompt)
        raw_content = response.content
        if isinstance(raw_content, list):
            text = "".join(
                part.get("text", "") if isinstance(part, dict) else str(part)
                for part in raw_content
            )
        else:
            text = raw_content
    except Exception as error:
        print("Agent LLM error:", error)
        state["briefing"] = "AI briefing temporarily unavailable."
        state["recommended_action"] = "Follow standard precautions for the current risk level."
        state["should_escalate"] = False
        return state

    briefing, action, escalate = "", "", False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("BRIEFING:"):
            briefing = line.replace("BRIEFING:", "").strip()
        elif line.startswith("ACTION:"):
            action = line.replace("ACTION:", "").strip()
        elif line.startswith("ESCALATE:"):
            escalate = "true" in line.lower()

    state["briefing"] = briefing or text
    state["recommended_action"] = action or "Stay alert and monitor conditions."
    state["should_escalate"] = escalate
    return state


graph = StateGraph(AgentState)
graph.add_node("analyze", analyze_node)
graph.set_entry_point("analyze")
graph.add_edge("analyze", END)
compiled_agent = graph.compile()


def run_agent(environment_data: dict, risk_assessment: dict) -> dict:
    result = compiled_agent.invoke({
        "environment_data": environment_data,
        "risk_assessment": risk_assessment,
        "briefing": None,
        "recommended_action": None,
        "should_escalate": None
    })
    return {
        "briefing": result["briefing"],
        "recommended_action": result["recommended_action"],
        "should_escalate": result["should_escalate"]
    }
def get_test_scenario(scenario="earthquake"):
    if scenario == "earthquake":
        env = {
            "weather": {"temperature": 28, "wind_speed": 10, "rain": 0},
            "earthquakes": [
                {"magnitude": 7.2, "place": "Test City", "nearby": True, "distance_km": 12}
            ]
        }
        risk = {"risk_level": "HIGH", "risk_score": 9, "reasons": ["1 significant earthquake(s), max M7.2"]}
    elif scenario == "storm":
        env = {
            "weather": {"temperature": 24, "wind_speed": 65, "rain": 40},
            "earthquakes": []
        }
        risk = {"risk_level": "HIGH", "risk_score": 8, "reasons": ["High wind speed: 65 km/h", "Heavy rain: 40 mm"]}
    else:
        env = {"weather": {"temperature": 25, "wind_speed": 5, "rain": 0}, "earthquakes": []}
        risk = {"risk_level": "LOW", "risk_score": 0, "reasons": []}

    return env, risk
