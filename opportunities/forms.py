from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm

from .models import Application, Category, UserProfile


class SignUpForm(UserCreationForm):
    email = forms.EmailField(
        required=False,
        help_text="Optional. Used if you ever need to reset your password.",
    )
    first_name = forms.CharField(
        required=False,
        max_length=150,
        label="First name",
    )

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ("username", "first_name", "email")

    def clean_email(self):
        email = (self.cleaned_data.get("email") or "").strip().lower()
        if email and get_user_model().objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email address already exists.")
        return email


class ApplicationUpdateForm(forms.ModelForm):
    class Meta:
        model = Application
        fields = ["status", "notes"]
        labels = {
            "status": "Application stage",
            "notes": "Personal notes & next steps",
        }
        widgets = {
            "notes": forms.Textarea(
                attrs={
                    "rows": 4,
                    "placeholder": "Record interview dates, required documents, contacts, or follow-up reminders...",
                }
            ),
        }


class UserProfileForm(forms.ModelForm):
    preferred_work_mode = forms.ChoiceField(
        choices=UserProfile.WorkPreference.choices,
        required=False,
        label="Preferred work arrangement",
    )
    preferred_categories = forms.ModelMultipleChoiceField(
        queryset=Category.objects.filter(is_active=True),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label="Preferred opportunity categories",
        help_text="Select the fields you want prioritised in your dashboard recommendations.",
    )

    class Meta:
        model = UserProfile
        fields = [
            "headline",
            "country",
            "preferred_location",
            "preferred_work_mode",
            "preferred_categories",
            "fields_of_interest",
            "skills",
            "education",
            "experience",
        ]
        labels = {
            "headline": "Career headline",
            "country": "Current or target country",
            "preferred_location": "Preferred city or duty station",
            "fields_of_interest": "Additional career interests",
            "skills": "Key skills",
            "education": "Education & qualifications",
            "experience": "Relevant experience",
        }
        widgets = {
            "headline": forms.TextInput(attrs={"placeholder": "e.g. Final-year Computer Science Student or Public Health Analyst"}),
            "country": forms.TextInput(attrs={"placeholder": "e.g. Zambia, South Africa, International"}),
            "preferred_location": forms.TextInput(attrs={"placeholder": "e.g. Lusaka, Nairobi, Geneva, or Remote"}),
            "fields_of_interest": forms.TextInput(attrs={"placeholder": "e.g. Software Engineering, Data Analytics, Climate Policy"}),
            "skills": forms.Textarea(attrs={"rows": 3, "placeholder": "e.g. Python, Django, SQL, Financial Modelling, Project Coordination"}),
            "education": forms.Textarea(attrs={"rows": 3, "placeholder": "Degrees, diplomas, certifications, or current studies"}),
            "experience": forms.Textarea(attrs={"rows": 3, "placeholder": "Internships, roles, volunteer work, or key projects"}),
        }

    def clean_preferred_work_mode(self):
        return self.cleaned_data.get("preferred_work_mode") or UserProfile.WorkPreference.ANY
