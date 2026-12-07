"""
Build dextora_studio/kit/geo.js — the map data the canvas engine draws from (never a model's imagination).

    venv/bin/python tools/build_geo_js.py [--world path/to/ne_110m_land.geojson]

- India outline: data/india_soi.geojson — the Survey of India depiction (DataMeet, CC BY 4.0; the map scenes
  draw the credit line, which is the licence condition).
- States / UTs: data/india_states.geojson (36, current). Rivers: data/india_rivers.geojson (major ones kept).
- World land: Natural Earth 110m land (public domain), LAND ONLY — no country borders are ever drawn, so a world
  map never depicts a disputed boundary; India itself is always drawn from the official outline on top.
- Places: a gazetteer of [lon, lat] for the places a lesson may name — a scene names a place, it never gives
  coordinates.
Lines are simplified (Douglas-Peucker) to well under a pixel at 1080p.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "dextora_studio" / "kit" / "geo.js"

RIVERS = {"Ganges": "Ganga", "Yamuna": "Yamuna", "Brahmaputra": "Brahmaputra", "Dihang": "Brahmaputra",
          "Indus": "Indus", "Sutlej": "Sutlej", "Beas": "Beas", "Ravi": "Ravi", "Chenab": "Chenab",
          "Jhelum": "Jhelum", "Godävari": "Godavari", "Krishna": "Krishna", "Tungabhadra": "Tungabhadra",
          "Bhima": "Bhima", "Cauvery": "Kaveri", "Narmada": "Narmada", "Tapi": "Tapi", "Mahäna Nadï": "Mahanadi",
          "Chambal": "Chambal", "Betwa": "Betwa", "Son": "Son", "Gandak": "Gandak", "Ghäghara": "Ghaghara",
          "Tista": "Teesta", "Mahi": "Mahi", "Penner": "Penner", "Indravati": "Indravati", "Wainganga": "Wainganga",
          "Brahmani": "Brahmani", "Luhit": "Lohit", "Manas": "Manas", "Banas": "Banas"}

# [lon, lat]. Old names point to the same place (Calcutta = Kolkata …).
PLACES_INDIA = {
    "Delhi": [77.21, 28.61], "Meerut": [77.71, 28.98], "Kanpur": [80.33, 26.45], "Lucknow": [80.95, 26.85],
    "Jhansi": [78.57, 25.45], "Gwalior": [78.18, 26.22], "Bareilly": [79.43, 28.37], "Arrah": [84.66, 25.56],
    "Barrackpore": [88.38, 22.76], "Kolkata": [88.36, 22.57], "Plassey": [88.27, 23.80], "Buxar": [83.98, 25.56],
    "Panipat": [76.97, 29.39], "Mumbai": [72.88, 19.08], "Chennai": [80.27, 13.08], "Hyderabad": [78.49, 17.39],
    "Bengaluru": [77.59, 12.97], "Thiruvananthapuram": [76.94, 8.52], "Kochi": [76.27, 9.93],
    "Panaji": [73.83, 15.49], "Surat": [72.83, 21.17], "Ahmedabad": [72.57, 23.02], "Jaipur": [75.79, 26.91],
    "Amritsar": [74.87, 31.63], "Srinagar": [74.80, 34.08], "Leh": [77.58, 34.15], "Shimla": [77.17, 31.10],
    "Dehradun": [78.03, 30.32], "Chandigarh": [76.78, 30.73], "Patna": [85.14, 25.59], "Varanasi": [82.97, 25.32],
    "Prayagraj": [81.85, 25.44], "Agra": [78.01, 27.18], "Bhopal": [77.41, 23.26], "Indore": [75.86, 22.72],
    "Nagpur": [79.09, 21.15], "Raipur": [81.63, 21.25], "Ranchi": [85.31, 23.34], "Bhubaneswar": [85.82, 20.30],
    "Puri": [85.83, 19.81], "Cuttack": [85.88, 20.46], "Guwahati": [91.74, 26.14], "Shillong": [91.89, 25.58],
    "Imphal": [93.94, 24.82], "Kohima": [94.11, 25.67], "Aizawl": [92.72, 23.73], "Agartala": [91.28, 23.83],
    "Itanagar": [93.62, 27.08], "Gangtok": [88.61, 27.33], "Darjeeling": [88.26, 27.04],
    "Port Blair": [92.74, 11.62], "Kavaratti": [72.64, 10.57], "Madurai": [78.12, 9.93],
    "Visakhapatnam": [83.22, 17.69], "Vijayawada": [80.65, 16.51], "Mysuru": [76.64, 12.30],
    "Mangaluru": [74.86, 12.91], "Pune": [73.86, 18.52], "Nashik": [73.79, 20.00], "Aurangabad": [75.34, 19.88],
    "Ujjain": [75.78, 23.18], "Sanchi": [77.74, 23.48], "Bodh Gaya": [84.99, 24.70], "Gaya": [85.00, 24.79],
    "Nalanda": [85.44, 25.14], "Rajgir": [85.42, 25.03], "Vaishali": [85.13, 25.99], "Sarnath": [83.02, 25.38],
    "Kushinagar": [83.89, 26.74], "Lumbini": [83.28, 27.48], "Hampi": [76.46, 15.33], "Champaran": [84.92, 26.65],
    "Dandi": [72.80, 20.89], "Sabarmati": [72.58, 23.06], "Bardoli": [73.11, 21.12],
    "Chauri Chaura": [83.60, 26.64], "Kheda": [72.68, 22.75], "Kakori": [80.79, 26.87],
    "Sriharikota": [80.23, 13.72], "Thumba": [76.87, 8.53], "Pokhran": [71.92, 26.92],
    "Kudankulam": [77.71, 8.17], "Tarapur": [72.68, 19.83], "Kalpakkam": [80.17, 12.53], "Bhilai": [81.38, 21.21],
    "Jamshedpur": [86.20, 22.80], "Rourkela": [84.85, 22.26], "Durgapur": [87.32, 23.55], "Bokaro": [86.15, 23.67],
    "Kanyakumari": [77.54, 8.08], "Rameswaram": [79.31, 9.29], "Dwarka": [68.97, 22.24],
    "Kurukshetra": [76.88, 29.97], "Haldighati": [73.68, 24.89], "Talikota": [76.31, 16.47],
    "Srirangapatna": [76.68, 12.42], "Wandiwash": [79.61, 12.50], "Puducherry": [79.81, 11.94],
    "Mahe": [75.53, 11.70], "Karaikal": [79.84, 10.92], "Kozhikode": [75.78, 11.26],
    "Machilipatnam": [81.13, 16.17], "Vijayapura": [75.71, 16.83], "Golconda": [78.40, 17.38],
    "Ayodhya": [82.20, 26.79], "Pataliputra": [85.14, 25.59], "Jallianwala Bagh": [74.88, 31.62],
    "Jabalpur": [79.93, 23.18], "Kota": [75.86, 25.18], "Udaipur": [73.71, 24.59], "Jodhpur": [73.02, 26.24],
    "Bikaner": [73.31, 28.02], "Jaisalmer": [70.91, 26.92], "Rajkot": [70.80, 22.30], "Vadodara": [73.18, 22.31],
    "Kolhapur": [74.24, 16.70], "Belagavi": [74.50, 15.85], "Tiruchirappalli": [78.69, 10.79],
    "Coimbatore": [76.96, 11.02], "Thanjavur": [79.14, 10.79], "Mahabalipuram": [80.19, 12.62],
    "Kanchipuram": [79.70, 12.83], "Warangal": [79.59, 17.97], "Siliguri": [88.40, 26.73],
    "Dibrugarh": [94.91, 27.47], "Tezpur": [92.79, 26.63], "Mount Abu": [72.71, 24.59],
    "Kargil": [76.13, 34.56], "Siachen Glacier": [77.10, 35.42], "Shillong Plateau": [91.50, 25.50],
}
ALIASES = {"New Delhi": "Delhi", "Calcutta": "Kolkata", "Bombay": "Mumbai", "Madras": "Chennai",
           "Bangalore": "Bengaluru", "Trivandrum": "Thiruvananthapuram", "Cochin": "Kochi", "Mysore": "Mysuru",
           "Mangalore": "Mangaluru", "Poona": "Pune", "Cawnpore": "Kanpur", "Banaras": "Varanasi",
           "Benares": "Varanasi", "Allahabad": "Prayagraj", "Goa": "Panaji", "Pondicherry": "Puducherry",
           "Seringapatam": "Srirangapatna", "Calicut": "Kozhikode", "Masulipatnam": "Machilipatnam",
           "Bijapur": "Vijayapura", "Faizabad": "Ayodhya", "Baroda": "Vadodara", "Trichy": "Tiruchirappalli",
           "Tanjore": "Thanjavur", "Belgaum": "Belagavi", "Gurgaon": "Delhi"}
FEATURES_INDIA = {      # label points for regions and seas (drawn as italic labels, not dots)
    "Thar Desert": [71.2, 27.2], "Deccan Plateau": [77.2, 17.2], "Western Ghats": [74.6, 13.8],
    "Eastern Ghats": [80.6, 16.4], "Sundarbans": [88.9, 21.9], "Rann of Kutch": [70.1, 23.9],
    "Himalayas": [80.8, 30.6], "Indo-Gangetic Plain": [81.2, 26.3], "Chota Nagpur Plateau": [85.0, 23.4],
    "Malwa Plateau": [76.0, 23.6], "Aravalli Range": [74.4, 25.4], "Vindhya Range": [78.6, 24.0],
    "Satpura Range": [77.6, 21.9], "Nilgiri Hills": [76.7, 11.4], "Arabian Sea": [67.6, 15.5],
    "Bay of Bengal": [88.0, 15.0], "Indian Ocean": [78.5, 5.8], "Palk Strait": [79.7, 10.1],
    "Gulf of Mannar": [78.9, 8.7], "Gulf of Khambhat": [72.4, 21.4], "Andaman Sea": [95.5, 11.5],
}
PLACES_WORLD = {
    "Peru": [-75.0, -10.0], "Ecuador": [-78.2, -1.8], "Chile": [-71.0, -35.0], "Galapagos": [-90.5, -0.7],
    "Indonesia": [113.9, -0.8], "Australia": [134.0, -25.0], "Darwin": [130.84, -12.46],
    "Tahiti": [-149.4, -17.65], "India": [79.0, 22.0], "Sri Lanka": [80.7, 7.9], "China": [104.0, 35.0],
    "Japan": [138.0, 36.0], "Philippines": [122.0, 12.0], "Somalia": [46.0, 6.0], "East Africa": [38.0, 0.0],
    "Madagascar": [46.9, -19.0], "Arabian Peninsula": [45.0, 23.0], "Bangladesh": [90.3, 23.7],
    "Myanmar": [96.0, 21.0], "Nepal": [84.0, 28.0], "Bhutan": [90.4, 27.5], "Maldives": [73.2, 3.2],
    "USA": [-98.0, 39.0], "Brazil": [-51.0, -10.0], "South Africa": [24.0, -29.0], "Europe": [15.0, 50.0],
    "Hawaii": [-155.5, 19.6], "Pacific Ocean": [-150.0, 2.0], "Indian Ocean": [80.0, -15.0],
    "Atlantic Ocean": [-35.0, 10.0], "Arabian Sea": [64.0, 15.0], "Bay of Bengal": [88.0, 15.0],
    "Strait of Malacca": [100.5, 3.0], "Strait of Hormuz": [56.3, 26.6], "Suez Canal": [32.35, 30.6],
    "Gulf of Aden": [48.0, 12.5], "South China Sea": [114.0, 13.0], "Persian Gulf": [51.5, 27.0],
}
VIEWS = {   # [lonMin, lonMax, latMin, latMax]; the pacific view crosses 180° (longitudes shifted by +360)
    "world": [-170, 190, -58, 78], "indian_ocean": [30, 125, -42, 32], "pacific": [100, 300, -38, 38],
    "asia": [55, 150, -12, 55], "south_asia": [60, 100, 3, 38],
}


def dp(pts, tol):
    """Douglas-Peucker on [[x, y], …]."""
    if len(pts) < 3:
        return pts
    (x1, y1), (x2, y2) = pts[0], pts[-1]
    dx, dy = x2 - x1, y2 - y1
    norm = (dx * dx + dy * dy) ** 0.5 or 1e-12
    dmax, idx = 0.0, 0
    for i in range(1, len(pts) - 1):
        x, y = pts[i]
        d = abs(dy * x - dx * y + x2 * y1 - y2 * x1) / norm
        if d > dmax:
            dmax, idx = d, i
    if dmax <= tol:
        return [pts[0], pts[-1]]
    return dp(pts[: idx + 1], tol)[:-1] + dp(pts[idx:], tol)


def rings(geom):
    t, c = geom["type"], geom["coordinates"]
    if t == "Polygon":
        return [c[0]]
    if t == "MultiPolygon":
        return [p[0] for p in c]
    if t == "LineString":
        return [c]
    if t == "MultiLineString":
        return list(c)
    return []


def dp_ring(pts, tol):
    """A closed ring (first point = last) collapses under plain Douglas-Peucker: split it at the point farthest
    from its start and simplify the two halves."""
    if len(pts) > 3 and pts[0] == pts[-1]:
        x0, y0 = pts[0]
        k = max(range(len(pts)), key=lambda i: (pts[i][0] - x0) ** 2 + (pts[i][1] - y0) ** 2)
        return dp(pts[: k + 1], tol)[:-1] + dp(pts[k:], tol)
    return dp(pts, tol)


def rnd(ring, tol, min_pts=4):
    r = dp_ring([[float(x), float(y)] for x, y, *_ in ring], tol)
    return [[round(x, 3), round(y, 3)] for x, y in r] if len(r) >= min_pts else None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--world", type=Path)
    a = ap.parse_args()
    soi = json.loads((DATA / "india_soi.geojson").read_text())
    india = [r for f in soi["features"] for ring in rings(f["geometry"]) if (r := rnd(ring, 0.02))]
    states = {}
    for f in json.loads((DATA / "india_states.geojson").read_text())["features"]:
        rs = [r for ring in rings(f["geometry"]) if (r := rnd(ring, 0.03))]
        if rs:
            states[f["properties"]["name"]] = rs
    rivers: dict[str, list] = {}
    for f in json.loads((DATA / "india_rivers.geojson").read_text())["features"]:
        name = RIVERS.get(f["properties"].get("name", ""))
        if name:
            for ring in rings(f["geometry"]):
                if (r := rnd(ring, 0.02, 2)):
                    rivers.setdefault(name, []).append(r)
    world = []
    if a.world and a.world.exists():
        for f in json.loads(a.world.read_text())["features"]:
            world += [r for ring in rings(f["geometry"]) if (r := rnd(ring, 0.08))]
    geo = {"india": india, "states": states, "rivers": rivers, "world": world, "places": PLACES_INDIA,
           "aliases": ALIASES, "features": FEATURES_INDIA, "worldPlaces": PLACES_WORLD, "views": VIEWS,
           "credit": "Map: Survey of India via DataMeet (CC BY 4.0) · Natural Earth"}
    OUT.write_text("// generated by tools/build_geo_js.py — do not edit by hand\nwindow.GEO = "
                   + json.dumps(geo, separators=(",", ":")) + ";\n")
    n = lambda rs: sum(len(r) for r in rs)
    print(f"geo.js {OUT.stat().st_size / 1024:.0f} KB | india {n(india)} pts | states {len(states)} "
          f"({sum(n(v) for v in states.values())} pts) | rivers {len(rivers)} | world {n(world)} pts | "
          f"places {len(PLACES_INDIA)} + {len(PLACES_WORLD)} world")


if __name__ == "__main__":
    main()
