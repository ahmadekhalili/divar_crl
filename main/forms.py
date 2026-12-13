from django import forms

from .models import Apartment
from .prices import PRICE_FIELDS, format_toman, parse_toman_v1
from decimal import Decimal


class TomanPriceWidget(forms.TextInput):
    def format_value(self, value):
        if isinstance(value, Decimal):
            return format_toman(value)
        return super().format_value(value)


class TomanPriceField(forms.DecimalField):
    widget = TomanPriceWidget

    def to_python(self, value):
        try:
            return parse_toman_v1(value)
        except ValueError as error:
            raise forms.ValidationError(str(error), code="invalid") from error


class PropertyPriceForm(forms.ModelForm):
    class Meta:
        fields = "__all__"
        field_classes = {name: TomanPriceField for name in PRICE_FIELDS}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound and self.instance.pk:
            for name in PRICE_FIELDS:
                if name in self.fields:
                    self.initial[name] = self.instance.display_price(name)


class ApartmentAdminForm(PropertyPriceForm):
    """Editable apartment fields shown on the admin card detail page."""

    is_personal = forms.BooleanField(required=False)

    class Meta(PropertyPriceForm.Meta):
        model = Apartment
        fields = Apartment.ADMIN_EDITABLE_FIELDS
        widgets = {
            "description": forms.Textarea(attrs={"rows": 6}),
        }
