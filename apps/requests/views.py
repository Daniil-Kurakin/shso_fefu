from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.views import View
from django.views.generic import (
    CreateView,
    DeleteView,
    DetailView,
    ListView,
    TemplateView,
    UpdateView,
)

from apps.accounts.models import Role
from apps.content.models import CustomPage
from apps.core.daily_schedule import schedule_for_display
from apps.news.models import News
from apps.squads.models import SquadPageRevision

from .forms import (
    BookedPremiseFormSet,
    HQRequestForm,
    HQRequestResponseForm,
    PassRequestForm,
    PassVisitorFormSet,
    RoomBookingRequestForm,
)
from .models import BookedPremise, HQRequest, HQRequestResponse, PassRequest, RoomBookingRequest


class CommandStaffRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Подача и просмотр заявок доступны только комсоставу отрядов и штабу."""

    def test_func(self):
        user = self.request.user
        return bool(user.is_authenticated and user.is_squad_command_staff)

    def handle_no_permission(self):
        if not self.request.user.is_authenticated:
            return super().handle_no_permission()
        raise PermissionDenied(
            _(
                "Подача и просмотр заявок на бронирование и пропуски "
                "доступны только комсоставу отрядов."
            )
        )


class UserRequestDashboardView(CommandStaffRequiredMixin, TemplateView):
    """Личный кабинет заявителя со всеми поданными заявками."""

    template_name = "requests/dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        tab = self.request.GET.get("tab", "all")

        room_bookings = (
            RoomBookingRequest.objects.filter(user=user)
            .select_related("room", "squad")
            .order_by("-created_at")
        )
        pass_requests = (
            PassRequest.objects.filter(user=user)
            .select_related("squad")
            .prefetch_related("visitors")
            .order_by("-created_at")
        )

        context["tab"] = tab
        context["room_bookings"] = room_bookings
        context["pass_requests"] = pass_requests
        context["pending_count"] = (
            room_bookings.filter(status=RoomBookingRequest.Status.SUBMITTED).count()
            + pass_requests.filter(status=PassRequest.Status.SUBMITTED).count()
        )
        return context


class RoomBookingCreateView(CommandStaffRequiredMixin, CreateView):
    """Подача заявки на бронирование одной или нескольких аудиторий / залов."""

    model = RoomBookingRequest
    form_class = RoomBookingRequestForm
    template_name = "requests/room_booking_form.html"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.request.POST:
            context["premise_formset"] = BookedPremiseFormSet(self.request.POST, prefix="premises")
        else:
            context["premise_formset"] = BookedPremiseFormSet(prefix="premises")
        return context

    def form_valid(self, form):
        context = self.get_context_data()
        premise_formset = context.get("premise_formset")

        # Проверяем, есть ли данные в формсете нескольких аудиторий
        has_formset_data = any(key.startswith("premises-") for key in self.request.POST)
        if has_formset_data and premise_formset and not premise_formset.is_valid():
            return self.render_to_response(
                self.get_context_data(form=form, premise_formset=premise_formset)
            )

        with transaction.atomic():
            booking = form.save(commit=False)
            booking.user = self.request.user
            booking.status = RoomBookingRequest.Status.SUBMITTED
            booking.save()

            if has_formset_data and premise_formset:
                premise_formset.instance = booking
                premise_formset.save()

                # Синхронизируем первое помещение в поля заявки
                first_premise = booking.premises.first()
                if first_premise:
                    if not booking.room and first_premise.room:
                        booking.room = first_premise.room
                    if not booking.custom_room and first_premise.custom_room:
                        booking.custom_room = first_premise.custom_room
                    if first_premise.start_time:
                        booking.start_time = first_premise.start_time
                    if first_premise.end_time:
                        booking.end_time = first_premise.end_time
                    booking.save(update_fields=["room", "custom_room", "start_time", "end_time"])
            elif booking.room or booking.custom_room:
                # Если заявка пришла без формсета (legacy-запрос/тест), сохраняем BookedPremise
                BookedPremise.objects.create(
                    booking=booking,
                    room=booking.room,
                    custom_room=booking.custom_room,
                    start_time=booking.start_time or timezone.now().time(),
                    end_time=booking.end_time or (timezone.now() + timedelta(hours=1)).time(),
                )

        messages.success(
            self.request,
            _(
                f"Заявка на бронирование «{booking.event_name}» "
                "успешно отправлена на рассмотрение штаба!"
            ),
        )
        return redirect(booking.get_absolute_url())


class RoomBookingDetailView(LoginRequiredMixin, UserPassesTestMixin, DetailView):
    """Просмотр статуса заявки на помещение."""

    model = RoomBookingRequest
    template_name = "requests/room_booking_detail.html"
    context_object_name = "booking"

    def test_func(self):
        obj = self.get_object()
        user = self.request.user
        return user.is_request_moderator or obj.user == user or user.can_manage_squad(obj.squad)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["conflicting_bookings"] = self.object.get_conflicting_bookings()
        return context


class RoomBookingCancelView(LoginRequiredMixin, View):
    """Отмена заявки заявителем."""

    def post(self, request, pk):
        booking = get_object_or_404(RoomBookingRequest, pk=pk)
        if booking.user != request.user and not request.user.is_request_moderator:
            raise PermissionDenied

        if booking.status in [
            RoomBookingRequest.Status.APPROVED,
            RoomBookingRequest.Status.SUBMITTED,
        ]:
            booking.cancel()
            messages.info(request, _(f"Заявка на бронирование «{booking.event_name}» отменена."))
        return redirect("requests:dashboard")


class StaffRequestDeleteView(LoginRequiredMixin, View):
    model = None
    label = "заявку"
    tab = "rooms"

    def post(self, request, pk):
        if request.user.role not in {Role.ADMIN, Role.CURATOR, Role.OWNER}:
            raise PermissionDenied
        obj = get_object_or_404(self.model, pk=pk)
        obj.delete()
        messages.success(request, _(f"{self.label.capitalize()} удалена."))
        return redirect(f"{reverse('requests:moderation')}?tab={self.tab}")


class RoomBookingDeleteView(StaffRequestDeleteView):
    model = RoomBookingRequest
    label = "заявка на бронирование"


class PassRequestDeleteView(StaffRequestDeleteView):
    model = PassRequest
    label = "заявка на пропуск"
    tab = "passes"


class PassRequestCreateView(CommandStaffRequiredMixin, CreateView):
    """Подача заявки на пропуск с добавлением посетителей."""

    model = PassRequest
    form_class = PassRequestForm
    template_name = "requests/pass_request_form.html"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.request.POST:
            context["visitor_formset"] = PassVisitorFormSet(self.request.POST, prefix="visitors")
        else:
            context["visitor_formset"] = PassVisitorFormSet(prefix="visitors")
        return context

    def form_valid(self, form):
        context = self.get_context_data()
        visitor_formset = context["visitor_formset"]

        if not visitor_formset.is_valid():
            return self.render_to_response(
                self.get_context_data(form=form, visitor_formset=visitor_formset)
            )

        manual_count = sum(
            bool(item.cleaned_data.get("full_name"))
            for item in visitor_formset.forms
            if item.cleaned_data and not item.cleaned_data.get("DELETE")
        )
        pass_type = form.cleaned_data["pass_type"]
        if pass_type == PassRequest.PassType.INDIVIDUAL and not manual_count:
            form.add_error(None, _("Добавьте хотя бы одного посетителя с ФИО и телефоном."))
        elif pass_type != PassRequest.PassType.INDIVIDUAL and manual_count:
            form.add_error(None, _("Для этого типа пропуска не добавляйте посетителей вручную."))
        if form.errors:
            return self.render_to_response(
                self.get_context_data(form=form, visitor_formset=visitor_formset)
            )

        with transaction.atomic():
            pass_req = form.save(commit=False)
            pass_req.user = self.request.user
            pass_req.status = PassRequest.Status.SUBMITTED
            pass_req.save()

            visitor_formset.instance = pass_req
            visitor_formset.save()

        messages.success(
            self.request,
            _(
                f"Заявка на пропуск «{pass_req.title}» "
                "успешно подана! Ожидайте согласования штабом."
            ),
        )
        return redirect(pass_req.get_absolute_url())


class PassRequestDetailView(LoginRequiredMixin, UserPassesTestMixin, DetailView):
    """Просмотр статуса заявки на пропуск и списка гостей."""

    model = PassRequest
    template_name = "requests/pass_request_detail.html"
    context_object_name = "pass_request"

    def test_func(self):
        obj = self.get_object()
        user = self.request.user
        return obj.user == user or user.is_request_moderator or user.can_manage_squad(obj.squad)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["visitors"] = self.object.visitors.all()
        context["can_cancel"] = (
            self.request.user.is_request_moderator or self.object.user == self.request.user
        )
        return context


class PassVisitorListDownloadView(LoginRequiredMixin, View):
    """Скачивание Excel со списком только заявителем или сотрудником штаба."""

    def get(self, request, pk):
        pass_request = get_object_or_404(PassRequest, pk=pk)
        if not (
            pass_request.user == request.user
            or request.user.is_request_moderator
            or request.user.can_manage_squad(pass_request.squad)
        ):
            raise PermissionDenied
        if not pass_request.visitor_list:
            raise Http404
        try:
            response = FileResponse(pass_request.visitor_list.open("rb"), as_attachment=True)
        except FileNotFoundError as exc:
            raise Http404 from exc
        response["Cache-Control"] = "private, no-store"
        return response


class PassRequestCancelView(LoginRequiredMixin, View):
    """Отмена заявки на пропуск заявителем."""

    def post(self, request, pk):
        pass_req = get_object_or_404(PassRequest, pk=pk)
        if pass_req.user != request.user and not request.user.is_request_moderator:
            raise PermissionDenied

        if pass_req.status in [PassRequest.Status.APPROVED, PassRequest.Status.SUBMITTED]:
            pass_req.cancel()
            messages.info(request, _(f"Заявка на пропуск «{pass_req.title}» отменена."))
        return redirect("requests:dashboard")


class AdminModerationView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    """
    Панель администрирования и модерации для администраторов штаба:
    - Просмотр и согласование заявок на помещения кампуса (RoomBookingRequest);
    - Согласование гостевых пропусков (PassRequest);
    - Подтверждение публикации изменений отрядных страниц (SquadPageRevision).
    """

    template_name = "requests/moderation.html"

    def test_func(self):
        user = self.request.user
        return bool(user.is_authenticated and user.is_squad_command_staff)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        view_only_passes = False
        tab = self.request.GET.get("tab", "rooms")
        if not self.request.user.is_hq_staff and tab not in {"rooms", "passes"}:
            tab = "rooms"
        status_filter = self.request.GET.get("status", "all")

        # 1. Заявки на помещения
        room_qs = (
            RoomBookingRequest.objects.select_related("room", "user", "squad")
            .prefetch_related("premises")
            .order_by("-event_date", "-start_time")
        )
        if not self.request.user.is_request_moderator:
            room_qs = room_qs.filter(squad__in=self.request.user.get_managed_squads())
        if status_filter == "pending":
            room_qs = room_qs.filter(status=RoomBookingRequest.Status.SUBMITTED)
        elif status_filter == "approved":
            room_qs = room_qs.filter(status=RoomBookingRequest.Status.APPROVED)
        elif status_filter == "rejected":
            room_qs = room_qs.filter(status=RoomBookingRequest.Status.REJECTED)

        # 2. Заявки на пропуска
        pass_qs = (
            PassRequest.objects.select_related("user", "squad")
            .prefetch_related("visitors")
            .order_by("-visit_date", "-created_at")
        )
        if not self.request.user.is_request_moderator:
            pass_qs = pass_qs.filter(squad__in=self.request.user.get_managed_squads())
        if status_filter == "pending":
            pass_qs = pass_qs.filter(status=PassRequest.Status.SUBMITTED)
        elif status_filter == "approved":
            pass_qs = pass_qs.filter(status=PassRequest.Status.APPROVED)
        elif status_filter == "rejected":
            pass_qs = pass_qs.filter(status=PassRequest.Status.REJECTED)

        # 3. Ревизии страниц отрядов
        rev_qs = SquadPageRevision.objects.select_related(
            "squad", "author", "reviewed_by"
        ).order_by("-created_at")
        if status_filter == "pending":
            rev_qs = rev_qs.filter(status=SquadPageRevision.Status.PENDING)
        elif status_filter == "approved":
            rev_qs = rev_qs.filter(status=SquadPageRevision.Status.PUBLISHED)
        elif status_filter == "rejected":
            rev_qs = rev_qs.filter(status=SquadPageRevision.Status.RETURNED)

        # 4. Новости на согласовании
        news_qs = News.objects.select_related("author", "squad").order_by("-created_at")
        if status_filter == "pending":
            news_qs = news_qs.filter(status=News.Status.PENDING)
        elif status_filter == "approved":
            news_qs = news_qs.filter(status=News.Status.PUBLISHED)
        elif status_filter == "rejected":
            news_qs = news_qs.filter(status=News.Status.RETURNED)

        context["can_delete_requests"] = self.request.user.role in {
            Role.ADMIN,
            Role.CURATOR,
            Role.OWNER,
        }
        context["view_only_passes"] = view_only_passes
        context["can_review_requests"] = self.request.user.is_request_moderator
        context["tab"] = tab
        context["status_filter"] = status_filter
        context["room_bookings"] = room_qs
        context["pass_requests"] = pass_qs
        context["squad_revisions"] = rev_qs if self.request.user.is_hq_staff else rev_qs.none()
        context["news_list"] = news_qs if self.request.user.is_hq_staff else news_qs.none()

        # 5. Страницы сайта (конструктор - доступ только у владельца)
        if getattr(self.request.user, "is_owner", False):
            custom_pages = CustomPage.objects.prefetch_related("blocks").order_by("-updated_at")
            context["custom_pages"] = custom_pages
            context["pages_count"] = custom_pages.count()
        else:
            context["custom_pages"] = CustomPage.objects.none()
            context["pages_count"] = 0

        # 6. Запросы штаба
        hq_qs = HQRequest.objects.annotate(responses_total=Count("responses")).order_by(
            "-created_at"
        )
        context["hq_requests"] = hq_qs if self.request.user.is_hq_staff else hq_qs.none()
        context["hq_requests_count"] = context["hq_requests"].count()

        # Бейджи количества ожидающих согласования
        context["pending_rooms_count"] = room_qs.filter(
            status=RoomBookingRequest.Status.SUBMITTED
        ).count()
        context["pending_passes_count"] = pass_qs.filter(
            status=PassRequest.Status.SUBMITTED
        ).count()
        context["pending_revisions_count"] = SquadPageRevision.objects.filter(
            status=SquadPageRevision.Status.PENDING
        ).count()
        context["pending_news_count"] = News.objects.filter(status=News.Status.PENDING).count()
        context["total_pending_count"] = (
            context["pending_rooms_count"]
            + context["pending_passes_count"]
            + context["pending_revisions_count"]
            + context["pending_news_count"]
        )
        return context

    def post(self, request, *args, **kwargs):
        if not request.user.is_request_moderator:
            raise PermissionDenied
        if not request.user.is_hq_staff and request.POST.get("action") not in {
            "approve_room",
            "reject_room",
            "approve_premise",
            "reject_premise",
            "approve_pass",
            "reject_pass",
        }:
            raise PermissionDenied
        action = request.POST.get("action")
        target_id = request.POST.get("target_id")
        comment = request.POST.get("comment", "").strip()
        tab = request.POST.get("tab", "rooms")

        if action == "approve_room":
            obj = get_object_or_404(RoomBookingRequest, pk=target_id)
            obj.approve(request.user, comment=comment)
            title = obj.room.name if obj.room else (obj.custom_room or obj.event_name)
            messages.success(request, _(f"Бронь «{title}» успешно одобрена."))

        elif action == "reject_room":
            obj = get_object_or_404(RoomBookingRequest, pk=target_id)
            obj.reject(request.user, comment=comment)
            title = obj.room.name if obj.room else (obj.custom_room or obj.event_name)
            messages.warning(request, _(f"Бронь «{title}» отклонена."))

        elif action == "approve_premise":
            premise = get_object_or_404(BookedPremise, pk=target_id)
            premise.approve()
            booking = premise.booking
            if not booking.premises.filter(status=BookedPremise.Status.PENDING).exists():
                booking.reviewed_by = request.user
                booking.reviewed_at = timezone.now()
                if comment:
                    booking.moderator_comment = comment
                booking.save(update_fields=["reviewed_by", "reviewed_at", "moderator_comment"])
                booking.send_premises_notification(comment=comment)
            messages.success(request, _(f"Аудитория «{premise.room_name}» одобрена."))

        elif action == "reject_premise":
            premise = get_object_or_404(BookedPremise, pk=target_id)
            premise.reject()
            booking = premise.booking
            if not booking.premises.filter(status=BookedPremise.Status.PENDING).exists():
                booking.reviewed_by = request.user
                booking.reviewed_at = timezone.now()
                if comment:
                    booking.moderator_comment = comment
                booking.save(update_fields=["reviewed_by", "reviewed_at", "moderator_comment"])
                booking.send_premises_notification(comment=comment)
            messages.warning(request, _(f"Аудитория «{premise.room_name}» отклонена."))

        elif action == "approve_pass":
            obj = get_object_or_404(PassRequest, pk=target_id)
            obj.approve(request.user, comment=comment)
            messages.success(request, _(f"Заявка на пропуск «{obj.title}» одобрена."))

        elif action == "reject_pass":
            obj = get_object_or_404(PassRequest, pk=target_id)
            obj.reject(request.user, comment=comment)
            messages.warning(request, _(f"Заявка на пропуск «{obj.title}» отклонена."))

        elif action == "publish_revision":
            obj = get_object_or_404(SquadPageRevision, pk=target_id)
            obj.publish(request.user)
            messages.success(
                request,
                _(f"Изменения страницы отряда «{obj.squad.name}» успешно опубликованы на сайте!"),
            )

        elif action == "reject_revision":
            obj = get_object_or_404(SquadPageRevision, pk=target_id)
            obj.reject(request.user, comment=comment)
            messages.warning(
                request, _(f"Ревизия изменений страницы отряда «{obj.squad.name}» отклонена.")
            )

        elif action == "publish_news":
            news_item = get_object_or_404(News, pk=target_id)
            news_item.publish(request.user)
            messages.success(request, _(f"Новость «{news_item.title}» опубликована на сайте!"))

        elif action == "reject_news":
            news_item = get_object_or_404(News, pk=target_id)
            news_item.reject(request.user, comment=comment)
            messages.warning(
                request, _(f"Новость «{news_item.title}» возвращена автору на доработку.")
            )

        elif action == "delete_page":
            if not getattr(request.user, "is_owner", False):
                raise PermissionDenied(_("Удаление страниц доступно только владельцу сайта."))
            page = get_object_or_404(CustomPage, pk=target_id)
            title = page.title
            page.delete()
            messages.success(request, _(f"Страница «{title}» удалена."))

        elif action == "delete_hq_request":
            if not getattr(request.user, "can_manage_hq_requests", False):
                raise PermissionDenied(
                    _("Управление запросами штаба доступно только администраторам и владельцу.")
                )
            req_item = get_object_or_404(HQRequest, pk=target_id)
            title = req_item.title
            req_item.delete()
            messages.success(request, _(f"Запрос «{title}» удален."))

        return redirect(f"{reverse('requests:moderation')}?tab={tab}")


class HQRequestAdminRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Создание и редактирование запросов штаба разрешено только администраторам и владельцу."""

    def test_func(self):
        return bool(self.request.user.is_authenticated and self.request.user.can_manage_hq_requests)

    def handle_no_permission(self):
        if not self.request.user.is_authenticated:
            return super().handle_no_permission()
        raise PermissionDenied(
            _("Управление запросами штаба доступно только администраторам и владельцу.")
        )


