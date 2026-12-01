import json
from pathlib import Path

import folium
from branca.element import MacroElement
from jinja2 import Template


# ==================================================
# PATHS
# ==================================================

BASE_DIR = Path(__file__).resolve().parent.parent

DATA_FILE = BASE_DIR / "data" / "noise_profiles.json"
OUTPUT_DIR = BASE_DIR / "output"
OUTPUT_FILE = OUTPUT_DIR / "bielsko_biala_noise_map.html"

OUTPUT_DIR.mkdir(exist_ok=True)


# ==================================================
# LOAD AND VALIDATE PROFILES
# ==================================================

with open(DATA_FILE, "r", encoding="utf-8") as file:
    data = json.load(file)

profiles = data["profiles"]

if not profiles:
    raise ValueError("Brak profili w noise_profiles.json")

profile_ids = [p["id"] for p in profiles]

if len(profile_ids) != len(set(profile_ids)):
    raise ValueError("Identyfikatory profili muszą być unikalne.")

for profile in profiles:
    if not profile.get("levels"):
        raise ValueError(f"Profil {profile['id']} nie ma poziomów hałasu.")

    for level in profile["levels"]:
        if level["radius_m"] <= 0:
            raise ValueError(
                f"Niepoprawny promień w profilu {profile['id']}"
            )


# ==================================================
# MAP SETTINGS
# ==================================================

START_LAT = 49.8225
START_LON = 19.0444

ACTIVE_PROFILE_ID = "graven_hill_s3"

if ACTIVE_PROFILE_ID not in profile_ids:
    ACTIVE_PROFILE_ID = profiles[0]["id"]

noise_map = folium.Map(
    location=[START_LAT, START_LON],
    zoom_start=12,
    tiles="OpenStreetMap"
)


# ==================================================
# SOURCE MARKER
# ==================================================

marker = folium.Marker(
    location=[START_LAT, START_LON],
    tooltip="Przeciągnij, aby przesunąć źródło",
    popup="Źródło hałasu",
    draggable=True,
    icon=folium.Icon(
        color="red",
        icon="volume-up",
        prefix="fa"
    )
)

marker.add_to(noise_map)


# ==================================================
# CREATE CIRCLES FOR ALL PROFILES
# Draw only outlines to keep every ring visible.
# ==================================================

circle_objects = {}

for profile in profiles:

    profile_id = profile["id"]
    circle_objects[profile_id] = []

    for level in profile["levels"]:

        circle = folium.Circle(
            location=[START_LAT, START_LON],
            radius=level["radius_m"],
            color=level["color"],
            weight=3,
            fill=False,
            opacity=0,
            tooltip=f"{level['db']} dB(A)"
        )

        circle.add_to(noise_map)
        circle_objects[profile_id].append(circle)


# ==================================================
# PROFILE CONTROL
# ==================================================

profile_data = [
    {
        "id": p["id"],
        "name": p["name"],
        "location": p.get("location", ""),
        "source": p.get("source", ""),
        "scenario": p.get("scenario", ""),
        "period": p.get("period", ""),
        "method": p.get("method", ""),
        "status": p.get("status", ""),
        "levels": p["levels"]
    }
    for p in profiles
]


