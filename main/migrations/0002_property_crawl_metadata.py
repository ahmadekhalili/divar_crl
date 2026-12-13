from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("main", "0001_initial")]

    operations = [
        operation
        for model_name in ("apartment", "vila", "zaminkolangy")
        for operation in (
            migrations.AddField(
                model_name=model_name,
                name="last_crawled_at",
                field=models.DateTimeField(blank=True, db_index=True, null=True),
            ),
            migrations.AddField(
                model_name=model_name,
                name="crawl_errors",
                field=models.JSONField(blank=True, default=list),
            ),
            migrations.AddField(
                model_name=model_name,
                name="crawl_warnings",
                field=models.JSONField(blank=True, default=list),
            ),
        )
    ]
