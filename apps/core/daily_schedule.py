from datetime import timedelta

from django import forms
from django.core.exceptions import ValidationError


def clean_daily_times(value, start_date, end_date, field_names):
    end_date = end_date or start_date
    if not start_date or not end_date:
        return {}
    if end_date < start_date:
        raise ValidationError("Дата окончания не может быть раньше даты начала.")
    # shortcut: limit schedules to 366 days; remove if year-long events become a real use case.
    if end_date - start_date > timedelta(days=365):
        raise ValidationError("Расписание можно создать максимум на 366 дней.")
    if not isinstance(value, dict):
        raise ValidationError("Укажите время для каждого дня мероприятия.")

    normalized = {}
    day = start_date
    while day <= end_date:
        raw = value.get(day.isoformat(), {})
        if not isinstance(raw, dict):
            raise ValidationError("Проверьте время для каждого дня мероприятия.")
        if "start" in field_names and "start" not in raw and "time" in raw:
            raw = {**raw, "start": raw["time"]}
        times = {}
        for name in field_names:
            try:
                parsed = forms.TimeField(required=False).clean(raw.get(name, ""))
            except ValidationError as exc:
                raise ValidationError("Укажите корректное время для каждого дня.") from exc
            times[name] = parsed.strftime("%H:%M") if parsed else ""
        if times.get("start") and times.get("end") and times["end"] < times["start"]:
            message = f"Время окончания {day.strftime('%d.%m.%Y')} раньше времени начала."
            raise ValidationError(message)
        normalized[day.isoformat()] = times
        day += timedelta(days=1)

    if set(value) - set(normalized):
        raise ValidationError("Расписание содержит даты вне периода мероприятия.")
    return normalized


def day_time(value):
    return forms.TimeField(required=False).clean(value) if value else None


def schedule_for_display(
    start_date, end_date, schedule, legacy_start=None, legacy_end=None, legacy_time=None
):
    end_date = end_date or start_date
    result = []
    day = start_date
    while day <= end_date:
        raw = schedule.get(day.isoformat(), {}) if isinstance(schedule, dict) else {}
        first_day = day == start_date
        result.append(
            {
                "date": day,
                "start_time": day_time(raw.get("start"))
                if "start" in raw
                else day_time(raw.get("time"))
                if "time" in raw
                else (legacy_start if first_day else None),
                "end_time": day_time(raw.get("end"))
                if "end" in raw
                else (legacy_end if first_day else None),
                "time": day_time(raw.get("time"))
                if "time" in raw
                else (legacy_time if first_day else None),
            }
        )
        day += timedelta(days=1)
    return result
