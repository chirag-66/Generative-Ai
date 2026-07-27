const token = localStorage.getItem("resqi_token");

if (!token) {
  window.location.href = "/login.html";
}

let userCoords = null;
let map = null;
let userMarker = null;
let quakeMarkers = [];
let routeLine = null;
let latestData = null;
let lastAutoRouteRiskLevel = null;

function authHeaders(extra = {}) {
  return { "Authorization": `Bearer ${token}`, ...extra };
}

const WEATHER_CODE_TEXT = {
  0: "Clear sky", 1: "Mostly clear", 2: "Partly cloudy", 3: "Overcast",
  45: "Fog", 48: "Depositing rime fog",
  51: "Light drizzle", 53: "Drizzle", 55: "Dense drizzle",
  61: "Light rain", 63: "Rain", 65: "Heavy rain",
  71: "Light snow", 73: "Snow", 75: "Heavy snow",
  80: "Rain showers", 81: "Rain showers", 82: "Violent rain showers",
  95: "Thunderstorm", 96: "Thunderstorm with hail", 99: "Severe thunderstorm"
};

document.getElementById("logout-btn").addEventListener("click", async () => {
  try { await fetch("/api/auth/logout", { method: "POST", headers: authHeaders() }); } catch (e) {}
  localStorage.removeItem("resqi_token");
  window.location.href = "/login.html";
});

async function loadCurrentUser() {
  try {
    const res = await fetch("/api/auth/me", { headers: authHeaders() });
    if (res.status === 401) {
      localStorage.removeItem("resqi_token");
      window.location.href = "/login.html";
      return;
    }
    const data = await res.json();
    document.getElementById("user-name-label").textContent = `Hi, ${data.name}`;
  } catch (err) {
    console.error("Failed to load user:", err);
  }
}

function getUserLocation() {
  return new Promise((resolve) => {
    if (!navigator.geolocation) { resolve(null); return; }
    navigator.geolocation.getCurrentPosition(
      (position) => resolve({ lat: position.coords.latitude, lon: position.coords.longitude }),
      () => resolve(null),
      { timeout: 8000 }
    );
  });
}

async function saveLocationToServer(lat, lon) {
  try {
    await fetch("/api/location", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ latitude: lat, longitude: lon })
    });
  } catch (err) { console.error("Failed to save location:", err); }
}

async function getLocationName(lat, lon) {
  try {
    const res = await fetch(`https://nominatim.openstreetmap.org/reverse?format=json&lat=${lat}&lon=${lon}`);
    const data = await res.json();
    const addr = data.address || {};
    return addr.city || addr.town || addr.village || addr.county || addr.state || "Your location";
  } catch (err) {
    return "Your location";
  }
}

function initMap(lat, lon) {
  map = L.map("map", { minZoom: 4 }).setView([lat, lon], 6);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: "&copy; OpenStreetMap contributors"
  }).addTo(map);
  userMarker = L.marker([lat, lon]).addTo(map).bindPopup("You are here").openPopup();
}

function updateMapQuakes(earthquakes) {
  if (!map) return;
  quakeMarkers.forEach(m => map.removeLayer(m));
  quakeMarkers = [];

  const indiaBounds = { minLat: 6, maxLat: 37, minLon: 68, maxLon: 97 };

  earthquakes.forEach(eq => {
    const inIndia = eq.latitude >= indiaBounds.minLat && eq.latitude <= indiaBounds.maxLat &&
                     eq.longitude >= indiaBounds.minLon && eq.longitude <= indiaBounds.maxLon;
    if (!inIndia && !eq.nearby) return;

    const icon = L.divIcon({
      className: "quake-icon",
      iconSize: [Math.max(10, eq.magnitude * 4), Math.max(10, eq.magnitude * 4)]
    });
    const marker = L.marker([eq.latitude, eq.longitude], { icon }).addTo(map);
    marker.bindPopup(`🌍 M${eq.magnitude} — ${eq.place}`);
    quakeMarkers.push(marker);
  });
}

