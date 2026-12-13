from django.test import TestCase
from django.urls import reverse
from decimal import Decimal

from .models import Apartment


class AdminCardDetailTests(TestCase):
    def setUp(self):
        self.property = Apartment.objects.create(
            uid="property-123",
            title="Old title",
            is_personal=True,
            is_ejare=False,
            url="https://example.com/property-123",
        )
        self.url = reverse(
            "main:admin_card_detail", kwargs={"uid": self.property.uid}
        )

    def test_post_updates_postgres_and_redirects(self):
        response = self.client.post(
            self.url,
            {
                "title": "New title",
                "metraj": "120",
                "age": "5",
                "otagh": "2",
                "total_price": "1000",
                "price_per_meter": "10",
                "description": "Updated description",
                # An omitted checkbox must explicitly clear the stored value.
            },
        )

        self.assertRedirects(response, self.url, fetch_redirect_response=False)
        self.property.refresh_from_db()
        self.assertEqual(self.property.title, "New title")
        self.assertEqual(self.property.metraj, "120")
        self.assertFalse(self.property.is_personal)
        self.assertEqual(self.property.total_price, Decimal("1000.00"))
        self.assertEqual(self.property.price_per_meter, Decimal("10.00"))

    def test_invalid_update_keeps_submitted_values(self):
        submitted_title = "x" * 256
        response = self.client.post(self.url, {"title": submitted_title})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'value="{submitted_title}"')
        self.property.refresh_from_db()
        self.assertEqual(self.property.title, "Old title")

    def test_list_reads_apartments_from_postgres(self):
        response = self.client.get(reverse("main:admin_properties_list"))

        self.assertContains(response, "Old title")

    def test_price_display_stays_formatted_and_zero_is_not_negotiable(self):
        self.property.total_price = Decimal("9300000000")
        self.property.raw_data = {"total_price": "\u200f۹,۳۰۰,۰۰۰,۰۰۰ تومان"}
        self.property.save()
        response = self.client.get(reverse("main:admin_properties_list"))
        self.assertContains(response, "\u200f۹,۳۰۰,۰۰۰,۰۰۰ تومان")
        self.property.total_price = Decimal(0)
        self.property.save()
        response = self.client.get(reverse("main:admin_properties_list"))
        self.assertContains(response, "۰ تومان")
