from django.db import models


class Property(models.Model):
    uid = models.CharField(max_length=64, unique=True)
    phone = models.BigIntegerField(null=True, blank=True)
    agency = models.CharField(max_length=255, blank=True)
    mahale = models.CharField(max_length=255, blank=True)
    is_personal = models.BooleanField(null=True, blank=True)
    is_ejare = models.BooleanField()
    title = models.CharField(max_length=255, blank=True)
    metraj = models.CharField(max_length=50, blank=True)
    total_price = models.CharField(max_length=100, blank=True)
    price_per_meter = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    tags = models.JSONField(default=list, blank=True)
    rough_time = models.CharField(max_length=255, blank=True)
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
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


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
