from tests.support.authentication import login_as
from tests.support.users import make_verified_user
from web.models.user import UserRole


# --------------------------------------------------
# 403 - Forbidden
# --------------------------------------------------

def test_admin_required_rejects_non_admin(client, user_factory):
    student = make_verified_user(user_factory, role=UserRole.STUDENT)

    login_as(client, student)

    response = client.get("/_test/errors/admin")

    assert response.status_code == 403
    assert b"Access Denied" in response.data


def test_admin_required_allows_admin(client, user_factory):
    admin = make_verified_user(user_factory, role=UserRole.ADMIN)

    login_as(client, admin)

    response = client.get("/_test/errors/admin")

    assert response.status_code == 200
    assert b"Administrator access granted." in response.data


def test_self_or_admin_allows_owner(client, user_factory):
    student = make_verified_user(user_factory, role=UserRole.STUDENT)

    login_as(client, student)

    response = client.get(
        f"/_test/errors/users/{student.id}"
    )

    assert response.status_code == 200


def test_self_or_admin_rejects_other_user(client, user_factory):
    student = make_verified_user(user_factory, role=UserRole.STUDENT)
    another_student = make_verified_user(user_factory, role=UserRole.STUDENT)

    login_as(client, student)

    response = client.get(
        f"/_test/errors/users/{another_student.id}"
    )

    assert response.status_code == 403
    assert b"Access Denied" in response.data


def test_self_or_admin_allows_admin(client, user_factory):
    admin = make_verified_user(user_factory, role=UserRole.ADMIN)
    student = make_verified_user(user_factory, role=UserRole.STUDENT)

    login_as(client, admin)

    response = client.get(
        f"/_test/errors/users/{student.id}"
    )

    assert response.status_code == 200


# --------------------------------------------------
# Fresh admin authentication
# --------------------------------------------------

def test_fresh_admin_allows_fresh_admin(client, user_factory):
    admin = make_verified_user(user_factory, role=UserRole.ADMIN)

    login_as(client, admin)

    response = client.get("/_test/errors/fresh-admin")

    assert response.status_code == 200


def test_fresh_admin_rejects_non_admin(client, user_factory):
    student = make_verified_user(user_factory, role=UserRole.STUDENT)

    login_as(client, student)

    response = client.get("/_test/errors/fresh-admin")

    assert response.status_code == 403


def test_fresh_admin_requires_reauthentication(client, user_factory):
    admin = make_verified_user(user_factory, role=UserRole.ADMIN)

    login_as(client, admin, fresh=False)

    response = client.get("/_test/errors/fresh-admin")

    assert response.status_code == 302
    assert "/_test/reauthenticate" in response.location


# --------------------------------------------------
# Fresh self-or-admin authentication
# --------------------------------------------------

def test_fresh_self_or_admin_allows_owner(client, user_factory):
    student = make_verified_user(user_factory, role=UserRole.STUDENT)

    login_as(client, student)

    response = client.get(
        f"/_test/errors/fresh-users/{student.id}"
    )

    assert response.status_code == 200


def test_fresh_self_or_admin_rejects_other_user(client, user_factory):
    student = make_verified_user(user_factory, role=UserRole.STUDENT)
    another_student = make_verified_user(user_factory, role=UserRole.STUDENT)

    login_as(client, student)

    response = client.get(
        f"/_test/errors/fresh-users/{another_student.id}"
    )

    assert response.status_code == 403


def test_fresh_self_or_admin_allows_admin(client, user_factory):
    admin = make_verified_user(user_factory, role=UserRole.ADMIN)
    student = make_verified_user(user_factory, role=UserRole.STUDENT)

    login_as(client, admin)

    response = client.get(
        f"/_test/errors/fresh-users/{student.id}"
    )

    assert response.status_code == 200


def test_fresh_self_or_admin_requires_reauthentication(
        client,
        user_factory,
):
    student = make_verified_user(user_factory, role=UserRole.STUDENT)

    login_as(client, student, fresh=False)

    response = client.get(
        f"/_test/errors/fresh-users/{student.id}"
    )

    assert response.status_code == 302
    assert "/_test/reauthenticate" in response.location
