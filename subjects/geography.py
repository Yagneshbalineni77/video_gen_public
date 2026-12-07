"""Geography.

NO science visuals. This is the subject that exposed why the style could not be trusted as the
gate: "Climate change and the ecosystem of the Western Ghats" scores two science keyword hits,
which was enough to override geography's base style and open the molecule door on a video about
the Western Ghats. Geography is geography however science-flavoured its vocabulary.

It renders its own mechanisms deterministically (see own_markers): the monsoon reversing with
the seasons, the Earth's interior to real depths, the atmosphere to real altitudes, the water
cycle, plate boundaries. Everything else is text cards + Veo.

India is drawn from REAL DATA, never generated: {{indiamap}} renders data/india_soi.geojson —
the Survey of India depiction, published by DataMeet under CC BY 4.0 (commercial use permitted
with attribution, which utils/india_map stamps on every frame). An image model asked for "a map
of India" returns something ~85% right — Sri Lanka missing, invented states, unverifiable
borders — and that is the worst kind of wrong: it passes a casual look and fails the aspirant who
has studied this map for years.

States (all 36, Survey of India) and rivers (Natural Earth, public domain, clipped to the SOI
boundary) are in: {{indiamap: Title :: Kerala | Tamil Nadu}} and {{indiarivers}}. Clipping to the
real polygon rather than a bbox matters — a box around India also contains the Huang He.

Still missing: districts, relief/physiography, and climate zones.
"""
from ._base import Subject

SUBJECT = Subject(
    key="geography",
    style="upsc_infographic",
    science_visuals=False,
    # geography's OWN deterministic visuals — the mechanisms it teaches (utils/geo_anim).
    # Not science objects, so the gate must not strip them; not generic cards either.
    own_markers=("monsoon", "earthlayers", "atmosphere", "watercycle", "plates", "indiamap", "indiarivers"),
    aliases=("geo",),
    topic_keywords=(
        "geography", "monsoon", "river", "mountain", "plateau", "map",
    ),
    # "climate"/"ecosystem" are deliberately NOT decisive: a genuine science video uses them too.
    decisive_keywords=("monsoon", "physiography", "plateau", "river basin", "latitude", "longitude"),
)
