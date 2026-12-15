from django import forms
from .models import Message


class MessageForm(forms.ModelForm):
    class Meta:
        model = Message
        fields = ["text"]
        widgets = {
            "text": forms.Textarea(attrs={
                "class": "form-control",
                "rows": 3,
                "placeholder": "Write your message...",
            }),
        }

    def clean_text(self):
        text = self.cleaned_data["text"].strip()

        if not text:
            raise forms.ValidationError(
                "Message cannot be empty."
            )

        if len(text) > 5000:
            raise forms.ValidationError(
                "Message cannot exceed 5000 characters."
            )

        return text