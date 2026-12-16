from sqlalchemy import select

from tests.support.authentication import login_as
from tests.support.users import make_verified_user

from web import db
from web.models.audit_log import AuditLog
from web.models.user import UserRole


def test_anonymous_user_cannot_access_student_directory(client):
    response = client.get("/admin/students")

    assert response.status_code == 302
    assert response.headers["Location"].startswith(
        "/_test/login-required",
    )


def test_student_cannot_access_student_directory(
    client,
    user_factory,
):
    student = make_verified_user(user_factory)
    login_as(client, student)

    response = client.get("/admin/students")

    assert response.status_code == 403


def test_admin_can_view_student_directory(
    client,
    user_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )
    make_verified_user(
        user_factory,
        name="Directory Test Student",
    )
    login_as(client, admin)

    response = client.get("/admin/students")

    assert response.status_code == 200
    assert b"Directory Test Student" in response.data


def test_student_directory_searches_by_name(
    client,
    user_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )
    make_verified_user(
        user_factory,
        name="Alice Example",
    )
    make_verified_user(
        user_factory,
        name="Bob Example",
    )
    login_as(client, admin)

    response = client.get(
        "/admin/students",
        query_string={"q": "Alice"},
    )

    assert response.status_code == 200
    assert b"Alice Example" in response.data
    assert b"Bob Example" not in response.data


def test_student_directory_filters_inactive_students(
    client,
    user_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )
    make_verified_user(
        user_factory,
        name="Active Example",
    )
    make_verified_user(
        user_factory,
        name="Inactive Example",
        is_active=False,
    )
    login_as(client, admin)

    response = client.get(
        "/admin/students",
        query_string={"status": "inactive"},
    )

    assert response.status_code == 200
    assert b"Inactive Example" in response.data
    assert b"Active Example" not in response.data


def test_student_directory_rejects_invalid_page(
    client,
    user_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )
    login_as(client, admin)

    response = client.get(
        "/admin/students",
        query_string={"page": "not-a-number"},
    )

    assert response.status_code == 400


def test_admin_can_deactivate_student(
    client,
    user_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )
    student = make_verified_user(user_factory)

    login_as(client, admin)

    response = client.post(
        f"/admin/students/{student.id}/deactivate",
        data={"reason": "Account suspension requested."},
    )

    assert response.status_code == 303

    db.session.refresh(student)
    assert student.is_active is False

    audit = db.session.scalar(
        select(AuditLog).where(
            AuditLog.action == "student.deactivated",
            AuditLog.entity_id == str(student.id),
        ),
    )
    assert audit is not None


def test_admin_can_activate_student(
    client,
    user_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )
    student = make_verified_user(
        user_factory,
        is_active=False,
    )

    login_as(client, admin)

    response = client.post(
        f"/admin/students/{student.id}/activate",
        data={"reason": "Suspension lifted."},
    )

    assert response.status_code == 303

    db.session.refresh(student)
    assert student.is_active is True


def test_student_status_change_requires_reason(
    client,
    user_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )
    student = make_verified_user(user_factory)

    login_as(client, admin)

    response = client.post(
        f"/admin/students/{student.id}/deactivate",
        data={"reason": ""},
    )

    assert response.status_code == 400

    db.session.refresh(student)
    assert student.is_active is True

    audit = db.session.scalar(
        select(AuditLog.id).where(
            AuditLog.action == "student.deactivated",
            AuditLog.entity_id == str(student.id),
        ),
    )
    assert audit is None


def test_student_cannot_deactivate_another_student(
    client,
    user_factory,
):
    student_user = make_verified_user(user_factory)
    target = make_verified_user(user_factory)

    login_as(client, student_user)

    response = client.post(
        f"/admin/students/{target.id}/deactivate",
        data={"reason": "Unauthorised attempt."},
    )

    assert response.status_code == 403

    db.session.refresh(target)
    assert target.is_active is True
