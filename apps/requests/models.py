import contextlib
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.bot.services.notifier import notify_user_async
from apps.core.validators import (
    validate_document_file,
    validate_image_file,
    validate_spreadsheet_file,
)


class CampusPremise(models.Model):
    """
    Помещение или зал кампуса ДВФУ, доступное для бронирования отрядами.
    (А826, А3 «Синий зал», коворкинг «Аякс», аудитории C5, E3 и др.).
    """

    class Building(models.TextChoices):
        CORPUS_A = "A", _("Корпус A (Главный)")
        CORPUS_B = "B", _("Корпус B")
        CORPUS_C = "C", _("Корпус C")
        CORPUS_D = "D", _("Корпус D")
        CORPUS_E = "E", _("Корпус E")
        CORPUS_F = "F", _("Корпус F")
        CORPUS_G = "G", _("Корпус G")
        CORPUS_M = "M", _("Корпус M (Медицинский)")
        OTHER = "other", _("Другой объект кампуса")

    name = models.CharField(_("название помещения / зала"), max_length=150)
    building = models.CharField(
        _("корпус"),
        max_length=10,
        choices=Building.choices,
        default=Building.CORPUS_A,
    )
    floor = models.PositiveSmallIntegerField(_("этаж"), null=True, blank=True)
    room_number = models.CharField(_("номер аудитории / кабинета"), max_length=20, blank=True)
    capacity = models.PositiveIntegerField(
        _("вместимость (чел.)"),
        default=30,
        help_text=_("Максимальное количество посадочных мест"),
    )
    equipment_description = models.TextField(
        _("доступное оборудование"),
        blank=True,
        help_text=_("Проектор, экран, колонки, микрофоны, флипчарт, кликер и т.д."),
    )
    is_active = models.BooleanField(
        _("доступно для бронирования"),
        default=True,
        help_text=_("Если выключено, помещение скрыто из формы подачи заявок"),
    )
    order = models.PositiveIntegerField(_("порядок в списке"), default=100)

    class Meta:
        verbose_name = _("помещение кампуса")
        verbose_name_plural = _("помещения кампуса")
        ordering = ["building", "order", "name"]

    def __str__(self):
        code = f" [{self.room_number}]" if self.room_number else ""
        return f"{self.name}{code} ({self.get_building_display()})"


