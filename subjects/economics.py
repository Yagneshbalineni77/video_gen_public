"""Economics.

No science visuals: a demand curve is not a molecule. But it is not "nothing" either -- it is an
ARGUMENT (two lines and where they cross), which draws deterministically and never hallucinates.
Veo asked for a demand curve produces a plausible chart with invented axes and garbled labels.

own_markers are in utils/econ_anim. Still missing: Lorenz curve / Gini, GDP-composition charts,
inflation trends -- all straightforward once real data is supplied.
"""
from ._base import Subject

SUBJECT = Subject(
    key="economics",
    style="upsc_infographic",
    science_visuals=False,
    own_markers=("supplydemand", "demandshift", "elasticity", "timeline"),
    aliases=("economy",),
    topic_keywords=("economy", "gdp", "inflation", "budget"),
    decisive_keywords=("inflation", "gdp", "union budget", "fiscal deficit"),
)
