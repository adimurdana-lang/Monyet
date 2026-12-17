/*
 * SiPawang Bali - Gojek/Grab-style Map & Walking Direction Engine
 */
(function (global) {
    "use strict";

    const COMPASS_ID = ["Utara", "Timur Laut", "Timur", "Tenggara", "Selatan", "Barat Daya", "Barat", "Barat Laut"];
    const COMPASS_EN = ["North", "Northeast", "East", "Southeast", "South", "Southwest", "West", "Northwest"];

    function distanceMeters(lat1, lng1, lat2, lng2) {
        const R = 6371000;
        const rLat1 = (lat1 * Math.PI) / 180;
        const rLat2 = (lat2 * Math.PI) / 180;
        const dLat = ((lat2 - lat1) * Math.PI) / 180;
        const dLng = ((lng2 - lng1) * Math.PI) / 180;
        const a =
            Math.sin(dLat / 2) ** 2 +
            Math.cos(rLat1) * Math.cos(rLat2) * Math.sin(dLng / 2) ** 2;
        return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
    }

    function bearingDeg(lat1, lng1, lat2, lng2) {
        const rLat1 = (lat1 * Math.PI) / 180;
        const rLat2 = (lat2 * Math.PI) / 180;
        const dLng = ((lng2 - lng1) * Math.PI) / 180;
        const y = Math.sin(dLng) * Math.cos(rLat2);
        const x =
            Math.cos(rLat1) * Math.sin(rLat2) -
            Math.sin(rLat1) * Math.cos(rLat2) * Math.cos(dLng);
        const brng = (Math.atan2(y, x) * 180) / Math.PI;
        return (brng + 360) % 360;
    }

    function compassLabel(deg, lang) {
        const idx = Math.round(((deg % 360) + 360) % 360 / 45) % 8;
        return lang === "en" ? COMPASS_EN[idx] : COMPASS_ID[idx];
    }

    function smoothArc(fromLat, fromLng, toLat, toLng) {
        const dLat = toLat - fromLat;
        const dLng = toLng - fromLng;
        const len = Math.hypot(dLat, dLng);
        if (len < 0.00015) {
            return [
                [fromLat, fromLng],
                [toLat, toLng],
            ];
        }
        const perpLat = -dLng / len;
        const perpLng = dLat / len;
        const arc = Math.min(len * 0.14, 0.00035);
        const pts = [];
        const steps = 12;
        for (let i = 0; i <= steps; i++) {
            const t = i / steps;
            const bend = Math.sin(t * Math.PI) * arc;
            pts.push([
                fromLat + dLat * t + perpLat * bend,
                fromLng + dLng * t + perpLng * bend,
            ]);
        }
        return pts;
    }

    function createBaseTileLayer(map) {
        if (!map || typeof L === "undefined") return null;

        const layer = L.tileLayer(
            "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
            {
                maxZoom: 19,
                attribution: "&copy; OpenStreetMap",
            }
        );
        layer.addTo(map);

        return {
            refresh: () => layer.redraw(),
        };
    }

    async function queryOsrmUrl(url, fromLat, fromLng, toLat, toLng, haversineDist) {
        const controller = new AbortController();
        const timeoutId = setTimeout(() => controller.abort(), 4000);
        try {
            const resp = await fetch(url, { signal: controller.signal });
            clearTimeout(timeoutId);
            if (!resp.ok) return null;
            const json = await resp.json();
            const route = json && json.routes && json.routes[0];
            const rawCoords =
                route && route.geometry && route.geometry.coordinates;
            const routeDist = Number(route && route.distance);
            const routeDur = Number(route && route.duration);
            if (
                !Array.isArray(rawCoords) ||
                rawCoords.length < 2 ||
                !Number.isFinite(routeDist) ||
                routeDist < Math.max(12, haversineDist * 0.7) ||
                routeDist > Math.max(haversineDist * 4.5, 650)
            ) {
                return null;
            }

            const coords = rawCoords.map(([lng, lat]) => [lat, lng]);
            const connectors = [];
            if (
                distanceMeters(fromLat, fromLng, coords[0][0], coords[0][1]) > 10
            ) {
                connectors.push([[fromLat, fromLng], coords[0]]);
            } else {
                coords[0] = [fromLat, fromLng];
            }
            const lastIdx = coords.length - 1;
            if (
                distanceMeters(
                    toLat,
                    toLng,
                    coords[lastIdx][0],
                    coords[lastIdx][1]
                ) > 10
            ) {
                connectors.push([coords[lastIdx], [toLat, toLng]]);
            } else {
                coords[lastIdx] = [toLat, toLng];
            }

            let roadName = "";
            let stepsCount = 0;
            const leg = route && route.legs && route.legs[0];
            if (leg && Array.isArray(leg.steps)) {
                stepsCount = leg.steps.length;
                for (let i = 0; i < leg.steps.length; i++) {
                    const nm = (leg.steps[i] && leg.steps[i].name) || "";
                    if (nm && nm.trim()) {
                        roadName = nm.trim();
                        break;
                    }
                }
            }

            return {
                coords,
                connectors,
                distance: Math.round(routeDist),
                durationSec: Number.isFinite(routeDur)
                    ? Math.round(routeDur)
                    : Math.round(routeDist / 1.35),
                roadName,
                stepsCount,
                bearing: bearingDeg(fromLat, fromLng, toLat, toLng),
                isRealRoute: true,
            };
        } catch (err) {
            clearTimeout(timeoutId);
            return null;
        }
    }

    async function fetchWalkingRoute(
        fromLat,
        fromLng,
        toLat,
        toLng,
        haversineDist
    ) {
        const dist = Number.isFinite(Number(haversineDist))
            ? Number(haversineDist)
            : distanceMeters(fromLat, fromLng, toLat, toLng);
        const fallback = {
            coords: smoothArc(fromLat, fromLng, toLat, toLng),
            connectors: [],
            distance: Math.round(dist),
            durationSec: Math.max(30, Math.round(dist / 1.35)),
            roadName: "",
            stepsCount: 0,
            bearing: bearingDeg(fromLat, fromLng, toLat, toLng),
            isRealRoute: false,
        };
        if (dist < 18) {
            return fallback;
        }

        const primaryUrl = `https://routing.openstreetmap.de/routed-foot/route/v1/foot/${fromLng},${fromLat};${toLng},${toLat}?overview=full&geometries=geojson&steps=true`;
        const primary = await queryOsrmUrl(
            primaryUrl,
            fromLat,
            fromLng,
            toLat,
            toLng,
            dist
        );
        if (primary) return primary;

        const secondaryUrl = `https://router.project-osrm.org/route/v1/foot/${fromLng},${fromLat};${toLng},${toLat}?overview=full&geometries=geojson&steps=true`;
        const secondary = await queryOsrmUrl(
            secondaryUrl,
            fromLat,
            fromLng,
            toLat,
            toLng,
            dist
        );
        if (secondary) return secondary;

        return fallback;
    }

    function animateStrokeIn(poly, durationMs) {
        const dur = durationMs || 650;
        if (
            !poly ||
            global.matchMedia("(prefers-reduced-motion: reduce)").matches
        )
            return;
        const path = poly.getElement && poly.getElement();
        if (!path || typeof path.getTotalLength !== "function") return;
        const totalLen = path.getTotalLength();
        if (!totalLen || !Number.isFinite(totalLen)) return;
        path.style.strokeDasharray = `${totalLen} ${totalLen}`;
        path.style.strokeDashoffset = `${totalLen}`;
        const start = performance.now();
        const step = (now) => {
            const raw = Math.min(1, (now - start) / dur);
            const eased = 1 - Math.pow(1 - raw, 3);
            path.style.strokeDashoffset = `${totalLen * (1 - eased)}`;
            if (raw < 1) {
                requestAnimationFrame(step);
            } else {
                path.style.strokeDasharray = "";
                path.style.strokeDashoffset = "";
            }
        };
        requestAnimationFrame(step);
    }

    // Leaflet membaca string tooltip sebagai HTML, jadi teks dari pengguna dibungkus elemen.
    function textLabel(text) {
        const el = document.createElement("span");
        el.textContent = text;
        return el;
    }

    function createUserPinIcon(isInvalid) {
        const cls = isInvalid ? "gojek-pin-user is-err" : "gojek-pin-user";
        return L.divIcon({
            className: "map-dot-wrap",
            html: `<div class="${cls}"><span class="gojek-user-pulse"></span><span class="gojek-user-core"></span></div>`,
            iconSize: [28, 28],
            iconAnchor: [14, 14],
        });
    }

    function createHandlerPinIcon(kind, headingDeg) {
        const deg = Number.isFinite(headingDeg) ? Math.round(headingDeg) : 0;
        const safeKind = kind || "is-pawang";
        return L.divIcon({
            className: "map-dot-wrap",
            html: `
                <div class="gojek-pin-pawang ${safeKind}">
                    <span class="gojek-heading-cone" style="transform: rotate(${deg}deg)"></span>
                    <span class="gojek-pawang-badge">
                        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                            <circle cx="12" cy="7.5" r="3.2"/>
                            <path d="M5.5 20a6.5 6.5 0 0 1 13 0"/>
                        </svg>
                    </span>
                </div>
            `,
            iconSize: [34, 34],
            iconAnchor: [17, 17],
        });
    }

    function updateHandlerHeading(marker, deg) {
        if (!marker || !Number.isFinite(deg)) return;
        const el = marker.getElement && marker.getElement();
        if (!el) return;
        const cone = el.querySelector(".gojek-heading-cone");
        if (cone) {
            cone.style.transform = `rotate(${Math.round(deg)}deg)`;
        }
    }

    function addDirectionChevrons(layer, coords, color) {
        if (!layer || !Array.isArray(coords) || coords.length < 2) return;
        const segLens = [];
        let total = 0;
        for (let i = 0; i < coords.length - 1; i++) {
            const d = distanceMeters(
                coords[i][0],
                coords[i][1],
                coords[i + 1][0],
                coords[i + 1][1]
            );
            segLens.push(d);
            total += d;
        }
        if (total < 35) return;

        const arrowCount = Math.min(5, Math.max(1, Math.floor(total / 85)));
        for (let k = 1; k <= arrowCount; k++) {
            const targetDist = (total * k) / (arrowCount + 1);
            let acc = 0;
            for (let i = 0; i < segLens.length; i++) {
                const seg = segLens[i];
                if (acc + seg >= targetDist && seg > 0) {
                    const ratio = (targetDist - acc) / seg;
                    const lat =
                        coords[i][0] +
                        (coords[i + 1][0] - coords[i][0]) * ratio;
                    const lng =
                        coords[i][1] +
                        (coords[i + 1][1] - coords[i][1]) * ratio;
                    const deg = bearingDeg(
                        coords[i][0],
                        coords[i][1],
                        coords[i + 1][0],
                        coords[i + 1][1]
                    );
                    const icon = L.divIcon({
                        className: "map-dot-wrap",
                        html: `<span class="route-chevron-icon" style="transform: rotate(${Math.round(deg)}deg); color: ${color};"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 15 12 9 18 15"/></svg></span>`,
                        iconSize: [18, 18],
                        iconAnchor: [9, 9],
                    });
                    L.marker([lat, lng], {
                        icon,
                        interactive: false,
                        keyboard: false,
                        zIndexOffset: 320,
                    }).addTo(layer);
                    break;
                }
                acc += seg;
            }
        }
    }

    function drawGojekRoute(layer, coords, opts) {
        const options = opts || {};
        if (!layer || !Array.isArray(coords) || coords.length < 2) return;
        const primaryColor = options.color || "#0f766e";
        const flowColor = options.flowColor || "#99f6e4";

        if (options.faded) {
            L.polyline(coords, {
                color: options.fadedColor || "#5eead4",
                weight: 5,
                opacity: 0.65,
                lineCap: "round",
                lineJoin: "round",
            }).addTo(layer);
            return;
        }

        if (Array.isArray(options.connectors)) {
            options.connectors.forEach((seg) => {
                L.polyline(seg, {
                    color: primaryColor,
                    weight: 3,
                    dashArray: "4 6",
                    opacity: 0.78,
                    lineCap: "round",
                }).addTo(layer);
            });
        }

        const casing = L.polyline(coords, {
            color: "#ffffff",
            weight: 9,
            opacity: 0.94,
            lineCap: "round",
            lineJoin: "round",
        }).addTo(layer);

        const core = L.polyline(coords, {
            color: primaryColor,
            weight: 5.5,
            opacity: 0.96,
            lineCap: "round",
            lineJoin: "round",
        }).addTo(layer);

        if (options.drawIn) {
            animateStrokeIn(casing, 650);
            animateStrokeIn(core, 650);
        }

        if (options.animated) {
            L.polyline(coords, {
                className: "route-flow-line",
                color: flowColor,
                weight: 3,
                dashArray: "8 14",
                opacity: 0.92,
                lineCap: "round",
            }).addTo(layer);
        }

        if (options.chevrons !== false) {
            addDirectionChevrons(layer, coords, primaryColor);
        }
    }

    function googleMapsDirUrl(fromLat, fromLng, toLat, toLng) {
        const fLat = Number(fromLat);
        const fLng = Number(fromLng);
        const tLat = Number(toLat);
        const tLng = Number(toLng);
        if (
            Number.isFinite(fLat) &&
            Number.isFinite(fLng) &&
            Number.isFinite(tLat) &&
            Number.isFinite(tLng)
        ) {
            return `https://www.google.com/maps/dir/?api=1&origin=${fLat},${fLng}&destination=${tLat},${tLng}&travelmode=walking`;
        }
        return `https://www.google.com/maps?q=${tLat},${tLng}`;
    }

    global.SiPawangMap = {
        distanceMeters,
        bearingDeg,
        compassLabel,
        smoothArc,
        createBaseTileLayer,
        fetchWalkingRoute,
        animateStrokeIn,
        textLabel,
        createUserPinIcon,
        createHandlerPinIcon,
        updateHandlerHeading,
        addDirectionChevrons,
        drawGojekRoute,
        googleMapsDirUrl,
    };
})(window);