class RoomBookingRequest(models.Model):
    """Заявка на бронирование аудитории или зала кампуса ДВФУ."""

    class Status(models.TextChoices):
        DRAFT = "draft", _("Черновик")
        SUBMITTED = "submitted", _("На рассмотрении")
        APPROVED = "approved", _("Одобрено")
        REJECTED = "rejected", _("Отклонено")
        CANCELLED = "cancelled", _("Отменено заявителем")

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="room_bookings",
        verbose_name=_("заявитель"),
    )
    squad = models.ForeignKey(
        "squads.Squad",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="room_bookings",
        verbose_name=_("отряд"),
        help_text=_("Укажите отряд, если бронь производится от имени отряда"),
    )
    room = models.ForeignKey(
        CampusPremise,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="bookings",
        verbose_name=_("помещение"),
    )
    custom_room = models.CharField(
        _("аудитория / зал (вручную)"),
        max_length=150,
        blank=True,
        help_text=_("Укажите номер или название аудитории"),
    )
    event_name = models.CharField(_("название мероприятия / встречи"), max_length=200)
    event_date = models.DateField(_("дата бронирования"))
    start_time = models.TimeField(_("время начала"), null=True, blank=True)
    end_time = models.TimeField(_("время окончания"), null=True, blank=True)
    expected_participants = models.PositiveIntegerField(
        _("ожидаемое число участников"),
        default=10,
    )
    equipment_required = models.TextField(
        _("требуемое оборудование"),
        blank=True,
        help_text=_("Укажите, что необходимо предоставить (проектор, микрофон и др.)"),
    )
    status = models.CharField(
        _("статус заявки"),
        max_length=20,
        choices=Status.choices,
        default=Status.SUBMITTED,
    )
    moderator_comment = models.TextField(
        _("комментарий штаба"),
        blank=True,
        help_text=_("Причина отклонения, инструкции по получению ключей или ответ заявителю"),
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_room_bookings",
        verbose_name=_("кто рассмотрел"),
    )
    reviewed_at = models.DateTimeField(_("дата рассмотрения"), null=True, blank=True)
    created_at = models.DateTimeField(_("создана"), auto_now_add=True)
    updated_at = models.DateTimeField(_("обновлена"), auto_now=True)

    class Meta:
        verbose_name = _("заявка на помещение")
        verbose_name_plural = _("заявки на помещения")
        ordering = ["-event_date", "-start_time"]

    def __str__(self):
        user_display = self.user.get_full_name() if self.user_id else "—"
        room_display = self.rooms_display
        date_str = self.event_date.strftime("%d.%m.%Y") if self.event_date else "—"
        return f"{self.event_name} — {room_display} ({date_str}) [{user_display}]"

    def get_absolute_url(self):
        return reverse("requests:room_detail", kwargs={"pk": self.pk})

    @property
    def rooms_display(self) -> str:
        items = list(self.premises.all())
        if items:
            return ", ".join(
                f"{item.room_name} ({item.start_time:%H:%M}–{item.end_time:%H:%M})"
                for item in items
            )
        if self.custom_room:
            time_part = (
                f" ({self.start_time.strftime('%H:%M')}–{self.end_time.strftime('%H:%M')})"
                if self.start_time and self.end_time
                else ""
            )
            return f"{self.custom_room}{time_part}"
        if self.room:
            time_part = (
                f" ({self.start_time.strftime('%H:%M')}–{self.end_time.strftime('%H:%M')})"
                if self.start_time and self.end_time
                else ""
            )
            return f"{self.room.name}{time_part}"
        return "—"

    def get_conflicting_bookings(self):
        """
        Поиск пересечений по времени в том же помещении на ту же дату.
        Возвращает заявки в статусе Одобрено или На рассмотрении.
        """
        if not self.room_id or not self.event_date or not self.start_time or not self.end_time:
            return RoomBookingRequest.objects.none()

        qs = RoomBookingRequest.objects.filter(
            room_id=self.room_id,
            event_date=self.event_date,
            status__in=[self.Status.SUBMITTED, self.Status.APPROVED],
            start_time__lt=self.end_time,
            end_time__gt=self.start_time,
        )
        if self.pk:
            qs = qs.exclude(pk=self.pk)
        return qs

    def has_approved_collision(self) -> bool:
        """Есть ли уже одобренная бронь на этот временной интервал."""
        return self.get_conflicting_bookings().filter(status=self.Status.APPROVED).exists()

    def clean(self):
        super().clean()
        if self.start_time and self.end_time and self.start_time >= self.end_time:
            raise ValidationError(
                {"end_time": _("Время окончания должно быть строго позже времени начала.")}
            )

        if not self.pk and self.event_date and self.event_date < timezone.localdate():
            raise ValidationError(
                {"event_date": _("Нельзя забронировать помещение на прошедшую дату.")}
            )

        # Если статус меняется на Одобрено, проверяем отсутствие коллизий с другими одобренными
        if self.status == self.Status.APPROVED and self.has_approved_collision():
            conflict = self.get_conflicting_bookings().filter(status=self.Status.APPROVED).first()
            c_time = (
                f"{conflict.start_time.strftime('%H:%M')} - {conflict.end_time.strftime('%H:%M')}"
            )
            raise ValidationError(
                _(
                    f"Коллизия: помещение уже одобрено для заявки «{conflict.event_name}» "
                    f"на {c_time}. Невозможно одобрить две пересекающиеся заявки."
                )
            )

    def approve(self, moderator, comment=""):
        self.status = self.Status.APPROVED
        self.reviewed_by = moderator
        self.reviewed_at = timezone.now()
        if comment:
            self.moderator_comment = comment
        self.clean()
        self.save()
        # Одобряем связанные помещения, если они еще на рассмотрении
        self.premises.filter(status=BookedPremise.Status.PENDING).update(
            status=BookedPremise.Status.APPROVED
        )
        self.send_premises_notification(comment=comment)

    def reject(self, moderator, comment=""):
        self.status = self.Status.REJECTED
        self.reviewed_by = moderator
        self.reviewed_at = timezone.now()
        if comment:
            self.moderator_comment = comment
        self.save()
        # Отклоняем связанные помещения, если они еще на рассмотрении
        self.premises.filter(status=BookedPremise.Status.PENDING).update(
            status=BookedPremise.Status.REJECTED
        )
        self.send_premises_notification(comment=comment)

    def send_premises_notification(self, comment=""):
        """Уведомление в Telegram-бот с раздельным выводом одобренных и отклоненных аудиторий."""
        date_str = self.event_date.strftime("%d.%m.%Y") if self.event_date else "—"
        approved = list(self.premises.filter(status=BookedPremise.Status.APPROVED))
        rejected = list(self.premises.filter(status=BookedPremise.Status.REJECTED))

        lines = [
            "📋 <b>Результат рассмотрения бронирования помещений</b>",
            f"🎯 <b>Событие:</b> {self.event_name}",
            f"📅 <b>Дата:</b> {date_str}",
            "",
        ]
        if approved:
            lines.append("✅ <b>Одобренные аудитории:</b>")
            for p in approved:
                lines.append(f"  • {p.room_name} ({p.start_time:%H:%M}–{p.end_time:%H:%M})")
            lines.append("")
        if rejected:
            lines.append("❌ <b>Отклоненные аудитории:</b>")
            for p in rejected:
                lines.append(f"  • {p.room_name} ({p.start_time:%H:%M}–{p.end_time:%H:%M})")
            lines.append("")

        if not approved and not rejected:
            if self.status == self.Status.APPROVED:
                lines.append(f"✅ <b>Помещение:</b> {self.rooms_display} — одобрено")
            else:
                lines.append(f"❌ <b>Помещение:</b> {self.rooms_display} — отклонено")
            lines.append("")

        if comment:
            lines.append(f"💬 <b>Комментарий штаба:</b> {comment}")

        notify_user_async(self.user_id, "\n".join(lines))

    def sync_status(self):
        """Синхронизирует общий статус заявки на основе статусов ее аудиторий."""
        premises = list(self.premises.all())
        if not premises:
            return
        if any(p.status == BookedPremise.Status.PENDING for p in premises):
            return
        if any(p.status == BookedPremise.Status.APPROVED for p in premises):
            self.status = self.Status.APPROVED
        else:
            self.status = self.Status.REJECTED
        if not self.reviewed_at:
            self.reviewed_at = timezone.now()
        self.save(update_fields=["status", "reviewed_at"])

    def cancel(self):
        """Отмена заявки заявителем."""
        self.status = self.Status.CANCELLED
        self.save(update_fields=["status", "updated_at"])


