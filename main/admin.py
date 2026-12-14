from django.contrib import admin

from .models import Apartment, Vila, ZaminKolangy
from .forms import PropertyPriceForm


class CrawlErrorFilter(admin.SimpleListFilter):
    title = "crawl errors"
    parameter_name = "crawl_errors"

    def lookups(self, request, model_admin):
        return (("yes", "With errors"), ("no", "Without errors"))

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.exclude(crawl_errors=[])
        if self.value() == "no":
            return queryset.filter(crawl_errors=[])
        return queryset


class PropertyAdmin(admin.ModelAdmin):
    form = PropertyPriceForm
    list_display = (
        "uid", "title", "mahale", "is_ejare", "metraj", "display_total_price",
        "expired", "crawl_ok", "last_crawled_at",
    )
    list_display_links = ("uid", "title")
    list_filter = ("is_ejare", "expired", "is_personal", CrawlErrorFilter)
    search_fields = ("=uid", "title", "mahale", "agency")
    ordering = ("-created_at", "-pk")
    date_hierarchy = "created_at"
    list_per_page = 50
    show_full_result_count = False
    readonly_fields = (
        "created_at", "updated_at", "last_crawled_at", "crawl_errors", "crawl_warnings",
    )
    property_fields = ()

    @admin.display(description="total price", ordering="total_price")
    def display_total_price(self, obj):
        return obj.display_price("total_price")

    @admin.display(boolean=True, description="Crawl OK")
    def crawl_ok(self, obj):
        return not obj.crawl_errors if obj.last_crawled_at else None

    def get_fieldsets(self, request, obj=None):
        sections = [
            ("Listing", {"fields": (
                "uid", "title", "url", "mahale", "rough_address", "rough_time", "rough_time_update",
                "is_ejare", "expired", "metraj", "description", "tags",
            )}),
            ("Price", {"fields": (
                "total_price", "price_per_meter", "vadie", "ejare", "vadie_exchange",
            )}),
            ("Advertiser", {"fields": ("phone", "agency", "is_personal")}),
        ]
        if self.property_fields:
            sections.append(("Property details", {"fields": self.property_fields}))
        sections.extend([
            ("Raw scraped data", {"classes": ("collapse",), "fields": ("raw_data",)}),
            ("Images and map", {"classes": ("collapse",), "fields": (
                "image_srcs", "image_paths", "map_paths", "map_tiles_urls", "map_tiles_buildings",
            )}),
            ("Crawl and timestamps", {"fields": self.readonly_fields}),
        ])
        return sections


@admin.register(Apartment)
class ApartmentAdmin(PropertyAdmin):
    property_fields = (
        "age", "otagh", "floor_number", "general_features", "specs", "features",
    )


@admin.register(Vila)
class VilaAdmin(PropertyAdmin):
    property_fields = (
        "age", "otagh", "zamin_metraj", "general_features", "specs", "features",
    )


@admin.register(ZaminKolangy)
class ZaminKolangyAdmin(PropertyAdmin):
    pass
