from django.db import migrations


def seed_testimonials(apps, schema_editor):
    from myapp.testimonials_data import build_450_testimonials

    Testimonial = apps.get_model("myapp", "Testimonial")
    if Testimonial.objects.count() >= 450:
        return

    existing_names = set(Testimonial.objects.values_list("customer_name", flat=True))
    to_create = [
        Testimonial(**row)
        for row in build_450_testimonials()
        if row["customer_name"] not in existing_names
    ]
    if to_create:
        Testimonial.objects.bulk_create(to_create, batch_size=500)


def unseed_testimonials(apps, schema_editor):
    Testimonial = apps.get_model("myapp", "Testimonial")
    Testimonial.objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ("myapp", "0040_add_testimonial_model"),
    ]

    operations = [
        migrations.RunPython(seed_testimonials, unseed_testimonials),
    ]