class HQRequestListView(ListView):
    """
    Каталог запросов от штаба.
    Доступен для просмотра всем пользователям сайта.
    """

    model = HQRequest
    template_name = "requests/hq_request_list.html"
    context_object_name = "hq_requests"
    paginate_by = 12

    def get_queryset(self):
        qs = (
            HQRequest.objects.select_related("created_by")
            .annotate(annotated_responses_count=Count("responses"))
            .order_by("status", "-event_date", "-created_at")
        )
        level = self.request.GET.get("level", "").strip()
        if level:
            qs = qs.filter(level=level)

        query = self.request.GET.get("q", "").strip()
        if query:
            qs = qs.filter(
                Q(title__icontains=query)
                | Q(customer__icontains=query)
                | Q(description__icontains=query)
                | Q(location__icontains=query)
            )

        status_val = self.request.GET.get("status", "").strip()
        if status_val in [HQRequest.Status.OPEN, HQRequest.Status.CLOSED]:
            qs = qs.filter(status=status_val)

        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["levels"] = HQRequest.Level.choices
        context["selected_level"] = self.request.GET.get("level", "").strip()
        context["selected_status"] = self.request.GET.get("status", "").strip()
        context["search_query"] = self.request.GET.get("q", "").strip()
        context["total_count"] = self.get_queryset().count()
        return context


