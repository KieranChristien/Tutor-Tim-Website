import pytest

from tests.support.authentication import login_as
from tests.support.users import make_verified_user

from web.extensions import db
from web.models.user import UserRole


def test_student_can_update_account_details(
    client,
    user_factory,
    db_session,
):
    student = make_verified_user(user_factory)

    login_as(client, student)

    response = client.post(
        "/student/account",
        data={
            "name": "Updated Student Name",
            "timezone": "Europe/London",
            "submit": "Save Changes",
        },
    )

    assert response.status_code == 302

    db_session.refresh(student)

    assert student.name == "Updated Student Name"
    assert student.timezone == "Europe/London"


def test_admin_can_update_account_details(
    client,
    user_factory,
    db_session,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )

    login_as(client, admin)

    response = client.post(
        "/admin/account",
        data={
            "name": "Updated Administrator",
            "timezone": "Africa/Johannesburg",
            "submit": "Save Changes",
        },
    )

    assert response.status_code == 303

    db_session.refresh(admin)

    assert admin.name == "Updated Administrator"
    assert admin.timezone == "Africa/Johannesburg"


@pytest.mark.parametrize(
    ("name", "timezone"),
    [
        ("", "Africa/Johannesburg"),
        ("Valid Name", "Not/AValidTimezone"),
    ],
)
def test_student_account_rejects_invalid_details(
    client,
    user_factory,
    db_session,
    name,
    timezone,
):
    student = make_verified_user(user_factory)

    original_name = student.name
    original_timezone = student.timezone

    login_as(client, student)

    response = client.post(
        "/student/account",
        data={
            "name": name,
            "timezone": timezone,
            "submit": "Save Changes",
        },
    )

    assert response.status_code == 200

    db_session.refresh(student)

    assert student.name == original_name
    assert student.timezone == original_timezone


def test_admin_account_rejects_invalid_details(
    client,
    user_factory,
    db_session,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )

    original_name = admin.name
    original_timezone = admin.timezone

    login_as(client, admin)

    response = client.post(
        "/admin/account",
        data={
            "name": "Updated Administrator",
            "timezone": "Not/AValidTimezone",
            "submit": "Save Changes",
        },
    )

    assert response.status_code == 200

    db_session.refresh(admin)

    assert admin.name == original_name
    assert admin.timezone == original_timezone


def test_student_account_page_displays_existing_details(
    client,
    user_factory,
):
    student = make_verified_user(
        user_factory,
        name="Existing Student",
        timezone_name="Africa/Johannesburg",
    )

    login_as(client, student)

    response = client.get("/student/account")

    assert response.status_code == 200

    assert b"Existing Student" in response.data
    assert b"Africa/Johannesburg" in response.data
