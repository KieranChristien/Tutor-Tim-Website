from tests.support.authentication import login_as
from tests.support.users import make_verified_user

from web.models.user import UserRole


def test_student_cannot_access_admin_account(
        client,
        user_factory,
):
    student = make_verified_user(
        user_factory,
        role=UserRole.STUDENT,
    )

    login_as(client, student)

    response = client.get("/admin/account")

    assert response.status_code == 403


def test_admin_can_access_admin_account(
        client,
        user_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )

    login_as(client, admin)

    response = client.get("/admin/account")

    assert response.status_code == 200


def test_admin_cannot_access_student_profile(
        client,
        user_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )

    login_as(client, admin)

    response = client.get("/student/account")

    assert response.status_code == 403


def test_student_can_access_student_account(
        client,
        user_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.STUDENT,
    )

    login_as(client, admin)

    response = client.get("/student/account")

    assert response.status_code == 200
