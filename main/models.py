from django.db import models
from django.core.validators import MinValueValidator
from decimal import Decimal

from .prices import display_price


class Property(models.Model):
    uid = models.CharField(max_length=64, unique=True)
    phone = models.BigIntegerField(null=True, blank=True)
    agency = models.CharField(max_length=255, blank=True)
    mahale = models.CharField(max_length=255, blank=True)
    is_personal = models.BooleanField(null=True, blank=True)
    is_ejare = models.BooleanField()
    title = models.CharField(max_length=255, blank=True)
    metraj = models.CharField(max_length=50, blank=True)
    total_price = models.DecimalField(max_digits=24, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal(0))])
    price_per_meter = models.DecimalField(max_digits=24, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal(0))])
    description = models.TextField(blank=True)
    tags = models.JSONField(default=list, blank=True)
    rough_time = models.CharField(max_length=255, blank=True)  # تاریخ انتشار آگهی در دیوار
    rough_time_update = models.CharField(max_length=255, blank=True)  # آخرین بروزرسانی
    rough_address = models.CharField(max_length=255, blank=True)   
    vadie = models.CharField(max_length=100, blank=True)
    ejare = models.CharField(max_length=100, blank=True)
    vadie_exchange = models.CharField(max_length=100, blank=True)
    image_srcs = models.JSONField(default=list, blank=True)
    image_paths = models.JSONField(default=list, blank=True)
    map_paths = models.JSONField(default=list, blank=True)
    map_tiles_urls = models.JSONField(default=list, blank=True)
    map_tiles_buildings = models.JSONField(default=dict, blank=True)
    url = models.URLField(max_length=1000)
    expired = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)  # Propery obj creation datetime of 
    updated_at = models.DateTimeField(auto_now=True)
    last_crawled_at = models.DateTimeField(null=True, blank=True, db_index=True)
    crawl_errors = models.JSONField(default=list, blank=True)
    crawl_warnings = models.JSONField(default=list, blank=True)
    raw_data = models.JSONField(default=dict, blank=True)

    class Meta:
        abstract = True
        constraints = [
            models.CheckConstraint(condition=models.Q(total_price__gte=0) | models.Q(total_price__isnull=True), name="%(app_label)s_%(class)s_total_price_nonnegative"),
            models.CheckConstraint(condition=models.Q(price_per_meter__gte=0) | models.Q(price_per_meter__isnull=True), name="%(app_label)s_%(class)s_price_per_meter_nonnegative"),
        ]

    def display_price(self, field, empty=""):
        return display_price(getattr(self, field), self.raw_data, field, empty=empty)

    def __str__(self):
        return f"{self.uid} — {self.title}" if self.title else self.uid


class Apartment(Property):
    ADMIN_EDITABLE_FIELDS = (
        "title",
        "metraj",
        "age",
        "otagh",
        "total_price",
        "price_per_meter",
        "description",
        "is_personal",
    )

    age = models.CharField(max_length=50, blank=True)
    otagh = models.CharField(max_length=50, blank=True)
    floor_number = models.CharField(max_length=50, blank=True)
    general_features = models.JSONField(default=list, blank=True)
    specs = models.JSONField(default=dict, blank=True)
    features = models.JSONField(default=list, blank=True)


class ZaminKolangy(Property):
    pass


class Vila(Property):
    age = models.CharField(max_length=50, blank=True)
    otagh = models.CharField(max_length=50, blank=True)
    general_features = models.JSONField(default=list, blank=True)
    specs = models.JSONField(default=dict, blank=True)
    features = models.JSONField(default=list, blank=True)
    zamin_metraj = models.CharField(max_length=50, blank=True)
