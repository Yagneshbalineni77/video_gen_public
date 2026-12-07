"""Chemistry — the richest deterministic subject: rdkit structures, the periodic table, reactions."""
from ._base import Subject

SUBJECT = Subject(
    key="chemistry",
    style="chemistry_molecular",
    science_visuals=True,
    aliases=(),
    topic_keywords=(
        "reaction", "bond", "molecule", "molecular", "electron", "periodic", "acid", "base",
        "organic", "compound", "ion", "oxidation", "reduction", "equilibrium", "hydrocarbon",
        "polymer", "catalyst", "isomer", "titration", "valence",
    ),
    decisive_keywords=("periodic table", "enthalpy", "electronegativity", "ionization"),
)
