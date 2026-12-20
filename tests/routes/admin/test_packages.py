from sqlalchemy import select

from tests.support.authentication import login_as
from tests.support.users import make_verified_user

from web import db
from web.models.audit_log import AuditLog
from web.models.package import Package
from web.models.user import UserRole


def _make_admin(user_factory):
    return make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )


def _package_data(lesson_type):
    return {
        "lesson_type_id": str(lesson_type.id),
        "name": "English Starter",
        "description": "Five introductory lessons.",
        "lesson_count": "5",
        "price": "250.00",
    }


def test_anonymous_user_cannot_access_package_directory(client):
    response = client.get("/admin/packages")

    assert response.status_code == 302
    assert response.headers["Location"].startswith(
        "/_test/login-required",
    )


def test_student_cannot_access_package_directory(
    client,
    user_factory,
):
    student = make_verified_user(user_factory)
    login_as(client, student)

    response = client.get("/admin/packages")

    assert response.status_code == 403


def test_student_cannot_create_package(
    client,
    user_factory,
    lesson_type_factory,
):
    student = make_verified_user(user_factory)
    lesson_type = lesson_type_factory()

    login_as(client, student)

    response = client.post(
        "/admin/packages/new",
        data=_package_data(lesson_type),
    )

    assert response.status_code == 403

    assert db.session.scalar(
        select(Package.id).where(
            Package.name == "English Starter",
        ),
    ) is None


def test_admin_can_view_package_directory(
    client,
    user_factory,
    package_factory,
):
    admin = _make_admin(user_factory)
    package = package_factory(name="English Starter")

    login_as(client, admin)

    response = client.get("/admin/packages")

    assert response.status_code == 200
    assert package.name.encode() in response.data


def test_package_directory_displays_empty_state(
    client,
    user_factory,
):
    admin = _make_admin(user_factory)
    login_as(client, admin)

    response = client.get("/admin/packages")

    assert response.status_code == 200
    assert b"No packages yet" in response.data


