from django.urls import path

from .classifier_view import classifier_view

urlpatterns = [path("classifier/", classifier_view, name="classifier")]
