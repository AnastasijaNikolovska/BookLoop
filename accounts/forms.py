import re
from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import Report, University, User
from catalog.models import Listing


class StudentRegistrationForm(UserCreationForm):
    university = forms.ModelChoiceField(
        queryset=University.objects.all(),
        empty_label="Select your university",
        required=True,
    )

    student_index = forms.CharField(
        max_length=30,
        required=True,
        label="Student index",
    )

    class Meta:
        model = User
        fields = [
            "first_name",
            "last_name",
            "email",
            "university",
            "student_index",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Other students see this name, so it cannot be empty.
        self.fields["first_name"].required = True
        self.fields["last_name"].required = True

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()

        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(
                "An account with this email already exists."
            )

        return email

    def clean(self):
        cleaned_data = super().clean()

        email = cleaned_data.get("email")
        university = cleaned_data.get("university")

        if email and university and not university.matches_email(email):
            self.add_error(
                "email",
                "Please use your university email address."
            )

        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        user.university = self.cleaned_data["university"]
        user.student_index = self.cleaned_data["student_index"]
        user.is_active = False

        if commit:
            user.save()

        return user

class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = [
            "first_name",
            "last_name",
            "phone_number",
            "share_phone_after_confirmation",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["first_name"].required = True
        self.fields["last_name"].required = True

    def clean_phone_number(self):
        phone = self.cleaned_data["phone_number"].strip()

        if phone and not re.fullmatch(r"\+?[0-9][0-9 /()-]{5,18}", phone):
            raise forms.ValidationError(
                "Enter a phone number, for example +389 70 123 456."
            )

        return phone


class ResendVerificationForm(forms.Form):
    email = forms.EmailField(label="University email")

class ReportForm(forms.ModelForm):

    class Meta:
        model = Report
        fields = [
            'reason',
            'details',
        ]

        widgets = {
            'details': forms.Textarea(attrs={
                'rows': 4,
                'placeholder': 'Describe the problem...',
                'class': 'form-control',
            }),
            'reason': forms.Select(attrs={
                'class': 'form-select',
            }),
        }

    def __init__(self, *args, reporter=None, listing=None, **kwargs):
        super().__init__(*args, **kwargs)

        self.reporter = reporter
        self.listing = listing

    def save(self, commit=True):
        report = super().save(commit=False)

        report.reporter = self.reporter
        report.listing = self.listing
        report.reported_student = self.listing.seller

        if commit:
            report.full_clean()
            report.save()

        return report