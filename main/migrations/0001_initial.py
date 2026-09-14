from django.db import migrations, models


def common_fields():
    return [
        ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
        ("uid", models.CharField(max_length=64, unique=True)),
        ("phone", models.BigIntegerField(blank=True, null=True)),
        ("agency", models.CharField(blank=True, max_length=255)),
        ("mahale", models.CharField(blank=True, max_length=255)),
        ("is_personal", models.BooleanField(blank=True, null=True)),
        ("is_ejare", models.BooleanField()),
        ("title", models.CharField(blank=True, max_length=255)),
        ("metraj", models.CharField(blank=True, max_length=50)),
        ("total_price", models.CharField(blank=True, max_length=100)),
        ("price_per_meter", models.CharField(blank=True, max_length=100)),
        ("description", models.TextField(blank=True)),
        ("tags", models.JSONField(blank=True, default=list)),
        ("rough_time", models.CharField(blank=True, max_length=255)),
        ("rough_address", models.CharField(blank=True, max_length=255)),
        ("vadie", models.CharField(blank=True, max_length=100)),
        ("ejare", models.CharField(blank=True, max_length=100)),
        ("vadie_exchange", models.CharField(blank=True, max_length=100)),
        ("image_srcs", models.JSONField(blank=True, default=list)),
        ("image_paths", models.JSONField(blank=True, default=list)),
        ("map_paths", models.JSONField(blank=True, default=list)),
        ("map_tiles_urls", models.JSONField(blank=True, default=list)),
        ("map_tiles_buildings", models.JSONField(blank=True, default=dict)),
        ("url", models.URLField(max_length=1000)),
        ("expired", models.BooleanField(db_index=True, default=False)),
        ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
        ("updated_at", models.DateTimeField(auto_now=True)),
    ]


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="Apartment",
            fields=common_fields()
            + [
                ("age", models.CharField(blank=True, max_length=50)),
                ("otagh", models.CharField(blank=True, max_length=50)),
                ("floor_number", models.CharField(blank=True, max_length=50)),
                ("general_features", models.JSONField(blank=True, default=list)),
                ("specs", models.JSONField(blank=True, default=dict)),
                ("features", models.JSONField(blank=True, default=list)),
            ],
        ),
        migrations.CreateModel(
            name="ZaminKolangy",
            fields=common_fields(),
        ),
        migrations.CreateModel(
            name="Vila",
            fields=common_fields()
            + [
                ("age", models.CharField(blank=True, max_length=50)),
                ("otagh", models.CharField(blank=True, max_length=50)),
                ("general_features", models.JSONField(blank=True, default=list)),
                ("specs", models.JSONField(blank=True, default=dict)),
                ("features", models.JSONField(blank=True, default=list)),
                ("zamin_metraj", models.CharField(blank=True, max_length=50)),
            ],
        ),
    ]
