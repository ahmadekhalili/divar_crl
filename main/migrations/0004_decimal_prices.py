from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import migrations, models

from main.prices import parse_toman_v1


MODEL_NAMES = ("apartment", "vila", "zaminkolangy")
FIELDS = ("total_price", "price_per_meter")
BACKUP_KEY = "_decimal_prices_v1"


def convert_prices(apps, schema_editor):
    # v1 is an immutable parser contract. Keep its old version for migration replay.
    alias = schema_editor.connection.alias
    for name in MODEL_NAMES:
        model = apps.get_model("main", name)
        batch = []
        for row in model.objects.using(alias).only("pk", *FIELDS, "raw_data", "crawl_errors", "crawl_warnings").iterator(chunk_size=100):
            raw = dict(row.raw_data or {})
            if BACKUP_KEY in raw:
                raise ValueError(f"Price migration backup already exists for {name} pk={row.pk}")
            backup = {
                "fields": {field: getattr(row, field) for field in FIELDS},
                "crawl_errors": row.crawl_errors,
                "crawl_warnings": row.crawl_warnings,
            }
            errors, warnings = list(row.crawl_errors or []), list(row.crawl_warnings or [])
            for field in FIELDS:
                original = getattr(row, field)
                try:
                    amount = parse_toman_v1(original)
                    if amount is None and original and original.strip():
                        warnings.append(f"{field}: non-numeric price retained in raw_data")
                except ValueError as error:
                    amount = None
                    errors.append(f"{field}: {error}; original retained in raw_data")
                setattr(row, field, format(amount, "f") if amount is not None else None)
            row.crawl_errors = list(dict.fromkeys(errors))
            row.crawl_warnings = list(dict.fromkeys(warnings))
            backup["converted_errors"] = row.crawl_errors
            backup["converted_warnings"] = row.crawl_warnings
            raw[BACKUP_KEY] = backup
            row.raw_data = raw
            batch.append(row)
            if len(batch) == 100:
                model.objects.using(alias).bulk_update(batch, [*FIELDS, "raw_data", "crawl_errors", "crawl_warnings"])
                batch = []
        if batch:
            model.objects.using(alias).bulk_update(batch, [*FIELDS, "raw_data", "crawl_errors", "crawl_warnings"])


def restore_price_text(apps, schema_editor):
    alias = schema_editor.connection.alias
    for name in MODEL_NAMES:
        model = apps.get_model("main", name)
        for row in model.objects.using(alias).iterator(chunk_size=100):
            raw = dict(row.raw_data or {})
            backup = raw.pop(BACKUP_KEY, {})
            for field in FIELDS:
                current = getattr(row, field)
                if field in backup.get("fields", {}):
                    original = backup["fields"][field]
                    try:
                        unchanged = parse_toman_v1(current) == parse_toman_v1(original)
                    except ValueError:
                        unchanged = current in (None, "")
                    if unchanged:
                        current = original
                # The old string schema did not allow NULL, including for rows
                # created after this migration was originally applied.
                setattr(row, field, current if current is not None else "")
            if row.crawl_errors == backup.get("converted_errors"):
                row.crawl_errors = backup["crawl_errors"]
            if row.crawl_warnings == backup.get("converted_warnings"):
                row.crawl_warnings = backup["crawl_warnings"]
            row.raw_data = raw
            row.save(using=alias, update_fields=[*FIELDS, "raw_data", "crawl_errors", "crawl_warnings"])


class Migration(migrations.Migration):
    dependencies = [("main", "0003_property_raw_data")]

    operations = [
        migrations.AlterField(model_name=name, name=field, field=models.CharField(max_length=100, blank=True, null=True))
        for name in MODEL_NAMES for field in FIELDS
    ] + [
        migrations.RunPython(convert_prices, restore_price_text),
    ] + [
        migrations.AlterField(model_name=name, name=field, field=models.DecimalField(
            max_digits=24, decimal_places=2, blank=True, null=True,
            validators=[MinValueValidator(Decimal(0))],
        ))
        for name in MODEL_NAMES for field in FIELDS
    ] + [
        migrations.AddConstraint(model_name=name, constraint=models.CheckConstraint(
            condition=models.Q(**{field + "__gte": 0}) | models.Q(**{field + "__isnull": True}),
            name=f"main_{name}_{field}_nonnegative",
        ))
        for name in MODEL_NAMES for field in FIELDS
    ]
