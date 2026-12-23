import re

from sqlalchemy import select

from tests.support.authentication import login_as
from tests.support.users import make_verified_user

import web.routes.admin as admin_routes

from web import db
from web.constants.currencies import BASE_CURRENCY
from web.models.audit_log import AuditLog
from web.models.package import Package
from web.models.user import UserRole
from web.services.audit import record_user_audit_event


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
        "display_label": "STARTER",
        "ideal_for": "Students building confidence.",
        "recommended_pace": "One lesson per week.",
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
    assert package.display_label == "STARTER"
    assert package.ideal_for == "Students building confidence."
    assert package.recommended_pace == "One lesson per week."
    assert package.lesson_count == 5
    assert str(package.price) == "250.00"
    assert package.is_one_time is False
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

    db.session.commit()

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
        "display_label": "ADVANCED",
        "ideal_for": "Advanced positions",
        "recommended_pace": "8 weeks, flexible",
        "lesson_count": "10",
        "price": "750.00",
        "is_one_time": "y",
    }

    response = client.post(
        f"/admin/packages/{package.id}/edit",
        data=data,
    )

    assert response.status_code == 303

    db.session.refresh(package)

    assert package.name == "English Advanced"
    assert package.description == "Advanced lessons."
    assert package.display_label == "ADVANCED"
    assert package.ideal_for == "Advanced positions"
    assert package.recommended_pace == "8 weeks, flexible"
    assert package.lesson_count == 10
    assert str(package.price) == "750.00"
    assert package.is_one_time is True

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


def test_package_update_requires_fresh_login(
    client,
    user_factory,
    package_factory,
):
    admin = _make_admin(user_factory)

    package = package_factory(name="English Starter")

    login_as(client, admin, fresh=False)

    response = client.post(
        f"/admin/packages/{package.id}/edit",
        data={
            "lesson_type_id": str(package.lesson_type_id),
            "name": "English Advanced",
            "description": "",
            "lesson_count": "5",
            "price": "500.00",
        },
    )

    assert response.status_code == 302
    assert "reauthenticate" in response.headers["Location"]

    assert db.session.scalar(
        select(Package.id).where(
            Package.name == "English Advanced",
        ),
    ) is None

    db.session.refresh(package)

    assert package.name == "English Starter"
    assert package.lesson_count == 5
    assert str(package.price) == "500.00"

    assert db.session.scalar(
        select(AuditLog.id).where(
            AuditLog.action == "package.updated",
            AuditLog.entity_id == str(package.id),
        ),
    ) is None


def test_package_activation_requires_fresh_login(
    client,
    user_factory,
    package_factory,
):
    admin = _make_admin(user_factory)

    package = package_factory(
        name="English Starter",
        is_active=False,
    )

    login_as(client, admin, fresh=False)

    response = client.post(
        f"/admin/packages/{package.id}/activate",
    )

    assert response.status_code == 302
    assert "reauthenticate" in response.headers["Location"]

    db.session.refresh(package)

    assert package.is_active is False

    assert db.session.scalar(
        select(AuditLog.id).where(
            AuditLog.action == "package.activated",
            AuditLog.entity_id == str(package.id),
        ),
    ) is None