class HQRequestDetailView(DetailView):
    """
    Детальная страница запроса штаба.
    Отображает: название, описание, картинку, заказчика, уровень,
    ссылку на добро.рф (если заполнено), дату, время, локацию,
    количество откликнувшихся и кнопку «Откликнуться».
    """

    model = HQRequest
    template_name = "requests/hq_request_detail.html"
    context_object_name = "hq_request"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        hq_req = self.object

        user_responded = False
        user_response = None
        user_can_respond = False

        if user.is_authenticated:
            user_can_respond = user.is_fighter_or_staff
            user_response = hq_req.responses.filter(user=user).first()
            user_responded = user_response is not None

            # Администраторам и владельцу отображаем полный список откликнувшихся
            if user.can_manage_hq_requests:
                context["responses_list"] = (
                    hq_req.responses.select_related("user")
                    .prefetch_related("user__memberships__squad")
                    .order_by("-created_at")
                )

        context["user_responded"] = user_responded
        context["user_response"] = user_response
        context["user_can_respond"] = user_can_respond
        context["daily_schedule"] = schedule_for_display(
            hq_req.event_date,
            hq_req.event_end_date,
            hq_req.daily_times,
            legacy_time=hq_req.event_time,
        )
        context["response_form"] = HQRequestResponseForm()
        return context