async function loadStatus() {
  try {
    let url = "/api/status";
    if (userCoords) url += `?lat=${userCoords.lat}&lon=${userCoords.lon}`;

    const res = await fetch(url, { headers: authHeaders() });
    const data = await res.json();
    latestData = data;

    const w = data.weather || {};
    document.getElementById("temp").textContent = w.temperature != null ? Math.round(w.temperature) : "--";
    document.getElementById("condition-label").textContent = WEATHER_CODE_TEXT[w.weather_code] || "Conditions unavailable";
    document.getElementById("humidity").textContent = w.humidity ?? "--";
    document.getElementById("wind").textContent = w.wind_speed ?? "--";
    document.getElementById("rain").textContent = w.rain ?? "--";

    const banner = document.getElementById("risk-banner");
    banner.className = "risk-banner-inner " + data.risk_level;

    const riskLevelEl = document.getElementById("risk-level");
    riskLevelEl.textContent = data.risk_level + " RISK";
    riskLevelEl.className = "risk-tag " + data.risk_level;
    document.getElementById("risk-score").textContent = `Score ${data.risk_score} · ${(data.reasons || []).length} factor(s)`;

    document.getElementById("last-updated").textContent =
      "Updated " + new Date(data.collected_at).toLocaleTimeString();

    const reasonsListEl = document.getElementById("risk-reasons-list");
    reasonsListEl.innerHTML = "";
    if (data.reasons && data.reasons.length > 0) {
      data.reasons.forEach(reason => {
        const li = document.createElement("li");
        li.textContent = reason;
        reasonsListEl.appendChild(li);
      });
    } else {
      const li = document.createElement("li");
      li.textContent = "No specific risk factors detected — general conditions monitored.";
      reasonsListEl.appendChild(li);
    }

    const quakeList = document.getElementById("quake-list");
    quakeList.innerHTML = "";
    const topQuakes = (data.earthquakes || []).slice(0, 15);
    if (topQuakes.length === 0) {
      quakeList.innerHTML = "<li>No earthquake data available</li>";
    } else {
      topQuakes.forEach(eq => {
        const li = document.createElement("li");
        const nearbyBadge = eq.nearby ? `<span class="nearby-badge">NEARBY · ${eq.distance_km} km</span>` : "";
        li.innerHTML = `<span class="quake-mag">M${eq.magnitude}</span> ${eq.place} ${nearbyBadge}`;
        quakeList.appendChild(li);
      });
    }

    if (map) updateMapQuakes(data.earthquakes || []);
    checkAutoRouteTrigger(data);

    const precaution = getPrecautionsForRisk(data);
    document.getElementById("precaution-type").textContent = precaution.type;
    const list = document.getElementById("precaution-list");
    list.innerHTML = "";
    precaution.tips.forEach(tip => {
      const li = document.createElement("li");
      li.textContent = tip;
      list.appendChild(li);
    });

  } catch (err) {
    console.error("Failed to load status:", err);
    document.getElementById("risk-level").textContent = "Error";
  }
}

async function loadHistory() {
  try {
    const res = await fetch("/api/history?limit=10", { headers: authHeaders() });
    const rows = await res.json();
    const historyList = document.getElementById("history-list");
    historyList.innerHTML = "";
    if (rows.length === 0) { historyList.innerHTML = "<li>No history yet</li>"; return; }
    rows.forEach(row => {
      const li = document.createElement("li");
      const time = new Date(row.collected_at).toLocaleString();
      li.innerHTML = `<span class="quake-mag">${row.risk_level}</span> (score ${row.risk_score}) — ${time}`;
      historyList.appendChild(li);
    });
  } catch (err) { console.error("Failed to load history:", err); }
}

async function loadContacts() {
  try {
    const res = await fetch("/api/contacts", { headers: authHeaders() });
    const contacts = await res.json();
    const list = document.getElementById("contacts-list");
    list.innerHTML = "";
    if (contacts.length === 0) { list.innerHTML = "<li>No emergency contacts added yet</li>"; return; }
    contacts.forEach(contact => {
      const li = document.createElement("li");
      li.innerHTML = `${contact.contact_name} — ${contact.contact_email}
        <button class="remove-contact-btn" data-id="${contact.id}">Remove</button>`;
      list.appendChild(li);
    });
    document.querySelectorAll(".remove-contact-btn").forEach(btn => {
      btn.addEventListener("click", async () => {
        await fetch(`/api/contacts/${btn.dataset.id}`, { method: "DELETE", headers: authHeaders() });
        loadContacts();
      });
    });
  } catch (err) { console.error("Failed to load contacts:", err); }
}

