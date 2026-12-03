import re

from django import forms
from django.forms import inlineformset_factory
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.daily_schedule import clean_daily_times, day_time

from .models import (
    BookedPremise,
    CampusPremise,
    HQRequest,
    HQRequestResponse,
    PassRequest,
    PassVisitor,
    RoomBookingRequest,
)

INPUT_CLS = (
    "w-full px-4 py-2.5 rounded-xl border border-gray-300 text-sm "
    "focus:ring-2 focus:ring-blue-500 bg-white"
)


class RoomBookingRequestForm(forms.ModelForm):
    """Форма создания заявки на бронирование помещения."""

    class Meta:
        model = RoomBookingRequest
        fields = (
            "room",
            "custom_room",
            "squad",
            "event_name",
            "event_date",
            "start_time",
            "end_time",
            "expected_participants",
            "equipment_required",
        )
        widgets = {
            "room": forms.Select(attrs={"class": INPUT_CLS}),
            "custom_room": forms.TextInput(
                attrs={
                    "class": INPUT_CLS,
                    "placeholder": _("Например: А826, Коворкинг «Аякс», D504"),
                }
            ),
            "squad": forms.Select(attrs={"class": INPUT_CLS}),
            "event_name": forms.TextInput(
                attrs={"class": INPUT_CLS, "placeholder": _("Собрание отряда / Репетиция")}
            ),
            "event_date": forms.DateInput(attrs={"class": INPUT_CLS, "type": "date"}),
            "start_time": forms.TimeInput(
                attrs={"class": INPUT_CLS, "type": "time", "data-timepicker": "true"}
            ),
            "end_time": forms.TimeInput(
                attrs={"class": INPUT_CLS, "type": "time", "data-timepicker": "true"}
            ),
            "expected_participants": forms.NumberInput(
                attrs={"class": INPUT_CLS, "min": 1, "max": 500}
            ),
            "equipment_required": forms.Textarea(
                attrs={
                    "class": INPUT_CLS,
                    "rows": 3,
                    "placeholder": _("Проектор, 2 микрофона, флипчарт"),
                }
            ),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

        # Выпадающий список пока оставляем пустым по требованию заказчика
        # (список будет загружен позже)
        if self.data and self.data.get("room"):
            self.fields["room"].queryset = CampusPremise.objects.all()
        elif self.instance and self.instance.room_id:
            self.fields["room"].queryset = CampusPremise.objects.filter(pk=self.instance.room_id)
        else:
            self.fields["room"].queryset = CampusPremise.objects.none()

        self.fields["room"].required = False
        self.fields["room"].empty_label = _("— Список помещений будет доступен позже —")
        self.fields["custom_room"].required = False
        self.fields["start_time"].required = False
        self.fields["end_time"].required = False

        if user and not user.is_request_moderator:
            squad = user.get_managed_squads().first()
            self.fields["squad"].queryset = (
                self.fields["squad"].queryset.filter(pk=squad.pk)
                if squad
                else self.fields["squad"].queryset.none()
            )
            self.fields["squad"].initial = squad
            self.fields["squad"].disabled = True
            self.fields["squad"].required = True
        else:
            self.fields["squad"].required = False

    def clean(self):
        cleaned_data = super().clean()
        event_date = cleaned_data.get("event_date")
        start_time = cleaned_data.get("start_time")
        end_time = cleaned_data.get("end_time")
        room = cleaned_data.get("room")

        if start_time and end_time and start_time >= end_time:
            self.add_error(
                "end_time", _("Время окончания должно быть строго позже времени начала.")
            )

        if event_date and event_date < timezone.localdate():
            self.add_error("event_date", _("Нельзя выбрать прошедшую дату."))

        if room and event_date and start_time and end_time:
            # Проверка коллизий с одобренными бронями
            conflicts = RoomBookingRequest.objects.filter(
                room=room,
                event_date=event_date,
                status=RoomBookingRequest.Status.APPROVED,
                start_time__lt=end_time,
                end_time__gt=start_time,
            )
            if self.instance.pk:
                conflicts = conflicts.exclude(pk=self.instance.pk)

            if conflicts.exists():
                c = conflicts.first()
                c_str = f"{c.start_time.strftime('%H:%M')} – {c.end_time.strftime('%H:%M')}"
                self.add_error(
                    "room",
                    _(
                        f"Помещение «{room.name}» уже занято на это время ({c_str}) "
                        f"под «{c.event_name}». Пожалуйста, выберите другое время или аудиторию."
                    ),
                )

        return cleaned_data


class BookedPremiseForm(forms.ModelForm):
    """Форма добавления одной аудитории в заявку на бронирование."""

    class Meta:
        model = BookedPremise
        fields = ("room", "custom_room", "start_time", "end_time")
        widgets = {
            "room": forms.Select(attrs={"class": INPUT_CLS}),
            "custom_room": forms.TextInput(
                attrs={
                    "class": INPUT_CLS,
                    "placeholder": _("Например: А826, D504, Коворкинг «Аякс»"),
                }
            ),
            "start_time": forms.TimeInput(
                attrs={"class": INPUT_CLS, "type": "time", "data-timepicker": "true"}
            ),
            "end_time": forms.TimeInput(
                attrs={"class": INPUT_CLS, "type": "time", "data-timepicker": "true"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Выпадающий список пока пустой по требованию заказчика (список будет позже)
        if self.data and any(k.endswith("-room") and self.data.get(k) for k in self.data):
            self.fields["room"].queryset = CampusPremise.objects.all()
        elif self.instance and self.instance.room_id:
            self.fields["room"].queryset = CampusPremise.objects.filter(pk=self.instance.room_id)
        else:
            self.fields["room"].queryset = CampusPremise.objects.none()

        self.fields["room"].required = False
        self.fields["room"].empty_label = _("— Список помещений будет доступен позже —")
        self.fields["custom_room"].required = False
        self.fields["start_time"].required = False
        self.fields["end_time"].required = False

    def clean(self):
        cleaned_data = super().clean()
        if self.cleaned_data.get("DELETE"):
            return cleaned_data

        room = cleaned_data.get("room")
        custom_room = (cleaned_data.get("custom_room") or "").strip()
        start_time = cleaned_data.get("start_time")
        end_time = cleaned_data.get("end_time")

        # Если вся строка пустая (например, незаполненная дополнительная форма), пропускаем
        if not room and not custom_room and not start_time and not end_time:
            return cleaned_data

        if not room and not custom_room:
            self.add_error("custom_room", _("Укажите аудиторию или зал."))

        if not start_time:
            self.add_error("start_time", _("Укажите время начала."))

        if not end_time:
            self.add_error("end_time", _("Укажите время окончания."))

        if start_time and end_time and start_time >= end_time:
            self.add_error(
                "end_time", _("Время окончания должно быть строго позже времени начала.")
            )

        return cleaned_data


BookedPremiseFormSet = inlineformset_factory(
    RoomBookingRequest,
    BookedPremise,
    form=BookedPremiseForm,
    extra=1,
    can_delete=True,
)


class PassRequestForm(forms.ModelForm):
    """Форма создания заявки на пропуск."""

    data_consent = forms.BooleanField(
        required=True,
        label=_("Подтверждаю согласие субъектов ПДн на обработку данных (152-ФЗ)"),
        widget=forms.CheckboxInput(
            attrs={"class": "w-4 h-4 rounded text-blue-600 focus:ring-blue-500 border-gray-300"}
        ),
    )

    class Meta:
        model = PassRequest
        fields = (
            "squad",
            "title",
            "pass_type",
            "visit_date",
            "visit_end_date",
            "entry_point",
            "visited_objects",
            "car_make",
            "car_model",
            "car_number",
            "car_pass_reason",
            "visitor_list",
            "data_consent",
        )
        widgets = {
            "squad": forms.Select(attrs={"class": INPUT_CLS}),
            "title": forms.TextInput(
                attrs={
                    "class": INPUT_CLS,
                    "placeholder": _("Школа комсостава / Приглашённый лектор"),
                }
            ),
            "pass_type": forms.Select(attrs={"class": INPUT_CLS}),
            "visit_date": forms.DateInput(attrs={"class": INPUT_CLS, "type": "date"}),
            "visit_end_date": forms.DateInput(attrs={"class": INPUT_CLS, "type": "date"}),
            "entry_point": forms.TextInput(
                attrs={"class": INPUT_CLS, "placeholder": _("Например: Центральный КПП")}
            ),
            "visited_objects": forms.TextInput(
                attrs={"class": INPUT_CLS, "placeholder": _("Корпус А, библиотека, кампус")}
            ),
            "car_make": forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": _("Toyota")}),
            "car_model": forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": _("Camry")}),
            "car_number": forms.TextInput(
                attrs={"class": INPUT_CLS, "placeholder": _("А123ВС 125")}
            ),
            "car_pass_reason": forms.Textarea(
                attrs={
                    "class": INPUT_CLS,
                    "rows": 3,
                    "placeholder": _("Укажите причину необходимости въезда"),
                }
            ),
            "visitor_list": forms.FileInput(
                attrs={
                    "class": INPUT_CLS,
                    "accept": (
                        ".xls,.xlsx,application/vnd.ms-excel,"
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    ),
                }
            ),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        if user and not user.is_request_moderator:
            squad = user.get_managed_squads().first()
            self.fields["squad"].queryset = (
                self.fields["squad"].queryset.filter(pk=squad.pk)
                if squad
                else self.fields["squad"].queryset.none()
            )
            self.fields["squad"].initial = squad
            self.fields["squad"].disabled = True
            self.fields["squad"].required = True
        else:
            self.fields["squad"].required = False

    def clean(self):
        cleaned_data = super().clean()
        visit_date = cleaned_data.get("visit_date")
        visit_end_date = cleaned_data.get("visit_end_date")
        pass_type = cleaned_data.get("pass_type")
        has_visitor_list = bool(cleaned_data.get("visitor_list"))
        if pass_type == PassRequest.PassType.GROUP:
            cleaned_data["visit_date"] = None
            cleaned_data["visit_end_date"] = None
            visit_date = None
            visit_end_date = None
        if pass_type != PassRequest.PassType.VEHICLE:
            for name in ("entry_point", "car_make", "car_model", "car_number", "car_pass_reason"):
                cleaned_data[name] = ""
        if pass_type == PassRequest.PassType.GROUP:
            cleaned_data["visited_objects"] = ""

        if visit_date and visit_date < timezone.localdate():
            self.add_error("visit_date", _("Дата визита не может быть в прошлом."))

        if (
            pass_type in {PassRequest.PassType.INDIVIDUAL, PassRequest.PassType.VEHICLE}
            and not visit_date
        ):
            self.add_error("visit_date", _("Укажите дату визита."))

        if visit_date and visit_end_date and visit_end_date < visit_date:
            self.add_error(
                "visit_end_date", _("Дата окончания визита не может быть раньше даты начала.")
            )

        required = {
            "individual": ("visited_objects",),
            "group": (),
            "vehicle": (
                "entry_point",
                "visited_objects",
                "car_make",
                "car_model",
                "car_number",
                "car_pass_reason",
            ),
        }
        if pass_type in required:
            for name in required[pass_type]:
                if not cleaned_data.get(name):
                    self.add_error(name, _("Заполните это поле для выбранного типа пропуска."))

        if pass_type == PassRequest.PassType.GROUP and not has_visitor_list:
            self.add_error("visitor_list", _("Приложите Excel-файл со списком на проход."))
        elif pass_type != PassRequest.PassType.GROUP and has_visitor_list:
            self.add_error(
                "visitor_list", _("Excel-файл используется только для списков на проход.")
            )

        return cleaned_data


class PassVisitorForm(forms.ModelForm):
    """Форма добавления одного посетителя."""

    class Meta:
        model = PassVisitor
        fields = ("full_name", "phone")
        widgets = {
            "full_name": forms.TextInput(
                attrs={"class": INPUT_CLS, "placeholder": _("Иванов Иван Иванович")}
            ),
            "document_type": forms.Select(attrs={"class": INPUT_CLS}),
            "document_data": forms.TextInput(
                attrs={"class": INPUT_CLS, "placeholder": _("0515 123456")}
            ),
            "organization": forms.TextInput(
                attrs={"class": INPUT_CLS, "placeholder": _("ВГУЭС / г. Владивосток")}
            ),
            "phone": forms.TextInput(
                attrs={"class": INPUT_CLS, "placeholder": _("+7 (999) 000-00-00")}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["phone"].required = True

    def clean_phone(self):
        phone = self.cleaned_data["phone"].strip()
        if len(re.sub(r"\D", "", phone)) < 10:
            raise forms.ValidationError(_("Введите корректный номер телефона (не менее 10 цифр)."))
        return phone


PassVisitorFormSet = inlineformset_factory(
    PassRequest,
    PassVisitor,
    form=PassVisitorForm,
    extra=1,
    can_delete=True,
    max_num=15,
    validate_max=True,
)


class HQRequestForm(forms.ModelForm):
    """Форма создания и редактирования запроса штаба (для админов и владельца)."""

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
            cleaned["event_time"] = day_time(
                cleaned.get("daily_times", {}).get(first_day.isoformat(), {}).get("start")
            )
        return cleaned

    class Meta:
        model = HQRequest
        fields = (
            "title",
            "description",
            "image",
            "customer",
            "level",
            "dobro_ru_url",
            "event_date",
            "event_end_date",
            "daily_times",
            "event_time",
            "location",
            "status",
        )
        widgets = {
            "title": forms.TextInput(
                attrs={
                    "class": INPUT_CLS,
                    "placeholder": _("Название запроса / мероприятия"),
                }
            ),
            "description": forms.Textarea(
                attrs={
                    "class": INPUT_CLS,
                    "rows": 5,
                    "placeholder": _(
                        "Подробное описание задачи, условий участия и задач отряда..."
                    ),
                    "data-rich-text": "true",
                }
            ),
            "customer": forms.TextInput(
                attrs={
                    "class": INPUT_CLS,
                    "placeholder": _(
                        "Заказчик (например: Ректорат ДВФУ, Росмолодёжь, ВДЦ «Океан»)"
                    ),
                }
            ),
            "level": forms.Select(attrs={"class": INPUT_CLS}),
            "dobro_ru_url": forms.URLInput(
                attrs={
                    "class": INPUT_CLS,
                    "placeholder": "https://dobro.ru/event/...",
                }
            ),
            "event_date": forms.DateInput(attrs={"class": INPUT_CLS, "type": "date"}),
            "event_end_date": forms.DateInput(attrs={"class": INPUT_CLS, "type": "date"}),
            "daily_times": forms.HiddenInput(),
            "event_time": forms.HiddenInput(),
            "location": forms.TextInput(
                attrs={
                    "class": INPUT_CLS,
                    "placeholder": _("Локация (например: Корпус А, Набережная, Синий зал)"),
                }
            ),
            "status": forms.Select(attrs={"class": INPUT_CLS}),
        }


class HQRequestResponseForm(forms.ModelForm):
    """Форма отклика бойца или комсостава на запрос штаба."""

    class Meta:
        model = HQRequestResponse
        fields = ("comment",)
        widgets = {
            "comment": forms.Textarea(
                attrs={
                    "class": INPUT_CLS,
                    "rows": 3,
                    "placeholder": _(
                        "Ваш комментарий (отряд, контакты или вопросы, если необходимо)..."
                    ),
                }
            ),
        }
