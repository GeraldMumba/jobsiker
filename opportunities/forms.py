from django import forms
from .models import Application, UserProfile


class ApplicationUpdateForm(forms.ModelForm):
    class Meta:
        model = Application
        fields = ["status", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3, "placeholder": "Add a reminder or note..."})}


class UserProfileForm(forms.ModelForm):
    class Meta:
        model = UserProfile
        fields = ["headline", "country", "fields_of_interest", "skills", "education", "experience"]
        widgets = {
            "skills": forms.Textarea(attrs={"rows": 3}),
            "education": forms.Textarea(attrs={"rows": 3}),
            "experience": forms.Textarea(attrs={"rows": 3}),
            "fields_of_interest": forms.TextInput(attrs={"placeholder": "Computer Science, Engineering, Nursing"}),
        }
