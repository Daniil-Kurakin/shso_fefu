from django.conf import settings
from django.conf.urls.i18n import i18n_patterns
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from apps.bot.views import telegram_webhook
from apps.core.media import public_media
from apps.core.views import healthz

handler403 = "apps.core.views.permission_denied"

urlpatterns = [
    path("healthz", healthz, name="healthz"),
    path("media/<path:path>", public_media, name="public_media"),
    path("api/telegram/webhook/", telegram_webhook, name="telegram_webhook"),
    path("i18n/", include("django.conf.urls.i18n")),
]

admin_url_path = getattr(settings, "ADMIN_URL", "admin/").strip("/") + "/"

# Адреса вида /ru/... и /en/...; корень «/» перенаправляется на язык пользователя.
urlpatterns += i18n_patterns(
    path(admin_url_path, admin.site.urls),
    path("accounts/", include("apps.accounts.urls")),
    path("news/", include("apps.news.urls")),
    path("squads/", include("apps.squads.urls")),
    path("vacancies/", include("apps.vacancies.urls")),
    path("requests/", include("apps.requests.urls")),
    path("calendar/", include("apps.events.urls")),
    path("telegram/", include("apps.bot.urls")),
    path("", include("apps.content.urls")),
    path("", include("apps.core.urls")),
    prefix_default_language=True,
)

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
