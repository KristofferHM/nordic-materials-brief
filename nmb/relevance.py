"""Relevance model for the Nordic Materials Brief scorer.

This is editorial judgement encoded as data: which materials vocabulary, which
CPV categories and which value signals make a notice matter to a procurement,
R&D, plant or commercial manager in Nordic materials and manufacturing. It is
deliberately small, visible and tunable - the owner can audit every point the
scorer awards, because ``score_reason`` names the features that fired.

Nothing here is a rule from the policy documents; those bind the *text*, not the
selection. Terms are matched on word boundaries, case-insensitively, over the
candidate's title and raw summary.

Stdlib only, Python 3.10.
"""

from __future__ import annotations

import re

#: Materials vocabulary, grouped so one group can only score once. Nordic-language
#: stems are included because TED summaries are filed in the buyer's language.
MATERIAL_GROUPS: dict[str, tuple[str, ...]] = {
    "metals": (
        "steel", "stål", "stal", "teräs", "aluminium", "aluminum", "alloy",
        "legering", "seos", "copper", "brass", "bronze", "zinc", "nickel",
        "titanium", "magnesium", "rare earth", "lithium", "cobalt", "graphite",
        "sinter", "smelting", "foundry", "casting", "gjutning", "valaminen",
        "forging", "extrusion", "rolling mill", "galvanis", "anodis", "plating",
        "welding", "svets", "hitsaus", "sveising", "svejsning", "scrap metal",
    ),
    "polymers": (
        "polymer", "plastic", "plast", "polyethylene", "polypropylene",
        "polyurethane", "pvc", "pet", "resin", "harts", "epoxy", "adhesive",
        "lim", "liima", "elastomer", "rubber", "gummi", "kumi", "foam",
        "composite", "komposit", "komposiitti", "fibre", "fiber", "kuitu",
        "carbon fibre", "carbon fiber", "glass fibre", "glass fiber",
        "injection moulding", "blow moulding", "ruiskuvalu",
    ),
    "ceramics_glass": (
        "ceramic", "keramik", "keramiikka", "porcelain", "refractory",
        "glass", "glas", "lasi", "glaze", "abrasive", "slipmedel",
    ),
    "minerals": (
        "cement", "sementti", "concrete", "betong", "betoni", "mortar",
        "aggregate", "ballast", "gravel", "grus", "sora", "sand", "crushed stone",
        "limestone", "kalksten", "granite", "marble", "asphalt", "asfalt",
        "bitumen", "gypsum", "gips", "lime", "mineral", "mineraler", "ore",
        "concentrate", "slag", "fly ash", "soil", "jord", "maa-aines",
        "insulation", "isolering", "eriste", "mineral wool", "stenull",
    ),
    "wood_paper": (
        "timber", "wood", "trä", "puu", "plywood", "fibreboard", "pulp", "massa",
        "sellu", "paper", "papper", "paperi", "board", "packaging material",
        "förpackning", "emballage", "biochar", "biokol",
    ),
    "chemicals": (
        "chemical", "kemikalie", "kemikaali", "catalyst", "katalysator",
        "solvent", "lösningsmedel", "coating", "beläggning", "pinnoite",
        "paint", "färg", "maali", "pigment", "additive", "lubricant",
        "smörjmedel", "voiteluaine", "water-treatment chemical", "deicing",
        "reagent", "reagens", "gas", "gases", "hydrogen", "vätgas", "syngas",
    ),
    "energy_materials": (
        "battery", "batteri", "akku", "cathode", "anode", "electrolyte",
        "electrolyser", "electrolyzer", "fuel cell", "bränslecell",
        "polttokenno", "solar cell", "photovoltaic", "solcell", "aurinkopaneeli",
        "semiconductor", "halvledare", "puolijohde", "wafer", "magnet",
        "permanent magnet", "superconductor", "graphene", "grafen",
    ),
    "recycling": (
        "recycl", "återvinn", "gjenvinning", "genbrug", "kierrät",
        "circular", "cirkulär", "sirkulær", "waste-derived", "secondary raw",
        "remanufactur", "återbruk",
    ),
}

#: CPV categories (the middle segment of a TED notice title) that sit inside the
#: brief's sector. Matched as lowercase substrings.
INDUSTRY_CPV: tuple[tuple[str, float], ...] = (
    ("construction materials and associated items", 0.24),
    ("construction structures and materials", 0.24),
    ("gravel, sand, crushed stone and aggregates", 0.24),
    ("chemical products", 0.22),
    ("specialised chemical products", 0.22),
    ("industrial machinery", 0.22),
    ("machinery for mining, quarrying, construction equipment", 0.22),
    ("metal", 0.22),
    ("steel", 0.24),
    ("pumps, valves, taps and metal containers", 0.18),
    ("industrial robots", 0.16),
    ("cnc lathe", 0.16),
    ("machine tools", 0.18),
    ("welding", 0.18),
    ("electrical machinery, apparatus, equipment and consumables", 0.14),
    ("distance-heating pipes", 0.16),
    ("air filters", 0.14),
    ("water-treatment chemicals", 0.20),
    ("miscellaneous special-trade construction work", 0.12),
    ("construction work", 0.10),
    ("technical inspection and testing services", 0.12),
    ("research and development services", 0.10),
    ("research consultancy services", 0.10),
    ("laboratory, optical and precision equipments", 0.06),
    ("railway and tramway locomotives", 0.10),
    ("wheeled loaders", 0.10),
    ("tractors", 0.06),
    ("heavy-duty motor vehicles", 0.04),
    ("ships and boats", 0.04),
    ("machinery and apparatus for filtering or purifying gases", 0.16),
    ("repair and maintenance services", 0.08),
)