document.getElementById("add-contact-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const name = document.getElementById("contact-name").value;
  const email = document.getElementById("contact-email").value;
  await fetch("/api/contacts", {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ contact_name: name, contact_email: email })
  });
  document.getElementById("contact-name").value = "";
  document.getElementById("contact-email").value = "";
  loadContacts();
});

document.getElementById("sos-btn").addEventListener("click", async () => {
  const statusEl = document.getElementById("sos-status");
  statusEl.textContent = "Sending SOS...";
  const currentRisk = latestData ? latestData.risk_level : "UNKNOWN";

  try {
    const res = await fetch("/api/sos", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({
        latitude: userCoords ? userCoords.lat : null,
        longitude: userCoords ? userCoords.lon : null,
        risk_level: currentRisk
      })
    });
    const data = await res.json();
    statusEl.textContent = data.notified_contacts && data.notified_contacts.length > 0
      ? `SOS sent! Notified: ${data.notified_contacts.join(", ")}`
      : "SOS logged, but no emergency contacts are set up yet.";
  } catch (err) {
    statusEl.textContent = "Failed to send SOS. Check your connection.";
  }
});

async function calculateSafeRoute(auto = false) {
  const statusEl = document.getElementById("route-status");
  if (!userCoords) { statusEl.textContent = "Location unavailable."; return; }
  statusEl.textContent = auto
    ? "⚠️ HIGH risk detected — automatically calculating a safe route..."
    : "Calculating safe route...";

  const nearbyQuake = latestData && latestData.earthquakes
    ? latestData.earthquakes.find(eq => eq.nearby)
    : null;

  try {
    const res = await fetch("/api/safe-route", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({
        latitude: userCoords.lat,
        longitude: userCoords.lon,
        hazard_latitude: nearbyQuake ? nearbyQuake.latitude : null,
        hazard_longitude: nearbyQuake ? nearbyQuake.longitude : null
      })
    });
    const data = await res.json();

    if (data.error) {
      statusEl.textContent = "Could not calculate route: " + data.error;
      return;
    }

    if (routeLine) map.removeLayer(routeLine);
    routeLine = L.polyline(data.route, { color: "#8AB4F8", weight: 4 }).addTo(map);
    map.fitBounds(routeLine.getBounds());

    statusEl.textContent = (auto ? "🤖 Auto-route: " : "Route found: ")
      + `${data.distance_km} km, ~${data.duration_min} min away from the affected area.`;
  } catch (err) {
    statusEl.textContent = "Failed to calculate route.";
  }
}

document.getElementById("route-btn").addEventListener("click", () => calculateSafeRoute(false));

function checkAutoRouteTrigger(data) {
  if (data.risk_level === "HIGH" && lastAutoRouteRiskLevel !== "HIGH" && userCoords) {
    calculateSafeRoute(true);
  }
  lastAutoRouteRiskLevel = data.risk_level;
}

document.getElementById("test-high-risk-btn").addEventListener("click", async () => {
  const statusEl = document.getElementById("sos-status");
  statusEl.textContent = "Forcing HIGH risk test — check for a push notification...";

  try {
    const res = await fetch("/api/simulate-high-risk", {
      method: "POST",
      headers: authHeaders()
    });
    const data = await res.json();

    latestData = data;
    lastAutoRouteRiskLevel = null;
    checkAutoRouteTrigger(data);

    statusEl.textContent = "Test triggered — a push notification should appear, and a route should draw on the map.";
  } catch (err) {
    statusEl.textContent = "Test failed.";
  }
});
// ---------------- AI Safety Briefing ----------------

