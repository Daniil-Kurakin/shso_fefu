from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.requests.forms import PassRequestForm, RoomBookingRequestForm
from apps.requests.models import PassRequest
from apps.squads.models import Direction, Membership, Position, Squad

pytestmark = pytest.mark.django_db


def test_squad_staff_sees_only_own_requests_and_cannot_change_squad(client):
    direction = Direction.objects.create(name="Тест")
    own = Squad.objects.create(name="Свой", direction=direction)
    other = Squad.objects.create(name="Чужой", direction=direction)
    staff = User.objects.create_user("staff@test.ru", "password", role=Role.SQUAD_STAFF)
    applicant = User.objects.create_user("applicant@test.ru", "password")
    Membership.objects.create(
        user=staff,
        squad=own,
        position=Position.objects.create(name="Командир", is_staff=True),
        is_active=True,
    )
    own_pass = PassRequest.objects.create(
        user=applicant,
        squad=own,
        title="Свой пропуск",
        pass_type=PassRequest.PassType.INDIVIDUAL,
        visit_date=timezone.localdate() + timedelta(days=2),
    )
    other_pass = PassRequest.objects.create(
        user=applicant,
        squad=other,
        title="Чужой пропуск",
        pass_type=PassRequest.PassType.INDIVIDUAL,
        visit_date=timezone.localdate() + timedelta(days=2),
    )
    client.force_login(staff)

    page = client.get(reverse("requests:moderation"), {"tab": "passes"})
    assert own_pass in page.context["pass_requests"]
    assert other_pass not in page.context["pass_requests"]
    forbidden = client.get(other_pass.get_absolute_url())
    assert forbidden.status_code == 403
    assert "Эта страница недоступна".encode() in forbidden.content
    for form_class in (PassRequestForm, RoomBookingRequestForm):
        form = form_class(data={"squad": other.pk}, user=staff)
        assert form.fields["squad"].disabled
        assert list(form.fields["squad"].queryset) == [own]
        assert form.get_initial_for_field(form.fields["squad"], "squad") == own


def test_curator_can_review_requests_but_cannot_open_constructors(client):
    curator = User.objects.create_user("curator@test.ru", "password", role=Role.CURATOR)
    client.force_login(curator)
    assert client.get(reverse("requests:moderation"), {"tab": "rooms"}).status_code == 200
    assert client.get(reverse("requests:moderation"), {"tab": "passes"}).status_code == 200
    for name in ("news:create", "vacancies:create", "squads:create", "content:glossary_create"):
        assert client.get(reverse(name)).status_code == 403


def test_guest_sees_login_required_page(client):
    response = client.get(reverse("requests:dashboard"), follow=True)
    assert response.status_code == 200
    assert "Для просмотра содержимого вам необходимо авторизоваться".encode() in response.content
