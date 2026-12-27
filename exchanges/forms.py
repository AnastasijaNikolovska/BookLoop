from django import forms

from catalog.models import Listing


class ProposeForm(forms.Form):
    offered = forms.ModelChoiceField(
        Listing.objects.none(),
        error_messages={
            "required": "Pick one of your books to offer.",
            "invalid_choice": "This book is no longer available. Pick another one.",
        },
    )
    cash = forms.DecimalField(
        required=False, max_digits=10, decimal_places=2,
        label="Extra money you add, in €",
        help_text="Use a minus if the other student should add money, for example -5.",
        widget=forms.NumberInput(attrs={"step": "0.01"}),
    )
    message = forms.CharField(
        required=False, max_length=500,
        widget=forms.Textarea(attrs={
            "rows": 3, "placeholder": "e.g. I can meet at the library on Thursday.",
        }),
    )

    def __init__(self, *args, books, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["offered"].queryset = books