class BookedPremise(models.Model):
    """
    Отдельная аудитория / помещение в заявке на бронирование.
    Позволяет добавлять несколько аудиторий в одну заявку с разным временем.
    """

    class Status(models.TextChoices):
        PENDING = "pending", _("На рассмотрении")
        APPROVED = "approved", _("Одобрено")
        REJECTED = "rejected", _("Отклонено")

    booking = models.ForeignKey(
        RoomBookingRequest,
        on_delete=models.CASCADE,
        related_name="premises",
        verbose_name=_("заявка на бронирование"),
    )
    room = models.ForeignKey(
        CampusPremise,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="booked_premises",
        verbose_name=_("помещение из списка"),
    )
    custom_room = models.CharField(
        _("аудитория / зал (вручную)"),
        max_length=150,
        blank=True,
        help_text=_("Номер или название аудитории, например: А826, D504, Коворкинг «Аякс»"),
    )
    start_time = models.TimeField(_("время начала"))
    end_time = models.TimeField(_("время окончания"))
    status = models.CharField(
        _("статус согласования"),
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )

    class Meta:
        verbose_name = _("забронированная аудитория")
        verbose_name_plural = _("забронированные аудитории")
        ordering = ["start_time", "pk"]

    def __str__(self):
        name = self.room_name
        start = self.start_time.strftime("%H:%M") if self.start_time else "—"
        end = self.end_time.strftime("%H:%M") if self.end_time else "—"
        return f"{name} ({start} – {end}) [{self.get_status_display()}]"

    def approve(self):
        """Одобрение отдельной аудитории."""
        self.status = self.Status.APPROVED
        self.save(update_fields=["status"])
        self.booking.sync_status()

    def reject(self):
        """Отклонение отдельной аудитории."""
        self.status = self.Status.REJECTED
        self.save(update_fields=["status"])
        self.booking.sync_status()

    @property
    def room_name(self) -> str:
        return self.custom_room or (self.room.name if self.room else "—")

    def clean(self):
        super().clean()
        if self.start_time and self.end_time and self.start_time >= self.end_time:
            raise ValidationError(
                {"end_time": _("Время окончания должно быть строго позже времени начала.")}
            )
        if not self.room and not (self.custom_room and self.custom_room.strip()):
            raise ValidationError({"custom_room": _("Укажите номер или название аудитории.")})


