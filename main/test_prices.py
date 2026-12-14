from decimal import Decimal
from unittest import TestCase as UnitTestCase

from django.db import IntegrityError, transaction
from django.test import TestCase, TransactionTestCase
from django.db.migrations.executor import MigrationExecutor
from django.db import connection

from .forms import ApartmentAdminForm
from .models import Apartment, Vila, ZaminKolangy
from .prices import format_toman, parse_toman_v1
from .services.redis_consumer import save_to_postgres


class PriceParserTests(UnitTestCase):
    def test_real_source_formats_and_scaled_units(self):
        cases = (
            ("\u200f۹,۳۰۰,۰۰۰,۰۰۰ تومان", "9300000000.00"),
            ("١٦٩٬٠٩٠٬٠٠٠ تومان", "169090000.00"),
            ("۹ میلیارد و ۳۰۰ میلیون تومان", "9300000000.00"),
            ("۱٫۵ میلیارد تومان", "1500000000.00"),
            ("9\u202f300\u202f000\u202f000", "9300000000.00"),
            ("۱۲٫۵۰ تومان", "12.50"),
            ("۱۲۵ ریال", "12.50"),
            ("0", "0.00"),
            ("رایگان", "0.00"),
            (Decimal("9999999999999999999999.99"), "9999999999999999999999.99"),
        )
        for text, expected in cases:
            with self.subTest(text=text):
                actual = parse_toman_v1(text)
                self.assertIsInstance(actual, Decimal)
                self.assertEqual(actual, Decimal(expected))

    def test_unspecified_is_null_and_never_zero(self):
        for text in (None, "", "—", "توافقی", "قیمت توافقی", "تماس بگیرید"):
            with self.subTest(text=text):
                self.assertIsNone(parse_toman_v1(text))

    def test_no_silent_rounding_negative_values_or_guessed_numbers(self):
        for text in ("-100", "12,34 تومان", "1.001", "1." + "0" * 100 + "1", "1e3", "NaN", Decimal("Infinity"), True, "قیمت ۳ اتاق", "1 میلیارد 20", "10000000000000000000000"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_toman_v1(text)

    def test_display_groups_persian_digits_and_preserves_zero(self):
        self.assertEqual(format_toman(Decimal("9300000000.00")), "۹,۳۰۰,۰۰۰,۰۰۰ تومان")
        self.assertEqual(format_toman(Decimal("0.00")), "۰ تومان")
        self.assertEqual(format_toman(Decimal("12.50")), "۱۲.۵ تومان")


class DecimalPersistenceTests(TestCase):
    def test_all_categories_store_decimal_and_keep_the_original_display(self):
        for category, model in (("apartment", Apartment), ("vila", Vila), ("zamin_kolangy", ZaminKolangy)):
            with self.subTest(category=category):
                obj = save_to_postgres({
                    "uid": "priced123", "title": "Priced listing", "is_ejare": False,
                    "url": "https://divar.ir/v/priced123",
                    "total_price": "\u200f۹,۳۰۰,۰۰۰,۰۰۰ تومان", "price_per_meter": "١٦٩٬٠٩٠٬٠٠٠ تومان",
                }, category)
                obj = model.objects.get(pk=obj.pk)
                self.assertIsInstance(obj.total_price, Decimal)
                self.assertEqual(obj.total_price, Decimal("9300000000.00"))
                self.assertEqual(obj.price_per_meter, Decimal("169090000.00"))
                self.assertEqual(obj.raw_data["total_price"], "\u200f۹,۳۰۰,۰۰۰,۰۰۰ تومان")
                self.assertEqual(obj.display_price("total_price"), "\u200f۹,۳۰۰,۰۰۰,۰۰۰ تومان")

    def test_bad_price_does_not_discard_a_card_and_negotiable_is_not_zero(self):
        obj = save_to_postgres({"uid": "priced123", "title": "Valid title", "total_price": "توافقی", "price_per_meter": "invalid amount"}, "apartment")
        obj.refresh_from_db()
        self.assertIsNone(obj.total_price)
        self.assertIsNone(obj.price_per_meter)
        self.assertTrue(any(message.startswith("price_per_meter:") for message in obj.crawl_errors))
        self.assertEqual(obj.display_price("total_price"), "توافقی")
        self.assertEqual(obj.raw_data["price_per_meter"], "invalid amount")

    def test_admin_form_keeps_text_input_and_accepts_the_old_price_format(self):
        obj = Apartment.objects.create(uid="priced123", title="Listing", is_ejare=False,
                                       url="https://divar.ir/v/priced123", total_price=Decimal("9300000000"),
                                       raw_data={"total_price": "\u200f۹,۳۰۰,۰۰۰,۰۰۰ تومان"})
        form = ApartmentAdminForm(instance=obj)
        self.assertIn("۹,۳۰۰,۰۰۰,۰۰۰ تومان", str(form["total_price"]))
        self.assertIn('type="text"', str(form["total_price"]))
        bound = ApartmentAdminForm({"title": "Listing", "total_price": "۱۲,۵۰۰ تومان", "price_per_meter": "۲۵۰٫۵۰ تومان"}, instance=obj)
        self.assertTrue(bound.is_valid(), bound.errors)
        bound.save()
        obj.refresh_from_db()
        self.assertEqual(obj.total_price, Decimal("12500.00"))
        self.assertEqual(obj.price_per_meter, Decimal("250.50"))
        self.assertEqual(obj.display_price("total_price"), "۱۲,۵۰۰ تومان")

    def test_zero_price_is_not_reported_as_missing(self):
        obj = save_to_postgres({"uid": "zero123", "title": "Zero", "total_price": "0", "price_per_meter": "0"}, "apartment")
        self.assertFalse(any(message.startswith(("total_price:", "price_per_meter:")) for message in obj.crawl_warnings))

    def test_database_rejects_negative_prices(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Apartment.objects.create(uid="negative", title="Listing", is_ejare=False,
                                     url="https://divar.ir/v/negative", total_price=Decimal("-1"))

    def test_postgres_preserves_the_full_supported_decimal_precision(self):
        if connection.vendor != "postgresql":
            self.skipTest("SQLite cannot demonstrate PostgreSQL numeric precision")
        value = Decimal("9999999999999999999999.99")
        obj = save_to_postgres({"uid": "precise123", "title": "Precise", "total_price": str(value), "price_per_meter": "0.01"}, "apartment")
        obj.refresh_from_db()
        self.assertEqual(obj.total_price, value)
        self.assertEqual(obj.price_per_meter, Decimal("0.01"))


class DecimalPriceMigrationTests(TransactionTestCase):
    old = [("main", "0003_property_raw_data")]
    new = [("main", "0004_decimal_prices")]

    def migrate(self, targets):
        executor = MigrationExecutor(connection)
        executor.migrate(targets)
        return executor.loader.project_state(targets).apps

    def setUp(self):
        self.apps = self.migrate(self.old)
        self.addCleanup(self.migrate, MigrationExecutor(connection).loader.graph.leaf_nodes("main"))

    def test_migration_converts_old_text_and_can_restore_it_exactly(self):
        original = "\u200f۹,۳۰۰,۰۰۰,۰۰۰ تومان"
        for name in ("Apartment", "Vila", "ZaminKolangy"):
            self.apps.get_model("main", name).objects.create(
                uid="old123", title="Old listing", is_ejare=False, url="https://divar.ir/v/old123",
                total_price=original, price_per_meter="توافقی", raw_data={"custom": "keep"},
            )
            self.apps.get_model("main", name).objects.create(
                uid="bad123", title="Bad price listing", is_ejare=False, url="https://divar.ir/v/bad123",
                total_price="not a price", price_per_meter="", raw_data={},
            )
        apps = self.migrate(self.new)
        for name in ("Apartment", "Vila", "ZaminKolangy"):
            row = apps.get_model("main", name).objects.get(uid="old123")
            self.assertEqual(row.total_price, Decimal("9300000000.00"))
            self.assertIsNone(row.price_per_meter)
            self.assertEqual(row.raw_data["custom"], "keep")
            self.assertEqual(row.raw_data["_decimal_prices_v1"]["fields"]["total_price"], original)
            bad = apps.get_model("main", name).objects.get(uid="bad123")
            self.assertIsNone(bad.total_price)
            self.assertIsNone(bad.price_per_meter)
            self.assertTrue(any(message.startswith("total_price:") for message in bad.crawl_errors))
        apps = self.migrate(self.old)
        for name in ("Apartment", "Vila", "ZaminKolangy"):
            row = apps.get_model("main", name).objects.get(uid="old123")
            self.assertEqual(row.total_price, original)
            self.assertEqual(row.price_per_meter, "توافقی")
            self.assertEqual(row.raw_data, {"custom": "keep"})
            bad = apps.get_model("main", name).objects.get(uid="bad123")
            self.assertEqual(bad.total_price, "not a price")
            self.assertEqual(bad.price_per_meter, "")
            self.assertEqual(bad.crawl_errors, [])
