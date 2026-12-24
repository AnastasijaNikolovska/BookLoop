from django.db import migrations

OTHER = "Other subjects"

AREAS = {
    "Maths and statistics": """
        Mathematics, Algebra, Calculus, Geometry, Discrete mathematics,
        Numerical methods, Probability, Statistics
    """,
    "Computing": """
        Computer science, Programming, Algorithms and data structures,
        Databases, Operating systems, Computer networks, Software
        engineering, Web development, Artificial intelligence,
        Cybersecurity, Information systems
    """,
    "Natural sciences": """
        Physics, Chemistry, Organic chemistry, Biochemistry, Biology,
        Genetics, Microbiology, Ecology, Geology, Astronomy
    """,
    "Engineering": """
        Electrical engineering, Electronics, Mechanical engineering, Civil
        engineering, Chemical engineering, Industrial engineering, Materials
        science, Robotics and automation, Transport and traffic, Technical
        drawing
    """,
    "Medicine and health": """
        Medicine, Anatomy, Physiology, Pathology, Pharmacology, Pharmacy,
        Dentistry, Nursing, Public health, Physiotherapy, Veterinary
        medicine, Nutrition
    """,
    "Business and economics": """
        Economics, Business, Accounting, Finance, Marketing, Management,
        Entrepreneurship, Human resources, International trade, Tourism and
        hospitality
    """,
    "Law and politics": """
        Law, Civil law, Criminal law, Constitutional law, International law,
        European law, Political science, International relations, Public
        administration, Security studies
    """,
    "Social sciences": """
        Psychology, Sociology, Anthropology, Education, Social work,
        Journalism and media, Communication studies, Human geography
    """,
    "Humanities": """
        History, Philosophy, Archaeology, Art history, Ethics, Religious
        studies, Cultural studies
    """,
    "Languages and literature": """
        Languages, Literature, Linguistics, Macedonian language, English
        language, German language, French language, Italian language,
        Spanish language, Translation
    """,
    "Arts and design": """
        Architecture, Interior design, Graphic design, Fine arts, Fashion
        and textiles, Music, Theatre and acting, Film and photography
    """,
    "Agriculture and environment": """
        Agriculture, Food technology, Forestry, Animal science,
        Horticulture, Environmental protection
    """,
    "Sport": """
        Sports science, Physical education, Coaching
    """,
}


def add_subjects(apps, schema_editor):
    Category = apps.get_model("catalog", "Category")
    Book = apps.get_model("catalog", "Book")

    def get(name):
        # A category that already exists is kept, with all its books.
        found = Category.objects.filter(name__iexact=name).first()
        return found or Category.objects.create(name=name)

    other = get(OTHER)
    Category.objects.filter(pk=other.pk).update(name=OTHER)
    done = [other.pk]

    for area_name, names in AREAS.items():
        area = get(area_name)
        done.append(area.pk)
        for name in names.split(","):
            subject = get(" ".join(name.split()))
            subject.parent = area
            subject.save()
            done.append(subject.pk)

    # Your own categories that are not in the list stay as subjects.
    Category.objects.exclude(pk__in=done).update(parent=other)
    Book.objects.filter(category=None).update(category=other)


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0004_subject_areas"),
    ]

    operations = [
        migrations.RunPython(add_subjects, migrations.RunPython.noop),
    ]