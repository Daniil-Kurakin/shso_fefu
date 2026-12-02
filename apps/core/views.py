import logging

from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.shortcuts import render
from django.views.generic import TemplateView

from apps.content.models import Quote
from apps.news.models import News
from apps.squads.models import Direction

logger = logging.getLogger(__name__)


def permission_denied(request, exception):
    return render(request, "core/permission_denied.html", status=403)


class HomeView(TemplateView):
    template_name = "core/home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        try:
            context["latest_news"] = News.objects.published().select_related("squad")[:3]
        except DatabaseError:
            context["latest_news"] = []
        try:
            context["directions"] = Direction.objects.all()
        except DatabaseError:
            context["directions"] = []
        try:
            lang = getattr(self.request, "LANGUAGE_CODE", "ru")
            context["quote_of_the_day"] = Quote.get_quote_of_the_day(lang=lang)
        except DatabaseError:
            context["quote_of_the_day"] = None
        return context


def healthz(request):
    """Проверка доступности для мониторинга и Docker: приложение живо и видит базу."""
    try:
        connection.ensure_connection()
    except Exception:
        logger.exception("healthz: база данных недоступна")
        return JsonResponse({"status": "error"}, status=503)
    return JsonResponse({"status": "ok"})
