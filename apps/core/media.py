import posixpath

from django.conf import settings
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe
from django.views.static import serve

from apps.requests.models import PassRequest
from apps.squads.models import SquadTransferRequest


@never_cache
@require_safe
def private_attachment(request, kind, name):
    user = request.user
    if not user.is_authenticated:
        raise Http404

    stored_name = f"{kind}/{name}"
    if kind == "pass_notes":
        passes = PassRequest.objects.all()
        if not user.is_hq_staff:
            passes = passes.filter(user=user)
        attachment = get_object_or_404(passes, official_note=stored_name).official_note
    else:
        transfers = SquadTransferRequest.objects.all()
        if not user.is_staff:
            transfers = transfers.filter(initiator=user)
        attachment = get_object_or_404(transfers, document=stored_name).document

    try:
        return FileResponse(attachment.open("rb"), as_attachment=True)
    except FileNotFoundError as exc:
        raise Http404 from exc


def public_media(request, path):
    normalized = posixpath.normpath("/" + path).lstrip("/")
    if "\\" in path or normalized.split("/", 1)[0].lower() in {
        "pass_notes",
        "pass_visitor_lists",
        "transfers",
    }:
        raise Http404
    return serve(request, normalized, document_root=settings.MEDIA_ROOT)