def test_package_deactivation_requires_fresh_login(
    client,
    user_factory,
    package_factory,
):
    admin = _make_admin(user_factory)

    package = package_factory(
        name="English Starter",
        is_active=True,
    )

    login_as(client, admin, fresh=False)

    response = client.post(
        f"/admin/packages/{package.id}/deactivate",
    )

    assert response.status_code == 302
    assert "reauthenticate" in response.headers["Location"]

    db.session.refresh(package)

    assert package.is_active is True

    assert db.session.scalar(
        select(AuditLog.id).where(
            AuditLog.action == "package.deactivated",
            AuditLog.entity_id == str(package.id),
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

    db.session.commit()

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


def test_package_creation_handles_database_unique_name_violation(
    client,
    user_factory,
    lesson_type_factory,
    package_factory,
    monkeypatch,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory()

    existing_package = package_factory(
        name="English Starter",
    )

    existing_package_id = existing_package.id

    db.session.commit()

    login_as(client, admin)

    def force_unique_name_violation(**kwargs):
        conflicting_package = Package(
            lesson_type_id=kwargs["lesson_type_id"],
            name=kwargs["name"],
            description=kwargs["description"],
            lesson_count=kwargs["lesson_count"],
            price=kwargs["price"],
            currency=BASE_CURRENCY,
            is_active=True,
        )

        db.session.add(conflicting_package)
        db.session.flush()

    monkeypatch.setattr(
        admin_routes,
        "create_package_record",
        force_unique_name_violation,
    )

    response = client.post(
        "/admin/packages/new",
        data=_package_data(lesson_type),
    )

    assert response.status_code == 409
    assert b"already exists" in response.data

    saved_package = db.session.get(
        Package,
        existing_package_id,
    )

    assert saved_package is not None
    assert saved_package.name == "English Starter"

    assert db.session.scalar(
        select(AuditLog.id).where(
            AuditLog.action == "package.created",
        ),
    ) is None


def test_package_creation_rolls_back_after_database_integrity_error(
    client,
    user_factory,
    lesson_type_factory,
    monkeypatch,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory()
    db.session.commit()

    login_as(client, admin)

    def force_integrity_violation(**kwargs):
        package = Package(
            lesson_type_id=kwargs["lesson_type_id"],
            name=kwargs["name"],
            description=kwargs["description"],
            lesson_count=kwargs["lesson_count"],
            price=kwargs["price"],
            currency=BASE_CURRENCY,
            is_active=True,
        )

        db.session.add(package)
        db.session.flush()

        record_user_audit_event(
            actor=kwargs["actor"],
            action="package.created",
            entity_type="package",
            entity_id=package.id,
            new_values={
                "name": package.name,
            },
        )

        # Deliberately violate ck_packages_lesson_count.
        package.lesson_count = 0

        db.session.flush()

    monkeypatch.setattr(
        admin_routes,
        "create_package_record",
        force_integrity_violation,
    )

    response = client.post(
        "/admin/packages/new",
        data=_package_data(lesson_type),
    )

    assert response.status_code == 500
    assert b"Unable to create the package" in response.data

    # The attempted package must not remain in the database.
    assert db.session.scalar(
        select(Package.id).where(
            Package.name == "English Starter",
        ),
    ) is None

    # Its audit event must also have been rolled back.
    assert db.session.scalar(
        select(AuditLog.id).where(
            AuditLog.action == "package.created",
        ),
    ) is None


def test_package_update_handles_database_unique_name_violation(
    client,
    user_factory,
    package_factory,
    monkeypatch,
):
    admin = _make_admin(user_factory)

    package = package_factory(
        name="Starter",
    )

    existing_package = package_factory(
        name="Advanced",
    )

    package_id = package.id
    existing_package_id = existing_package.id
    lesson_type_id = package.lesson_type_id

    target_name = existing_package.name

    db.session.commit()

    login_as(client, admin)

    def force_unique_name_violation(package_id, **kwargs):
        package_to_update = db.session.get(
            Package,
            package_id,
        )

        old_name = package_to_update.name

        package_to_update.name = target_name

        record_user_audit_event(
            actor=kwargs["actor"],
            action="package.updated",
            entity_type="package",
            entity_id=package_to_update.id,
            old_values={
                "name": old_name,
            },
            new_values={
                "name": target_name,
            },
        )

        db.session.flush()

    monkeypatch.setattr(
        admin_routes,
        "update_package_record",
        force_unique_name_violation,
    )

    response = client.post(
        f"/admin/packages/{package_id}/edit",
        data={
            "lesson_type_id": str(lesson_type_id),
            "name": "Advanced",
            "description": "",
            "lesson_count": "5",
            "price": "500.00",
        },
    )

    assert response.status_code == 409
    assert b"already exists" in response.data

    saved_package = db.session.get(
        Package,
        package_id,
    )

    assert saved_package is not None
    assert saved_package.name == "Starter"

    saved_existing_package = db.session.get(
        Package,
        existing_package_id,
    )

    assert saved_existing_package is not None
    assert saved_existing_package.name == "Advanced"

    # No partial update audit event should remain.
    assert db.session.scalar(
        select(AuditLog.id).where(
            AuditLog.action == "package.updated",
            AuditLog.entity_id == str(package_id),
        ),
    ) is None


def test_package_update_rolls_back_after_database_integrity_error(
    client,
    user_factory,
    package_factory,
    monkeypatch,
):
    admin = _make_admin(user_factory)

    package = package_factory(
        name="Starter",
        lesson_count=5,
    )

    package_id = package.id
    lesson_type_id = package.lesson_type_id

    original_name = package.name
    original_lesson_count = package.lesson_count
    original_price = package.price

    db.session.commit()

    login_as(client, admin)

    def force_integrity_violation(package_id, **kwargs):
        package_to_update = db.session.get(
            Package,
            package_id,
        )

        old_name = package_to_update.name

        package_to_update.name = kwargs["name"]

        record_user_audit_event(
            actor=kwargs["actor"],
            action="package.updated",
            entity_type="package",
            entity_id=package_to_update.id,
            old_values={
                "name": old_name,
                "lesson_count": package_to_update.lesson_count,
            },
            new_values={
                "name": kwargs["name"],
                "lesson_count": 0,
            },
        )

        # Deliberately violate ck_packages_lesson_count.
        package_to_update.lesson_count = 0

        db.session.flush()

    monkeypatch.setattr(
        admin_routes,
        "update_package_record",
        force_integrity_violation,
    )

    response = client.post(
        f"/admin/packages/{package_id}/edit",
        data={
            "lesson_type_id": str(lesson_type_id),
            "name": "Updated Package",
            "description": "",
            "lesson_count": "10",
            "price": "750.00",
        },
    )

    assert response.status_code == 500
    assert b"Unable to update the package" in response.data

    saved_package = db.session.get(
        Package,
        package_id,
    )

    assert saved_package is not None
    assert saved_package.name == original_name
    assert saved_package.lesson_count == original_lesson_count
    assert saved_package.price == original_price

    # The failed update must not leave an audit event.
    assert db.session.scalar(
        select(AuditLog.id).where(
            AuditLog.action == "package.updated",
            AuditLog.entity_id == str(package_id),
        ),
    ) is None


def test_admin_can_create_one_time_package(
    client,
    user_factory,
    lesson_type_factory,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory()

    login_as(client, admin)

    data = _package_data(lesson_type)
    data["is_one_time"] = "y"

    response = client.post(
        "/admin/packages/new",
        data=data,
    )

    assert response.status_code == 303

    package = db.session.scalar(
        select(Package).where(
            Package.name == "English Starter",
        ),
    )

    assert package is not None
    assert package.is_one_time is True


def test_admin_can_change_one_time_package_back_to_recurring(
    client,
    user_factory,
    package_factory,
):
    admin = _make_admin(user_factory)

    package = package_factory(
        is_one_time=True,
    )

    login_as(client, admin)

    data = _package_data(package.lesson_type)
    data["name"] = "Updated recurring package"

    # Deliberately omit is_one_time.
    response = client.post(
        f"/admin/packages/{package.id}/edit",
        data=data,
    )

    assert response.status_code == 303

    db.session.refresh(package)

    assert package.name == "Updated recurring package"
    assert package.is_one_time is False


# ==================================================
# DELETION
# ==================================================

def test_admin_can_delete_unused_inactive_package_from_directory(
    client,
    user_factory,
    package_factory,
):
    admin = _make_admin(user_factory)

    package_factory(
        name="Unused package",
        is_active=False,
    )

    login_as(client, admin)

    response = client.get("/admin/packages")

    assert response.status_code == 200

    match = re.search(
        rb'<article class="pack.*?</article>',
        response.data,
        re.DOTALL,
    )

    assert match is not None
    assert b"Delete" in match.group()
    assert re.search(
        rb'<button[^>]*\bdisabled\b[^>]*>\s*Delete',
        match.group(),
        re.DOTALL,
    ) is None


def test_admin_cannot_delete_package_with_student_packages_from_directory(
    client,
    user_factory,
    package_factory,
    student_package_factory,
):
    admin = _make_admin(user_factory)

    package = package_factory(
        name="Previously purchased package",
        is_active=False,
    )

    student_package_factory(
        package=package,
    )

    login_as(client, admin)

    response = client.get("/admin/packages")

    assert response.status_code == 200

    match = re.search(
        rb'<article class="pack.*?</article>',
        response.data,
        re.DOTALL,
    )

    assert match is not None
    assert re.search(
        rb'<button[^>]*\bdisabled\b[^>]*>\s*Delete',
        match.group(),
        re.DOTALL,
    ) is not None


def test_admin_cannot_delete_active_package_from_directory(
    client,
    user_factory,
    package_factory,
    student_package_factory,
):
    admin = _make_admin(user_factory)

    package_factory(
        name="Unused package",
        is_active=True,
    )

    login_as(client, admin)

    response = client.get("/admin/packages")

    assert response.status_code == 200

    match = re.search(
        rb'<article class="pack.*?</article>',
        response.data,
        re.DOTALL,
    )

    assert match is not None
    assert re.search(
        rb'<button[^>]*\bdisabled\b[^>]*>\s*Delete',
        match.group(),
        re.DOTALL,
    ) is not None