class HQRequestCreateView(HQRequestAdminRequiredMixin, CreateView):
    """Создание нового запроса штаба."""

    model = HQRequest
    form_class = HQRequestForm
    template_name = "requests/hq_request_form.html"

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        response = super().form_valid(form)
        messages.success(self.request, _(f"Запрос «{self.object.title}» успешно создан!"))
        return response


class HQRequestUpdateView(HQRequestAdminRequiredMixin, UpdateView):
    """Редактирование запроса штаба."""

    model = HQRequest
    form_class = HQRequestForm
    template_name = "requests/hq_request_form.html"

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, _(f"Запрос «{self.object.title}» успешно обновлен!"))
        return response


class HQRequestDeleteView(HQRequestAdminRequiredMixin, DeleteView):
    """Удаление запроса штаба."""

    model = HQRequest
    template_name = "requests/hq_request_confirm_delete.html"
    success_url = reverse_lazy("requests:hq_list")

    def form_valid(self, form):
        title = self.object.title
        response = super().form_valid(form)
        messages.success(self.request, _(f"Запрос «{title}» успешно удален."))
        return response


class HQRequestRespondView(LoginRequiredMixin, View):
    """
    Отклик бойца или комсостава на запрос штаба.
    Поддерживает действия 'respond' (откликнуться) и 'cancel' (отозвать отклик).
    """

    def post(self, request, pk):
        hq_request = get_object_or_404(HQRequest, pk=pk)

        if not request.user.is_fighter_or_staff:
            messages.error(
                request,
                _("Откликаться на запросы штаба могут только бойцы и комсостав отрядов."),
            )
            return redirect(hq_request.get_absolute_url())

        action = request.POST.get("action", "respond")

        if action == "cancel":
            HQRequestResponse.objects.filter(request=hq_request, user=request.user).delete()
            messages.info(request, _(f"Вы отменили отклик на запрос «{hq_request.title}»."))
            return redirect(hq_request.get_absolute_url())

        if hq_request.status == HQRequest.Status.CLOSED:
            messages.error(request, _("Прием откликов на этот запрос уже завершен."))
            return redirect(hq_request.get_absolute_url())

        form = HQRequestResponseForm(request.POST)
        comment = ""
        if form.is_valid():
            comment = form.cleaned_data.get("comment", "").strip()

        resp, created = HQRequestResponse.objects.get_or_create(
            request=hq_request,
            user=request.user,
            defaults={"comment": comment},
        )
        if not created and comment:
            resp.comment = comment
            resp.save(update_fields=["comment"])

        messages.success(
            request,
            _(f"Вы успешно откликнулись на запрос «{hq_request.title}»!"),
        )
        return redirect(hq_request.get_absolute_url())
