from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("main", "0004_decimal_prices")]

    operations = [
        migrations.AddField(
            model_name=name, name="rough_time_update",
            field=models.CharField(blank=True, max_length=255),
        )
        for name in ("apartment", "vila", "zaminkolangy")
    ]
