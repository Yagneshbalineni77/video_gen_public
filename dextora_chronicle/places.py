"""Gazetteer for Chronicle maps: Uttarakhand district HQs, shrines, towns and project sites (lon, lat), passed to the
map recipe by name. The outlines themselves come from dextora_studio/kit/geo.js (Survey of India via DataMeet,
CC BY 4.0 — the recipe draws GEO.credit on every map frame). A scene names a place; it never gives coordinates."""

# (lon, lat) — district HQs, shrines, towns and project sites of Uttarakhand, plus a few anchors outside it.
PLACES = {
    "Dehradun": (78.0322, 30.3165), "Haridwar": (78.1642, 29.9457), "Rishikesh": (78.2676, 30.0869),
    "Mussoorie": (78.0664, 30.4598), "Roorkee": (77.8880, 29.8543), "Nainital": (79.4636, 29.3803),
    "Haldwani": (79.5130, 29.2183), "Rudrapur": (79.4070, 28.9845), "Kashipur": (78.9619, 29.2104),
    "Almora": (79.6591, 29.5971), "Bageshwar": (79.7710, 29.8384), "Pithoragarh": (80.2182, 29.5829),
    "Champawat": (80.0910, 29.3366), "Pauri": (78.7800, 30.1470), "Tehri": (78.4322, 30.3780),
    "New Tehri": (78.4322, 30.3780), "Uttarkashi": (78.4354, 30.7268), "Rudraprayag": (78.9811, 30.2844),
    "Chamoli": (79.3175, 30.4085), "Gopeshwar": (79.3175, 30.4085), "Karnaprayag": (79.2183, 30.2604),
    "Srinagar Garhwal": (78.7783, 30.2222), "Devprayag": (78.5980, 30.1460), "Joshimath": (79.5643, 30.5550),
    "Jyotirmath": (79.5643, 30.5550), "Kedarnath": (79.0669, 30.7346), "Badrinath": (79.4938, 30.7433),
    "Gangotri": (78.9398, 30.9947), "Yamunotri": (78.4600, 31.0140), "Gaurikund": (79.0253, 30.6528),
    "Sonprayag": (78.9990, 30.6330), "Guptkashi": (79.0760, 30.5240), "Hemkund Sahib": (79.6230, 30.6980),
    "Silkyara": (78.3870, 30.7480), "Gairsain": (79.2860, 30.0540), "Dharchula": (80.5340, 29.8470),
    "Mana": (79.4950, 30.7710), "Lipulekh": (80.7410, 30.2340), "Adi Kailash": (80.5770, 30.3150),
    "Kathgodam": (79.5170, 29.2690), "Tanakpur": (80.1100, 29.0740), "Jim Corbett": (78.7740, 29.5300),
    "Ramnagar": (79.1290, 29.3940), "Khatima": (79.9700, 28.9200), "Muzaffarnagar": (77.7085, 29.4727),
    "Rampur Tiraha": (77.6980, 29.4240), "Kotdwar": (78.5220, 29.7460), "Lansdowne": (78.6830, 29.8380),
    "Ranikhet": (79.4320, 29.6430), "Kausani": (79.6040, 29.8430), "Auli": (79.5660, 30.5280), "Kashi Vishwanath": (83.0107, 25.3109),
    "Delhi": (77.2090, 28.6139), "New Delhi": (77.2090, 28.6139), "Lucknow": (80.9462, 26.8467),
    "Chandigarh": (76.7794, 30.7333), "Shimla": (77.1734, 31.1048), "Kathmandu": (85.3240, 27.7172),
}
