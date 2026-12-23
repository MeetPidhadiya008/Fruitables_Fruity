from django.db import migrations


def update_store_email_in_faqs(apps, schema_editor):
    BotFAQ = apps.get_model("myapp", "BotFAQ")
    old_email = "meetpidhadiya@gmail.com"
    new_email = "meetpidhadiya008@gmail.com"
    for faq in BotFAQ.objects.all():
        changed = False
        if old_email in (faq.answer_gu or ""):
            faq.answer_gu = faq.answer_gu.replace(old_email, new_email)
            changed = True
        if old_email in (faq.answer_en or ""):
            faq.answer_en = faq.answer_en.replace(old_email, new_email)
            changed = True
        if changed:
            faq.save(update_fields=["answer_gu", "answer_en"])


class Migration(migrations.Migration):

    dependencies = [
        ("myapp", "0041_seed_450_testimonials"),
    ]

    operations = [
        migrations.RunPython(update_store_email_in_faqs, migrations.RunPython.noop),
    ]
