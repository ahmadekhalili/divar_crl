from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("main", "0002_property_crawl_metadata")]

    operations = [
        migrations.AddField(
            model_name=name, name="raw_data",
            field=models.JSONField(blank=True, default=dict),
        )
        for name in ("apartment", "vila", "zaminkolangy")
    ]