def test_admin_can_view_new_package_form(
    client,
    user_factory,
    lesson_type_factory,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory(name="English")

    login_as(client, admin)

    response = client.get("/admin/packages/new")

    assert response.status_code == 200
    assert b"Package name" in response.data
    assert b"Lesson count" in response.data
    assert b"English" in response.data


def test_admin_can_create_package(
    client,
    user_factory,
    lesson_type_factory,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory()

    login_as(client, admin)

    response = client.post(
        "/admin/packages/new",
        data=_package_data(lesson_type),
    )

    assert response.status_code == 303
    assert response.headers["Location"].endswith("/admin/packages")

    package = db.session.scalar(
        select(Package).where(
            Package.name == "English Starter",
        ),
    )

    assert package is not None
    assert package.lesson_type_id == lesson_type.id
    assert package.lesson_count == 5
    assert str(package.price) == "250.00"
    assert package.is_active is True

    audit = db.session.scalar(
        select(AuditLog).where(
            AuditLog.action == "package.created",
            AuditLog.entity_id == str(package.id),
        ),
    )

    assert audit is not None
    assert audit.actor_user_id == admin.id


def test_admin_cannot_create_package_with_invalid_data(
    client,
    user_factory,
    lesson_type_factory,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory()

    login_as(client, admin)

    data = _package_data(lesson_type)
    data["lesson_count"] = "0"

    response = client.post(
        "/admin/packages/new",
        data=data,
    )

    assert response.status_code == 400

    assert db.session.scalar(
        select(Package.id).where(
            Package.name == "English Starter",
        ),
    ) is None


def test_admin_cannot_create_duplicate_package_name(
    client,
    user_factory,
    lesson_type_factory,
    package_factory,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory()
    package_factory(name="English Starter")

    login_as(client, admin)

    response = client.post(
        "/admin/packages/new",
        data=_package_data(lesson_type),
    )

    assert response.status_code == 409
    assert b"already exists" in response.data


def test_admin_can_view_package_edit_form(
    client,
    user_factory,
    package_factory,
):
    admin = _make_admin(user_factory)
    package = package_factory(name="English Starter")

    login_as(client, admin)

    response = client.get(
        f"/admin/packages/{package.id}/edit",
    )

    assert response.status_code == 200
    assert b"English Starter" in response.data


def test_admin_can_update_package(
    client,
    user_factory,
    package_factory,
):
    admin = _make_admin(user_factory)
    package = package_factory(name="English Starter")

    login_as(client, admin)

    data = {
        "lesson_type_id": str(package.lesson_type_id),
        "name": "English Advanced",
        "description": "Advanced lessons.",
        "lesson_count": "10",
        "price": "750.00",
    }

    response = client.post(
        f"/admin/packages/{package.id}/edit",
        data=data,
    )

    assert response.status_code == 303

    db.session.refresh(package)

    assert package.name == "English Advanced"
    assert package.description == "Advanced lessons."
    assert package.lesson_count == 10
    assert str(package.price) == "750.00"

    audit = db.session.scalar(
        select(AuditLog).where(
            AuditLog.action == "package.updated",
            AuditLog.entity_id == str(package.id),
        ),
    )

    assert audit is not None


def test_admin_can_deactivate_package(
    client,
    user_factory,
    package_factory,
):
    admin = _make_admin(user_factory)
    package = package_factory(is_active=True)

    login_as(client, admin)

    response = client.post(
        f"/admin/packages/{package.id}/deactivate",
    )

    assert response.status_code == 303

    db.session.refresh(package)
    assert package.is_active is False


def test_admin_can_reactivate_package(
    client,
    user_factory,
    package_factory,
):
    admin = _make_admin(user_factory)
    package = package_factory(is_active=False)

    login_as(client, admin)

    response = client.post(
        f"/admin/packages/{package.id}/activate",
    )

    assert response.status_code == 303

    db.session.refresh(package)
    assert package.is_active is True


def test_admin_cannot_activate_package_with_inactive_lesson_type(
    client,
    user_factory,
    package_factory,
):
    admin = _make_admin(user_factory)
    package = package_factory(is_active=False)
    package_id = package.id

    package.lesson_type.is_active = False

    # Persist the test setup before making the request.
    # The route deliberately rolls back when activation is rejected.
    db.session.commit()

    login_as(client, admin)

    response = client.post(
        f"/admin/packages/{package_id}/activate",
    )

    assert response.status_code == 303

    saved_package = db.session.get(Package, package_id)

    assert saved_package is not None
    assert saved_package.is_active is False

    # A rejected activation must not produce an activation audit event.
    audit = db.session.scalar(
        select(AuditLog).where(
            AuditLog.action == "package.activated",
            AuditLog.entity_id == str(package_id),
        ),
    )

    assert audit is None


def test_package_edit_returns_404_for_missing_package(
    client,
    user_factory,
):
    admin = _make_admin(user_factory)
    login_as(client, admin)

    response = client.get("/admin/packages/999999/edit")

    assert response.status_code == 404


def test_package_status_change_returns_404_for_missing_package(
    client,
    user_factory,
):
    admin = _make_admin(user_factory)
    login_as(client, admin)

    response = client.post(
        "/admin/packages/999999/deactivate",
    )

    assert response.status_code == 404


def test_package_creation_requires_fresh_login(
    client,
    user_factory,
    lesson_type_factory,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory()

    login_as(client, admin, fresh=False)

    response = client.post(
        "/admin/packages/new",
        data=_package_data(lesson_type),
    )

    assert response.status_code == 302
    assert "reauthenticate" in response.headers["Location"]

    assert db.session.scalar(
        select(Package.id).where(
            Package.name == "English Starter",
        ),
    ) is None


def test_admin_cannot_update_package_to_duplicate_name(
    client,
    user_factory,
    package_factory,
):
    admin = _make_admin(user_factory)

    package = package_factory(name="Starter")
    package_factory(name="Advanced")

    login_as(client, admin)

    response = client.post(
        f"/admin/packages/{package.id}/edit",
        data={
            "lesson_type_id": str(package.lesson_type_id),
            "name": "Advanced",
            "description": "",
            "lesson_count": "5",
            "price": "500.00",
        },
    )

    assert response.status_code == 409

    db.session.refresh(package)

    assert package.name == "Starter"