#: CPV categories that are plainly outside the brief's sector. A notice can still
#: score through its materials vocabulary; this only removes the category credit.
SERVICE_CPV: tuple[str, ...] = (
    "cleaning", "snow-clearing", "refuse", "sewage", "cesspool", "sludge",
    "medical", "pharmaceuticals", "software", "information systems",
    "grounds maintenance", "catering", "hotel", "insurance", "banking",
    "legal services", "education", "training", "real estate", "audit",
    "translation", "security services", "postal", "telecommunication",
    "printing", "furniture", "clothing", "food", "beverages", "tobacco",
    "sports", "cultural", "library", "architectural", "engineering services",
    "development consultancy", "snow", "winter maintenance", "tourism",
    "advertising", "recruitment", "travel", "passenger transport",
)

#: CPV categories that *are* a materials purchase: the category itself names a
#: material or a material product form, so a notice filed under it is in scope even
#: when its summary names no material. Deliberately narrow. The two generic
#: construction categories ("construction materials and associated items",
#: "construction structures and materials; auxiliary products to construction") are
#: **excluded**: they are junk drawers that also hold door-lock cylinders, container
#: adapters and HVAC trade goods, and treating them as decisive let three off-sector
#: tenders into the live 2026-W49 selection (see docs/runbook.md Appendix E).
MATERIALS_CPV: tuple[str, ...] = (
    "gravel, sand, crushed stone and aggregates",
    "chemical products",
    "specialised chemical products",
    "water-treatment chemicals",
    "steel",
    "metal",
    "pumps, valves, taps and metal containers",
    "welding",
    "distance-heating pipes",
    "industrial machinery",
)

#: Currency amounts as filed in Nordic notice summaries.
_AMOUNT_RE = re.compile(
    r"\b(?:EUR|NOK|SEK|DKK|MEUR|MNOK|MSEK|MDKK|euro|kroner|kronor)\b"
    r"[\s:]{0,3}([0-9][0-9\s.,]{2,})",
    re.IGNORECASE,
)
_ENGLISH_STOPWORDS = (
    "the", "and", "of", "for", "with", "is", "are", "to", "in", "on", "by",
    "that", "this", "will", "shall", "from", "as", "at", "be", "or",
)

#: Markers that a summary is filed in a Nordic language. Their presence is what
#: stops a Danish or Finnish sentence being quoted into an English issue.
_NORDIC_MARKERS = (
    " og ", " och ", " att ", " ikke ", " inte ", " på ", " med ", " till ",
    " för ", " som ", " blev ", " skal ", " av ", " fra ", " til ", " er ",
    " der ", " det ", " denne ", " sekä ", " ja ", " tai ", " kanssa ",
    " mukaan ", " hankinnan ", " udbud ", " upphandling ", " anskaffelse ",
)


def _material_groups(text: str) -> list[tuple[str, list[str]]]:
    low = " " + text.lower() + " "
    hits: list[tuple[str, list[str]]] = []
    for group, terms in MATERIAL_GROUPS.items():
        matched = [t for t in terms if re.search(r"(?<![a-z])" + re.escape(t), low)]
        if matched:
            hits.append((group, matched[:4]))
    return hits


#: A material word may end in a plural or a common inflection and still be a word:
#: plastic/plastics, recycl/recycling, galvanis/galvanised. Anything longer is a
#: different word (pet -> petroleum), which is why the gate needs its own matcher.
_INFLECTION = r"(?:s|es|ed|ing|er|ers)?"
#: Nordic languages compound: "bromssand" is sand, "bergkross" is crushed rock. A
#: term may therefore carry a compound stem in front of it, never behind it.
#: "sand" still cannot match "Sandviken" (the letters follow the term) and "pet"
#: still cannot match "petroleum" (they follow it too).
_COMPOUND = r"(?:[a-z]{2,})?"

_PARENTHETICAL = re.compile(r"\([^)]*\)")


def _strip_parentheticals(text: str) -> str:
    """Drop bracketed asides before the scope test.

    A CPV name's parenthesis is an exclusion or a disambiguation, not subject
    matter: "Laboratory, optical and precision equipments (excl. glasses)" is not a
    glass purchase, and "Construction structures and materials (except electric
    apparatus)" is not a materials purchase by virtue of the bracket. Matching the
    bracket as if it were the goods is how lab equipment reached the live
    2026-W49 selection.
    """
    return _PARENTHETICAL.sub(" ", text or "")


