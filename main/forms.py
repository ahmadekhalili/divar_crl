from django import forms

from .models import Apartment


class ApartmentAdminForm(forms.ModelForm):
    """Editable apartment fields shown on the admin card detail page."""

    is_personal = forms.BooleanField(required=False)

    class Meta:
        model = Apartment
        fields = Apartment.ADMIN_EDITABLE_FIELDS
        widgets = {
            "description": forms.Textarea(attrs={"rows": 6}),
        }
