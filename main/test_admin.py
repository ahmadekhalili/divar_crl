from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import path, reverse
from django.utils import timezone
from decimal import Decimal

from .models import Apartment, Vila, ZaminKolangy


# These tests deliberately avoid importing the browser-dependent crawler views.
urlpatterns = [path("admin/", admin.site.urls)]


class PropertyAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_superuser(
            username="admin", password="test-password", email="admin@example.com"
        )
        for model in (Apartment, Vila, ZaminKolangy):
            values = dict(
                uid="property-123", title="Test listing", mahale="Test area",
                is_ejare=False, url="https://example.com/property-123",
                last_crawled_at=timezone.now(), crawl_errors=["Address unavailable"],
            )
            if model is not ZaminKolangy:
                values["specs"] = {"Kitchen": "Open"}
            model.objects.create(**values)

    def setUp(self):
        self.client.force_login(self.user)

    def test_all_property_models_have_overview_and_details(self):
        for model in (Apartment, Vila, ZaminKolangy):
            with self.subTest(model=model.__name__):
                name = model._meta.model_name
                response = self.client.get(reverse(f"admin:main_{name}_changelist"))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "Test listing")
                self.assertContains(response, "Crawl OK")
                obj = model.objects.get(uid="property-123")
                detail = self.client.get(reverse(f"admin:main_{name}_change", args=[obj.pk]))
                self.assertEqual(detail.status_code, 200)
                self.assertContains(detail, "Address unavailable")
                self.assertContains(detail, "Images and map")

    def test_search_and_error_filter(self):
        Apartment.objects.create(
            uid="other", title="Unrelated", is_ejare=True,
            url="https://example.com/other", crawl_errors=[],
        )
        url = reverse("admin:main_apartment_changelist")
        response = self.client.get(url, {"q": "property-123", "crawl_errors": "yes"})
        self.assertQuerySetEqual(
            response.context["cl"].queryset.values_list("uid", flat=True), ["property-123"]
        )
        response = self.client.get(url, {"is_ejare__exact": "1", "crawl_errors": "no"})
        self.assertQuerySetEqual(response.context["cl"].queryset.values_list("uid", flat=True), ["other"])

    def test_anonymous_cannot_access_overview(self):
        self.client.logout()
        response = self.client.get(reverse("admin:main_apartment_changelist"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response.url)

    def test_decimal_prices_keep_original_list_and_detail_display(self):
        for model in (Apartment, Vila, ZaminKolangy):
            with self.subTest(model=model.__name__):
                row = model.objects.get(uid="property-123")
                row.total_price = Decimal("9300000000.00")
                row.price_per_meter = Decimal("169090000.00")
                row.raw_data = {"total_price": "\u200f۹,۳۰۰,۰۰۰,۰۰۰ تومان", "price_per_meter": "\u200f۱۶۹,۰۹۰,۰۰۰ تومان"}
                row.save()
                name = model._meta.model_name
                response = self.client.get(reverse(f"admin:main_{name}_changelist"))
                self.assertContains(response, row.raw_data["total_price"])
                response = self.client.get(reverse(f"admin:main_{name}_change", args=[row.pk]))
                form = response.context["adminform"].form
                self.assertEqual(form.fields["total_price"].widget.input_type, "text")
                self.assertEqual(form.initial["total_price"], row.raw_data["total_price"])
                self.assertEqual(form.initial["price_per_meter"], row.raw_data["price_per_meter"])