class PassRequest(models.Model):
    """
    Заявка на оформление разового или временного пропуска на территорию кампуса ДВФУ.
    Соответствует требованиям 152-ФЗ с автоматической очисткой ПДн через 30 дней.
    """

    class PassType(models.TextChoices):
        INDIVIDUAL = "individual", _("Индивидуальные пропуски")
        GROUP = "group", _("Списки на проход")
        VEHICLE = "vehicle", _("Пропуск для автомобиля")

    class Status(models.TextChoices):
        DRAFT = "draft", _("Черновик")
        SUBMITTED = "submitted", _("На рассмотрении")
        APPROVED = "approved", _("Одобрено")
        REJECTED = "rejected", _("Отклонено")
        CANCELLED = "cancelled", _("Отменено заявителем")

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="pass_requests",
        verbose_name=_("заявитель"),
    )
    squad = models.ForeignKey(
        "squads.Squad",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pass_requests",
        verbose_name=_("отряд"),
    )
    title = models.CharField(
        _("цель визита / мероприятие"),
        max_length=200,
        help_text=_("Например: «Спикер на школу комсостава» или «Монтаж выставки»"),
    )
    pass_type = models.CharField(
        _("тип пропуска"),
        max_length=20,
        choices=PassType.choices,
        default=PassType.INDIVIDUAL,
    )
    visit_date = models.DateField(_("дата визита (с)"), null=True, blank=True)
    visit_end_date = models.DateField(
        _("дата окончания визита (по)"),
        null=True,
        blank=True,
        help_text=_("Заполняется для многодневных мероприятий"),
    )
    entry_point = models.CharField(
        _("КПП"),
        max_length=150,
        blank=True,
        help_text=_("Обязательно для автомобильного пропуска"),
    )
    visited_objects = models.CharField(
        _("объекты для посещения"),
        max_length=500,
        blank=True,
    )
    car_make = models.CharField(_("марка автомобиля"), max_length=80, blank=True)
    car_model = models.CharField(
        _("модель автомобиля"),
        max_length=80,
        blank=True,
        help_text=_("Обязательно для транспортных пропусков"),
    )
    car_number = models.CharField(
        _("госномер автомобиля"),
        max_length=30,
        blank=True,
        help_text=_("Например: А123ВС 125"),
    )
    car_pass_reason = models.TextField(_("обоснование пропуска автомобиля"), blank=True)
    official_note = models.FileField(
        _("служебная записка / обоснование"),
        upload_to="pass_notes/%Y/%m/",
        blank=True,
        null=True,
        validators=[validate_document_file],
        help_text=_("Скан служебной записки с подписью руководства (при наличии)"),
    )
    visitor_list = models.FileField(
        _("список посетителей (Excel)"),
        upload_to="pass_visitor_lists/%Y/%m/",
        blank=True,
        null=True,
        validators=[validate_spreadsheet_file],
        help_text=_("Обязательно для типа «Списки на проход»"),
    )
    status = models.CharField(
        _("статус заявки"),
        max_length=20,
        choices=Status.choices,
        default=Status.SUBMITTED,
    )
    moderator_comment = models.TextField(
        _("комментарий штаба"),
        blank=True,
        help_text=_("Номер служебной записки в СЭД, резолюция СБ или причина отказа"),
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_pass_requests",
        verbose_name=_("кто рассмотрел"),
    )
    reviewed_at = models.DateTimeField(_("дата рассмотрения"), null=True, blank=True)
    data_deletion_scheduled_at = models.DateField(
        _("плановая дата очистки ПДн (152-ФЗ)"),
        null=True,
        blank=True,
        help_text=_("По закону ПДн гостей удаляются через 30 дней после мероприятия"),
    )
    is_data_purged = models.BooleanField(
        _("персональные данные удалены"),
        default=False,
        help_text=_("Флаг автоматической очистки конфиденциальных данных гостей"),
    )
    created_at = models.DateTimeField(_("создана"), auto_now_add=True)
    updated_at = models.DateTimeField(_("обновлена"), auto_now=True)

    class Meta:
        verbose_name = _("заявка на пропуск")
        verbose_name_plural = _("заявки на пропуска")
        ordering = ["-visit_date", "-created_at"]

    def __str__(self):
        user_display = self.user.get_full_name() if self.user_id else "—"
        date_str = (
            self.visit_date.strftime("%d.%m.%Y")
            if self.visit_date
            else str(_("Указана в Excel-списке"))
            if self.pass_type == self.PassType.GROUP
            else "—"
        )
        return f"Пропуск: {self.title} ({date_str}) [{user_display}]"

    def save(self, *args, **kwargs):
        # Автоматический расчет срока очистки ПДн: 30 дней после даты окончания визита
        if not self.data_deletion_scheduled_at:
            target_date = self.visit_end_date or self.visit_date or timezone.localdate()
            self.data_deletion_scheduled_at = target_date + timedelta(days=30)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("requests:pass_detail", kwargs={"pk": self.pk})

    def clean(self):
        super().clean()
        if self.visit_end_date and self.visit_date and self.visit_end_date < self.visit_date:
            raise ValidationError(
                {"visit_end_date": _("Дата окончания визита не может быть раньше даты начала.")}
            )
        if self.pass_type == self.PassType.VEHICLE:
            missing = {}
            for field in (
                "entry_point",
                "visited_objects",
                "car_make",
                "car_model",
                "car_number",
                "car_pass_reason",
            ):
                if not getattr(self, field):
                    missing[field] = _("Обязательное поле для автомобильного пропуска.")
            if missing:
                raise ValidationError(missing)

    def purge_personal_data(self):
        """Очистка персональных данных в соответствии с 152-ФЗ."""
        for visitor in self.visitors.all():
            visitor.document_data = "*** ПДн очищены по истечении 30 дней (152-ФЗ) ***"
            visitor.phone = ""
            visitor.save(update_fields=["document_data", "phone"])

        if self.official_note:
            with contextlib.suppress(Exception):
                self.official_note.delete(save=False)
            self.official_note = None

        if self.visitor_list:
            with contextlib.suppress(Exception):
                self.visitor_list.delete(save=False)
            self.visitor_list = None

        self.car_number = ""
        self.car_make = ""
        self.car_model = ""
        self.car_pass_reason = ""
        self.is_data_purged = True
        self.save(
            update_fields=[
                "official_note",
                "visitor_list",
                "car_number",
                "car_make",
                "car_model",
                "car_pass_reason",
                "is_data_purged",
                "updated_at",
            ]
        )

    def approve(self, moderator, comment=""):
        self.status = self.Status.APPROVED
        self.reviewed_by = moderator
        self.reviewed_at = timezone.now()
        if comment:
            self.moderator_comment = comment
        self.save()

        # Уведомление заявителя через Telegram
        date_str = (
            self.visit_date.strftime("%d.%m.%Y")
            if self.visit_date
            else str(_("Указана в Excel-списке"))
        )
        message = (
            f"✅ <b>Заявка на пропуск одобрена!</b>\n\n"
            f"🎯 <b>Цель / мероприятие:</b> {self.title}\n"
            f"📅 <b>Дата:</b> {date_str}\n"
        )
        if self.pass_type == self.PassType.VEHICLE:
            message += (
                f"🚪 <b>КПП:</b> {self.entry_point}\n"
                f"🚗 <b>Автомобиль:</b> {self.car_make} {self.car_model}, {self.car_number}\n"
            )
        if self.visited_objects:
            message += f"📍 <b>Объекты:</b> {self.visited_objects}\n"
        if comment:
            message += f"💬 <b>Резолюция / СЭД:</b> {comment}\n"
        notify_user_async(self.user_id, message)

    def reject(self, moderator, comment=""):
        self.status = self.Status.REJECTED
        self.reviewed_by = moderator
        self.reviewed_at = timezone.now()
        if comment:
            self.moderator_comment = comment
        self.save()

        # Уведомление заявителя через Telegram
        date_str = (
            self.visit_date.strftime("%d.%m.%Y")
            if self.visit_date
            else str(_("Указана в Excel-списке"))
        )
        message = (
            f"🔴 <b>Заявка на пропуск отклонена</b>\n\n"
            f"🎯 <b>Цель:</b> {self.title}\n"
            f"📅 <b>Дата:</b> {date_str}\n"
        )
        if comment:
            message += f"💬 <b>Причина отказа:</b> {comment}\n"
        notify_user_async(self.user_id, message)

    def cancel(self):
        self.status = self.Status.CANCELLED
        self.save(update_fields=["status", "updated_at"])