function renderAgentResult(data) {
  const resultEl = document.getElementById("agent-result");
  document.getElementById("agent-briefing").textContent = data.briefing;
  document.getElementById("agent-action").textContent = "→ " + data.recommended_action;

  const escalateNote = document.getElementById("agent-escalate-note");
  if (data.should_escalate) {
    escalateNote.style.display = "block";
    escalateNote.textContent = data.notified_contacts && data.notified_contacts.length > 0
      ? `⚠️ AI flagged this as serious — notified: ${data.notified_contacts.join(", ")}`
      : "⚠️ AI flagged this as serious, but you have no emergency contacts set up.";
  } else {
    escalateNote.style.display = "none";
  }

  resultEl.style.display = "block";
}

document.getElementById("agent-btn").addEventListener("click", async () => {
  const statusEl = document.getElementById("agent-status");
  document.getElementById("agent-result").style.display = "none";
  statusEl.textContent = "Asking the AI agent to analyze live conditions...";

  try {
    const res = await fetch("/api/agent-briefing", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({
        latitude: userCoords ? userCoords.lat : null,
        longitude: userCoords ? userCoords.lon : null
      })
    });
    const data = await res.json();
    renderAgentResult(data);
    statusEl.textContent = "";
  } catch (err) {
    statusEl.textContent = "Failed to get AI briefing.";
  }
});

async function runAgentTest(scenario) {
  const statusEl = document.getElementById("agent-status");
  document.getElementById("agent-result").style.display = "none";
  statusEl.textContent = `Running ${scenario} test scenario...`;

  try {
    const res = await fetch(`/api/agent-briefing-test?scenario=${scenario}`, {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" })
    });
    const data = await res.json();
    renderAgentResult(data);
    statusEl.textContent = `Test complete (${scenario} scenario — not real data).`;
  } catch (err) {
    statusEl.textContent = "Test failed.";
  }
}

document.getElementById("agent-test-earthquake-btn").addEventListener("click", () => runAgentTest("earthquake"));
document.getElementById("agent-test-storm-btn").addEventListener("click", () => runAgentTest("storm"));

// ---------------- Push notifications ----------------

function urlBase64ToUint8Array(base64String) {
  const padding = "=".repeat((4 - base64String.length % 4) % 4);
  const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
  const rawData = atob(base64);
  const outputArray = new Uint8Array(rawData.length);
  for (let i = 0; i < rawData.length; ++i) outputArray[i] = rawData.charCodeAt(i);
  return outputArray;
}

async function setupPushNotifications() {
  if (!("serviceWorker" in navigator) || !("PushManager" in window)) return;
  try {
    const registration = await navigator.serviceWorker.register("/service-worker.js");
    if (Notification.permission === "default") await Notification.requestPermission();
    if (Notification.permission !== "granted") return;

    const keyRes = await fetch("/api/push/vapid-public-key");
    const { publicKey } = await keyRes.json();
    if (!publicKey) return;

    let subscription = await registration.pushManager.getSubscription();
    if (!subscription) {
      subscription = await registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: urlBase64ToUint8Array(publicKey)
      });
    }

    await fetch("/api/push/subscribe", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ subscription: subscription.toJSON() })
    });

    navigator.serviceWorker.addEventListener("message", async (event) => {
      if (event.data && event.data.type === "SAFETY_RESPONSE") {
        await fetch("/api/safety-response", {
          method: "POST",
          headers: authHeaders({ "Content-Type": "application/json" }),
          body: JSON.stringify({
            status: event.data.status,
            risk_level: latestData ? latestData.risk_level : "UNKNOWN",
            latitude: userCoords ? userCoords.lat : null,
            longitude: userCoords ? userCoords.lon : null
          })
        });
      }
    });
  } catch (err) { console.error("Push setup failed:", err); }
}

// ---------------- Init ----------------

async function refreshAll() {
  await loadStatus();
  await loadHistory();
}

async function init() {
  await loadCurrentUser();
  await loadContacts();

  userCoords = await getUserLocation();
  if (userCoords) {
    await saveLocationToServer(userCoords.lat, userCoords.lon);
    initMap(userCoords.lat, userCoords.lon);
    const placeName = await getLocationName(userCoords.lat, userCoords.lon);
    document.getElementById("location-label").textContent = placeName;
  } else {
    initMap(22.9734, 78.6569);
    document.getElementById("location-label").textContent = "Location unavailable — showing India overview";
  }

  await refreshAll();
  setupPushNotifications();

  setInterval(refreshAll, 60000);
}

init();