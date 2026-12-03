import pytest
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.squads.models import Direction, Membership, Position, Squad
from apps.vacancies.models import Vacancy, VacancyApplication

pytestmark = pytest.mark.django_db


def test_only_own_squad_staff_decides_application(client):
    direction = Direction.objects.create(name="Тест")
    own = Squad.objects.create(name="Свой", direction=direction)
    other = Squad.objects.create(name="Чужой", direction=direction)
    staff = User.objects.create_user("staff@example.com", "password", role=Role.SQUAD_STAFF)
    Membership.objects.create(
        user=staff,
        squad=own,
        position=Position.objects.create(name="Командир", is_staff=True),
        is_active=True,
    )
    vacancy = Vacancy.objects.create(title="Вакансия", squad=other, description="Описание")
    application = VacancyApplication.objects.create(
        vacancy=vacancy, applicant_name="Кандидат", contact_value="candidate@example.com"
    )
    client.force_login(staff)
    url = reverse("vacancies:application_decision", args=[application.pk])
    assert client.post(url, {"status": "accepted"}).status_code == 403
    application.refresh_from_db()
    assert application.status == VacancyApplication.Status.NEW
    vacancy.squad = own
    vacancy.save(update_fields=["squad"])
    assert client.post(url, {"status": "accepted"}).status_code == 302
    application.refresh_from_db()
    assert application.status == VacancyApplication.Status.ACCEPTED