@receiver(post_delete, sender=PassRequest)
def delete_pass_visitor_list(sender, instance, **kwargs):
    if instance.visitor_list:
        with contextlib.suppress(Exception):
            instance.visitor_list.delete(save=False)


class PassVisitor(models.Model):
    """
    Посетитель / гость в заявке на пропуск.
    Изолированное хранение ПДн с возможностью очистки.
    """

    class DocumentType(models.TextChoices):
        PASSPORT = "passport", _("Паспорт гражданина РФ")
        STUDENT_ID = "student_id", _("Студенческий билет стороннего вуза")
        BIRTH_CERT = "birth_certificate", _("Свидетельство о рождении")
        FOREIGN_PASSPORT = "foreign_passport", _("Заграничный паспорт")
        OTHER = "other", _("Иной документ")

    request = models.ForeignKey(
        PassRequest,
        on_delete=models.CASCADE,
        related_name="visitors",
        verbose_name=_("заявка на пропуск"),
    )
    full_name = models.CharField(_("ФИО посетителя"), max_length=200)
    document_type = models.CharField(
        _("тип документа"),
        max_length=25,
        choices=DocumentType.choices,
        default=DocumentType.PASSPORT,
    )
    document_data = models.CharField(
        _("серия, номер документа"),
        max_length=150,
        help_text=_("Серия и номер документа, удостоверяющего личность"),
    )
    organization = models.CharField(
        _("организация / город / вуз"),
        max_length=150,
        blank=True,
    )
    phone = models.CharField(_("контактный телефон"), max_length=50, blank=True)
    created_at = models.DateTimeField(_("добавлен"), auto_now_add=True)

    class Meta:
        verbose_name = _("посетитель")
        verbose_name_plural = _("список посетителей")
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.full_name} ({self.get_document_type_display()})"


