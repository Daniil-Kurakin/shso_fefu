from django import forms
from django.utils.translation import gettext_lazy as _

from apps.core.daily_schedule import clean_daily_times, day_time

from .models import Event

INPUT_CLS = (
    "w-full px-4 py-2.5 rounded-xl border border-gray-300 text-sm "
    "focus:ring-2 focus:ring-blue-500 bg-white"
)


class EventForm(forms.ModelForm):
    """Форма создания и редактирования события календаря комсоставом штаба."""

    daily_times = forms.JSONField(required=False, widget=forms.HiddenInput())

    def clean_daily_times(self):
        schedule = clean_daily_times(
            self.cleaned_data.get("daily_times") or {},
            self.cleaned_data.get("event_date"),
            self.cleaned_data.get("event_end_date"),
            ("start", "end"),
        )
        return schedule

    def clean(self):
        cleaned = super().clean()
        first_day = cleaned.get("event_date")
        if first_day:
            first = cleaned.get("daily_times", {}).get(first_day.isoformat(), {})
            cleaned["start_time"] = day_time(first.get("start"))
            cleaned["end_time"] = day_time(first.get("end"))
        return cleaned

    class Meta:
        model = Event
        fields = (
            "title",
            "category",
            "organizer",
            "event_date",
            "event_end_date",
            "daily_times",
            "start_time",
            "end_time",
            "location",
            "description",
            "image",
            "url",
        )
        widgets = {
            "title": forms.TextInput(
                attrs={
                    "class": INPUT_CLS,
                    "placeholder": _("Название события (например: Спартакиада ШСО ДВФУ)"),
                }
            ),
            "category": forms.Select(attrs={"class": INPUT_CLS}),
            "organizer": forms.TextInput(
                attrs={
                    "class": INPUT_CLS,
                    "placeholder": _("Организатор (например: ШСО ДВФУ, СПО «Лав»)"),
                }
            ),
            "event_date": forms.DateInput(attrs={"class": INPUT_CLS, "type": "date"}),
            "event_end_date": forms.DateInput(attrs={"class": INPUT_CLS, "type": "date"}),
            "daily_times": forms.HiddenInput(),
            "start_time": forms.HiddenInput(),
            "end_time": forms.HiddenInput(),
            "location": forms.TextInput(
                attrs={
                    "class": INPUT_CLS,
                    "placeholder": _("Локация (например: Корпус S, Стадион, ауд. А826)"),
                }
            ),
            "description": forms.Textarea(
                attrs={
                    "class": INPUT_CLS,
                    "rows": 5,
                    "placeholder": _("Подробная программа, расписание и условия участия..."),
                    "data-rich-text": "true",
                }
            ),
            "url": forms.URLInput(
                attrs={
                    "class": INPUT_CLS,
                    "placeholder": "https://vk.com/... или форма регистрации",
                }
            ),
        }