class NoiseProfileControl(MacroElement):

    def __init__(
        self,
        marker,
        circle_objects,
        profiles,
        active_id
    ):
        super().__init__()

        self._name = "NoiseProfileControl"

        self.marker_name = marker.get_name()

        self.circle_names = {
            profile_id: [
                circle.get_name()
                for circle in circles
            ]
            for profile_id, circles in circle_objects.items()
        }

        self.profiles = profiles
        self.active_id = active_id

        self._template = Template(r"""
        {% macro script(this, kwargs) %}

        const marker = {{ this.marker_name }};
        const circleNames = {{ this.circle_names | tojson }};
        const profiles = {{ this.profiles | tojson }};
        const initialProfileId = {{ this.active_id | tojson }};

        const STORAGE_PREFIX = "noise_mapper_v2_";

        let activeProfileId = initialProfileId;
        const circles = {};

        // ------------------------------------------
        // Circle references
        // ------------------------------------------

        Object.keys(circleNames).forEach(function(profileId) {
            circles[profileId] = circleNames[profileId].map(
                function(name) {
                    return window[name];
                }
            );
        });


        // ------------------------------------------
        // Load saved profile settings
        // ------------------------------------------

        profiles.forEach(function(profile) {

            const saved = localStorage.getItem(
                STORAGE_PREFIX + profile.id
            );

            if (!saved) return;

            try {
                const savedLevels = JSON.parse(saved);

                profile.levels.forEach(function(level, index) {

                    if (!savedLevels[index]) return;

                    level.db = Number(savedLevels[index].db);
                    level.radius_m = Number(savedLevels[index].radius_m);
                    level.color = savedLevels[index].color;

                });

            } catch (error) {
                console.warn(
                    "Nie można odczytać ustawień profilu:",
                    profile.id,
                    error
                );
            }
        });


        // ------------------------------------------
        // Panel
        // ------------------------------------------

        const control = L.control({
            position: "topright"
        });

        control.onAdd = function() {

            const div = L.DomUtil.create(
                "div",
                "noise-control"
            );

            div.style.cssText = `
                background: white;
                padding: 14px;
                border-radius: 9px;
                box-shadow: 0 1px 7px rgba(0,0,0,.35);
                width: 290px;
                max-height: 75vh;
                overflow-y: auto;
                font-size: 13px;
            `;

            const options = profiles.map(function(profile) {
                return `
                    <option value="${profile.id}">
                        ${profile.name}
                    </option>
                `;
            }).join("");

            div.innerHTML = `
                <div style="font-weight:bold;font-size:15px;margin-bottom:8px">
                    Data Center Noise Mapper
                </div>

                <label>Aktywny profil</label>

                <select id="profileSelector"
                    style="width:100%;padding:7px;margin:5px 0 10px">
                    ${options}
                </select>

                <div id="profileScenario"
                    style="font-weight:bold;margin-bottom:5px"></div>

                <div id="profileSource"
                    style="font-size:11px;color:#666;margin-bottom:5px"></div>

                <div id="profileStatus"
                    style="font-size:11px;color:#a65b00;margin-bottom:10px"></div>

                <hr>

                <div style="font-weight:bold;margin-bottom:8px">
                    Legenda i edycja stref
                </div>

                <div id="noiseEditor"></div>

                <button id="resetProfile"
                    style="width:100%;padding:7px;margin-top:10px;cursor:pointer">
                    Przywróć wartości domyślne
                </button>

                <hr>

                <b>Położenie źródła</b>
                <div id="coordinates" style="margin-top:5px"></div>
            `;

            L.DomEvent.disableClickPropagation(div);
            L.DomEvent.disableScrollPropagation(div);

            return div;
        };

        control.addTo({{ this._parent.get_name() }});


        // ------------------------------------------
        // Update circles
        // ------------------------------------------

        function updateCircles(profileId) {

            const profile = profiles.find(
                p => p.id === profileId
            );

            circles[profileId].forEach(function(circle, index) {

                const level = profile.levels[index];

                circle.setRadius(Number(level.radius_m));

                circle.setStyle({
                    color: level.color,
                    opacity: profileId === activeProfileId ? 0.95 : 0
                });

                circle.setTooltipContent(
                    level.db + " dB(A) – " +
                    level.radius_m + " m"
                );

            });
        }


        // ------------------------------------------
        // Legend / editor
        // ------------------------------------------

        function renderEditor(profile) {

            const editor = document.getElementById("noiseEditor");

            editor.innerHTML = profile.levels.map(
                function(level, index) {

                    return `
                        <div style="
                            padding:8px 0;
                            border-bottom:1px solid #ddd;
                        ">

                            <div style="
                                font-weight:bold;
                                margin-bottom:5px;
                            ">
                                <span style="
                                    display:inline-block;
                                    width:12px;
                                    height:12px;
                                    border-radius:50%;
                                    background:${level.color};
                                    margin-right:6px;
                                "></span>
                                ${level.db} dB(A)
                                <span style="font-weight:normal;color:#666">
                                    – ${level.radius_m} m
                                </span>
                            </div>

                            <div style="
                                display:grid;
                                grid-template-columns:1fr 1fr;
                                gap:6px;
                            ">

                                <label style="font-size:11px">
                                    Poziom dB(A)
                                    <input
                                        type="number"
                                        min="0"
                                        max="150"
                                        step="1"
                                        value="${level.db}"
                                        data-index="${index}"
                                        data-field="db"
                                        style="width:100%;box-sizing:border-box"
                                    >
                                </label>

                                <label style="font-size:11px">
                                    Promień (m)
                                    <input
                                        type="number"
                                        min="1"
                                        max="100000"
                                        step="5"
                                        value="${level.radius_m}"
                                        data-index="${index}"
                                        data-field="radius_m"
                                        style="width:100%;box-sizing:border-box"
                                    >
                                </label>

                            </div>

                            <label style="
                                display:block;
                                font-size:11px;
                                margin-top:5px;
                            ">
                                Kolor
                                <input
                                    type="color"
                                    value="${level.color}"
                                    data-index="${index}"
                                    data-field="color"
                                    style="width:100%;height:25px"
                                >
                            </label>

                        </div>
                    `;
                }
            ).join("");
        }


        // ------------------------------------------
        // Profile metadata
        // ------------------------------------------

        function renderProfileInfo(profile) {

            document.getElementById(
                "profileScenario"
            ).textContent = profile.scenario || "";

            document.getElementById(
                "profileSource"
            ).textContent = profile.source || "";

            document.getElementById(
                "profileStatus"
            ).textContent =
                profile.status === "provisional_estimate"
                ? "UWAGA: promienie są estymacjami wstępnymi."
                : "";
        }


        // ------------------------------------------
        // Switch active profile
        // ------------------------------------------

        function updateProfile(profileId) {

            activeProfileId = profileId;

            const profile = profiles.find(
                p => p.id === profileId
            );

            Object.keys(circles).forEach(function(id) {

                circles[id].forEach(function(circle) {

                    circle.setStyle({
                        opacity: id === profileId ? 0.95 : 0
                    });

                });
            });

            updateCircles(profileId);
            renderProfileInfo(profile);
            renderEditor(profile);
        }


        // ------------------------------------------
        // Edit profile values
        // ------------------------------------------

        document.getElementById("noiseEditor").addEventListener(
            "change",
            function(event) {

                const input = event.target;

                if (!input.dataset.index) return;

                const index = Number(input.dataset.index);
                const field = input.dataset.field;

                const profile = profiles.find(
                    p => p.id === activeProfileId
                );

                const level = profile.levels[index];

                if (field === "color") {

                    level.color = input.value;

                } else {

                    const value = Number(input.value);

                    if (!Number.isFinite(value) || value <= 0) {
                        alert("Wartość musi być większa od zera.");
                        renderEditor(profile);
                        return;
                    }

                    level[field] = value;
                }

                updateCircles(activeProfileId);
                renderEditor(profile);

                localStorage.setItem(
                    STORAGE_PREFIX + profile.id,
                    JSON.stringify(profile.levels)
                );
            }
        );


        // ------------------------------------------
        // Reset active profile
        // ------------------------------------------

        document.getElementById("resetProfile").addEventListener(
            "click",
            function() {

                const profile = profiles.find(
                    p => p.id === activeProfileId
                );

                const savedDefaults = profiles.find(
                    p => p.id === activeProfileId
                );

                // Reload defaults from embedded JSON.
                // Keep an immutable initial copy.
                const original = originalProfiles.find(
                    p => p.id === activeProfileId
                );

                profile.levels = JSON.parse(
                    JSON.stringify(original.levels)
                );

                localStorage.removeItem(
                    STORAGE_PREFIX + profile.id
                );

                updateProfile(activeProfileId);
            }
        );


        // ------------------------------------------
        // Position update
        // ------------------------------------------

        function updatePosition(position) {

            Object.keys(circles).forEach(function(profileId) {

                circles[profileId].forEach(function(circle) {
                    circle.setLatLng(position);
                });

            });

            document.getElementById(
                "coordinates"
            ).textContent =
                position.lat.toFixed(6) + ", " +
                position.lng.toFixed(6);
        }

        marker.on("drag", function(event) {
            updatePosition(event.target.getLatLng());
        });

        marker.on("dragend", function(event) {
            updatePosition(event.target.getLatLng());
        });


        // ------------------------------------------
        // Initialize
        // ------------------------------------------

        const originalProfiles = JSON.parse(
            JSON.stringify(profiles)
        );

        document.getElementById(
            "profileSelector"
        ).value = activeProfileId;

        document.getElementById(
            "profileSelector"
        ).addEventListener("change", function(event) {
            updateProfile(event.target.value);
        });

        updateProfile(activeProfileId);
        updatePosition(marker.getLatLng());

        {% endmacro %}
        """)


# ==================================================
# ADD CONTROL
# ==================================================

profile_control = NoiseProfileControl(
    marker=marker,
    circle_objects=circle_objects,
    profiles=profile_data,
    active_id=ACTIVE_PROFILE_ID
)

noise_map.add_child(profile_control)


# ==================================================
# SAVE MAP
# ==================================================

noise_map.save(OUTPUT_FILE)

print("Mapa została wygenerowana:")
print(OUTPUT_FILE)
print("Liczba profili:", len(profiles))