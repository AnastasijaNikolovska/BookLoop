from decimal import Decimal

from django import template

register = template.Library()

TONES = ["sky", "tomato", "marigold", "plum", "pink", "teal"]

# The first line with a word from the subject's name decides the drawing.
MOTIFS = [
    ("cells", ["chem", "bio", "medic", "pharm", "health", "dent", "nurs",
               "anatom", "physio", "patholog", "genet", "ecolog", "nutrit",
               "food", "agricult", "forest", "horticult", "animal", "environ"]),
    ("grid", ["comput", "program", "software", "informat", "data", "algorithm",
              "operating", "web", "artificial", "cyber", "robot"]),
    ("shapes", ["art ", "arts", "design", "music", "psych", "architect",
                "drawing", "fashion", "theatre", "film", "sports", "physical",
                "coach"]),
    ("arcs", ["math", "algebra", "geometry", "calculus", "numerical",
              "astronom", "geograph"]),
    ("blocks", ["econom", "business", "statist", "account", "market", "financ",
                "probab", "manage", "entrepren", "resources", "trade",
                "touris"]),
    ("waves", ["physic", "electr", "mechan", "engineer", "material",
               "transport", "geolog"]),
    ("quotes", ["language", "literat", "philos", "linguist", "translat",
                "journal", "communicat", "educat", "ethic"]),
    ("columns", ["law", "histor", "politic", "archaeo", "relation", "administ",
                 "security", "sociol", "social", "anthropo", "religi",
                 "cultur"]),
]

CONDITION_LEVELS = {
    "NEW": 5, "LIKE_NEW": 4, "VERY_GOOD": 3, "GOOD": 2, "ACCEPTABLE": 1,
}


def _motif(category):
    name = category.name.lower() if category else ""
    for motif, words in MOTIFS:
        if any(word in name for word in words):
            return motif
    return "dots"


def _title_size(title):
    longest = max((len(word) for word in title.split()), default=1)
    base = 18 if len(title) <= 26 else 14 if len(title) <= 60 else 10
    return round(min(base, 200 / longest), 1)


@register.inclusion_tag("includes/cover.html")
def cover(book, small=False):
    """The book's own cover image, or a drawn cover if it has none."""
    return {
        "book": book,
        "small": small,
        "tone": TONES[book.pk % len(TONES)],
        "motif": _motif(book.category),
        "size": _title_size(book.title),
    }


@register.filter
def motif(category):
    return _motif(category)


@register.filter
def tone(number):
    return TONES[int(number) % len(TONES)]


@register.filter
def euro(value):
    """12.00 -> 12 €, 12.50 -> 12.50 €"""
    if value is None or value == "":
        return ""
    value = Decimal(value)
    if value == value.to_integral_value():
        return f"{value:.0f} €"
    return f"{value:.2f} €"


@register.filter
def person(user):
    """Elena Ilieva -> Elena I."""
    if user is None:
        return ""
    if user.anonymized_at:
        return "Deleted student"
    first, last = user.first_name.strip(), user.last_name.strip()
    if not first:
        return "Student"
    return f"{first} {last[0]}." if last else first


@register.filter
def initials(user):
    letters = (user.first_name.strip()[:1] + user.last_name.strip()[:1]).upper()
    return letters or "BL"


@register.filter
def condition_level(code):
    return CONDITION_LEVELS.get(code, 0)


@register.filter
def spine_width(listing):
    return 46 + (listing.pk * 17) % 40


@register.filter
def spine_height(listing):
    return 214 + (listing.pk * 29) % 78


@register.filter
def order_step(order):
    """How many of the four steps are done. 0 means cancelled."""
    if order.status == "COMPLETED":
        return 4 if getattr(order, "review", None) else 3
    return {"PENDING": 1, "CONFIRMED": 2}.get(order.status, 0)