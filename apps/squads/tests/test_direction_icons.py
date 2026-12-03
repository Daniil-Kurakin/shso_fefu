import pytest
from django.template.loader import render_to_string

from apps.squads.models import Direction


@pytest.mark.parametrize(
    ("name", "filename"),
    [
        ("Строительное направление", "sso.svg"),
        ("Педагогическое направление", "spo.svg"),
        ("Сервисное направление", "sservo.svg"),
        ("Медицинское направление", "smo.svg"),
        ("Отряд проводников", "sop.svg"),
        ("Студенческие путинные отряды", "spuo.svg"),
    ],
)
def test_direction_icon_asset(name, filename):
    assert Direction(name=name).icon_asset == f"images/directions/{filename}"


def test_direction_icon_asset_abbreviation_and_unknown():
    assert Direction(name="СПУО").icon_asset == "images/directions/spuo.svg"
    assert Direction(name="Неизвестное направление").icon_asset == ""


def test_direction_icon_template_uses_svg():
    html = render_to_string(
        "includes/direction_icon.html",
        {"direction": Direction(name="Медицинское направление", icon="🏥")},
    )
    assert "/static/images/directions/smo.svg" in html
    assert "??" not in html