class HQRequest(models.Model):
    """
    Запрос от штаба (мероприятие, задача, акция),
    на который могут откликаться бойцы и комсостав отрядов.
    """

    class Level(models.TextChoices):
        UNIVERSITY = "university", _("Вузовский")
        CITY = "city", _("Городской")
        REGIONAL = "regional", _("Региональный")
        DISTRICT = "district", _("Окружной")
        ALL_RUSSIAN = "all_russian", _("Всероссийский")
        INTERNATIONAL = "international", _("Международный")

    class Status(models.TextChoices):
        OPEN = "open", _("Открыт")
        CLOSED = "closed", _("Завершен")

    title = models.CharField(_("название запроса"), max_length=255)
    description = models.TextField(_("описание"))
    image = models.ImageField(
        _("картинка / афиша"),
        upload_to="hq_requests/%Y/%m/",
        blank=True,
        null=True,
        validators=[validate_image_file],
    )
    customer = models.CharField(
        _("заказчик"),
        max_length=255,
        help_text=_("Организация или заказчик мероприятия"),
    )
    level = models.CharField(
        _("уровень запроса"),
        max_length=30,
        choices=Level.choices,
        default=Level.UNIVERSITY,
    )
    dobro_ru_url = models.URLField(
        _("ссылка на добро.рф"),
        blank=True,
        help_text=_("Ссылка на мероприятие на dobro.ru (отображается, только если заполнена)"),
    )
    event_date = models.DateField(_("дата проведения"))
    event_end_date = models.DateField(_("дата окончания"), blank=True, null=True)
    daily_times = models.JSONField(_("время по дням"), default=dict, blank=True)
    event_time = models.TimeField(_("время проведения"), blank=True, null=True)
    location = models.CharField(_("локация"), max_length=255)
    status = models.CharField(
        _("статус"),
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_hq_requests",
        verbose_name=_("автор (администратор)"),
    )
    created_at = models.DateTimeField(_("создан"), auto_now_add=True)
    updated_at = models.DateTimeField(_("обновлен"), auto_now=True)

    class Meta:
        verbose_name = _("запрос штаба")
        verbose_name_plural = _("запросы штаба")
        ordering = ["-event_date", "-created_at"]

    def __str__(self):
        return f"{self.title} ({self.get_level_display()})"

    def get_absolute_url(self):
        return reverse("requests:hq_detail", kwargs={"pk": self.pk})

    def clean(self):
        super().clean()
        if self.event_end_date and self.event_end_date < self.event_date:
            raise ValidationError(
                {"event_end_date": _("Дата окончания не может быть раньше даты начала.")}
            )

    @property
    def responses_count(self) -> int:
        return self.responses.count()

    def is_user_responded(self, user) -> bool:
        if not user or not user.is_authenticated:
            return False
        return self.responses.filter(user=user).exists()


class HQRequestResponse(models.Model):
    """Отклик бойца или представителя комсостава на запрос штаба."""

    request = models.ForeignKey(
        HQRequest,
        on_delete=models.CASCADE,
        related_name="responses",
        verbose_name=_("запрос"),
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="hq_request_responses",
        verbose_name=_("боец / заявитель"),
    )
    comment = models.TextField(_("комментарий"), blank=True)
    created_at = models.DateTimeField(_("дата отклика"), auto_now_add=True)

    class Meta:
        verbose_name = _("отклик на запрос")
        verbose_name_plural = _("отклики на запросы")
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["request", "user"],
                name="unique_hq_request_response_per_user",
            )
        ]

    def __str__(self):
        user_name = self.user.get_full_name() if self.user_id else "—"
        req_title = self.request.title if self.request_id else "—"
        return f"{user_name} -> {req_title}"
