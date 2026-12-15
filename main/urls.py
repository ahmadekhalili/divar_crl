from django.urls import include, path
from . import views

app_name = "main"

urlpatterns = [
    path("", include("AI.description_classifier.urls")),
    path("test/", views.Test.as_view(), name="test"),
    #path("crawl/", views.CrawlView.as_view(), name="crawl_view"),
    path("", views.admin_properties_list, name="admin_properties_list"),
    path("admin_card_detail/<str:uid>/", views.admin_card_detail, name="admin_card_detail"),
]