def _strict_material_groups(text: str) -> list[tuple[str, list[str]]]:
    """Whole-word materials vocabulary match, for the scope gate.

    The scorer uses :func:`_material_groups`, which matches terms as prefixes; that
    over-generosity is harmless when it only adds ranking points. A gate cannot
    inherit it, so here each term must be a complete word plus at most a plural or
    inflection suffix.
    """
    low = " " + (text or "").lower() + " "
    hits: list[tuple[str, list[str]]] = []
    for group, terms in MATERIAL_GROUPS.items():
        matched: list[str] = []
        for term in terms:
            pattern = r"(?<![a-z])" + _COMPOUND + re.escape(term) + _INFLECTION + r"(?![a-z])"
            if re.search(pattern, low):
                matched.append(term)
        if matched:
            hits.append((group, matched[:4]))
    return hits


def cpv_class(cpv: str) -> tuple[str, float]:
    """Classify the CPV category segment: ('industry'|'service'|'other', weight)."""
    low = (cpv or "").lower()
    for needle, weight in INDUSTRY_CPV:
        if needle in low:
            return "industry", weight
    for needle in SERVICE_CPV:
        if needle in low:
            return "service", -0.20
    return "other", 0.0


def has_materials_signal(text: str, cpv: str) -> tuple[bool, str]:
    """Is this notice actually about a material?

    Returns ``(True, reason)`` when the record carries a materials signal and
    ``(False, reason)`` when it does not.

    Stricter than the scorer's vocabulary match on purpose. The scorer matches terms
    as prefixes over free text, which is right for ranking (an over-generous .07 is
    harmless) but wrong for a gate: ``pet`` matches "Petroleum", ``sand`` matches
    "Sandviken", ``lim`` matches "limit". Here every term must stand as a word, with
    only a plural or inflection suffix (``plastic``/``plastics``, ``recycl``/
    ``recycling``), and the *purchase subject* must be a sector category:

    * no CPV category at all (a rule, a funding call, a capacity announcement) -
      the text itself must name a material;
    * a sector CPV category (:data:`INDUSTRY_CPV`) - plus either a materials word in
      the record or a category that is itself the material (:data:`MATERIALS_CPV`);
    * any other CPV category - out, however many material words the summary holds.
      A tender for stainless-steel dental instruments is filed under medical
      equipment, not because a materials buyer chose it.
    """
    strict = _strict_material_groups(_strip_parentheticals(text or ""))
    cpv_low = (cpv or "").lower()
    cpv_materials = any(needle in cpv_low for needle in MATERIALS_CPV)
    kind, _weight = cpv_class(cpv)

    if strict:
        names = ", ".join(group for group, _ in strict[:3])
        vocabulary = f"materials vocabulary ({names})"
    else:
        vocabulary = ""

    if not cpv_low.strip():
        if vocabulary:
            return True, vocabulary
        return False, "no materials signal: no category and no materials word in the record"
    if kind != "industry":
        return (
            False,
            f"no materials signal: CPV category is not a materials category ({cpv_low[:60]})",
        )
    if vocabulary:
        return True, vocabulary
    if cpv_materials:
        return True, f"materials CPV category ({cpv_low[:60]})"
    return (
        False,
        f"no materials signal: generic sector CPV ({cpv_low[:60]}) and no materials word in the record",
    )


def value_magnitude(text: str) -> float:
    """Largest currency amount stated in the text, or 0.0 when none is stated."""
    biggest = 0.0
    for m in _AMOUNT_RE.finditer(text or ""):
        raw = m.group(1)
        digits = re.sub(r"[^0-9]", "", raw)
        if not digits:
            continue
        try:
            amount = float(digits)
        except ValueError:  # pragma: no cover - defensive
            continue
        biggest = max(biggest, amount)
    return biggest


def english_score(text: str) -> float:
    """0..1 heuristic: how much of the summary reads as English.

    Used only to decide whether a summary can be quoted in an English issue. It
    never decides that a notice is unimportant - a Nordic-language summary is a
    perfectly good notice, it just cannot be quoted without translation, and this
    pipeline does not translate.

    Distinct English function words raise the score; Nordic function words - which
    appear in Danish, Swedish, Norwegian and Finnish prose whatever the subject -
    pull it down, so a Danish sentence that happens to contain "for" scores zero.
    """
    if not text or not text.strip():
        return 0.0
    words = text.lower().split()
    if len(words) < 8:
        return 0.0
    distinct = sum(1 for sw in _ENGLISH_STOPWORDS if sw in set(words))
    base = min(distinct / 6.0, 1.0)
    low = " " + " ".join(words) + " "
    nordic = sum(low.count(marker) for marker in _NORDIC_MARKERS)
    penalty = min(nordic * 0.25, 1.0)
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return 0.0
    ascii_ratio = sum(1 for c in letters if ord(c) < 128) / len(letters)
    return round(max(0.0, (base - penalty) * ascii_ratio), 3)
