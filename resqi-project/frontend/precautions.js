const PRECAUTIONS = {
  earthquake: [
    "Drop, Cover, and Hold On — get under sturdy furniture.",
    "Stay away from windows, mirrors, and heavy furniture.",
    "If outdoors, move to an open area away from buildings and power lines.",
    "After shaking stops, check for injuries and hazards before moving.",
    "Be prepared for aftershocks."
  ],
  heavy_rain: [
    "Avoid low-lying areas and underpasses prone to flooding.",
    "Do not walk or drive through moving water.",
    "Keep drains and gutters near your home clear if possible.",
    "Charge your phone and keep emergency supplies ready.",
    "Follow local authority updates on flood warnings."
  ],
  high_wind: [
    "Stay indoors and away from windows.",
    "Secure or bring in loose outdoor objects.",
    "Avoid driving high-sided vehicles if winds are severe.",
    "Watch for falling branches and downed power lines."
  ],
  general: [
    "Keep an emergency kit with water, food, torch, and first aid ready.",
    "Know your building's evacuation routes.",
    "Save emergency contact numbers offline.",
    "Keep your phone charged during active weather events."
  ]
};

function getPrecautionsForRisk(data) {
  const reasons = (data.reasons || []).join(" ").toLowerCase();
  const weather = data.weather || {};

  if (reasons.includes("earthquake")) return { type: "Earthquake", tips: PRECAUTIONS.earthquake };
  if ((weather.rain || 0) > 2 || reasons.includes("rain")) return { type: "Heavy Rain", tips: PRECAUTIONS.heavy_rain };
  if ((weather.wind_speed || 0) > 20 || reasons.includes("wind")) return { type: "High Wind", tips: PRECAUTIONS.high_wind };

  return { type: "General Preparedness", tips: PRECAUTIONS.general };
}