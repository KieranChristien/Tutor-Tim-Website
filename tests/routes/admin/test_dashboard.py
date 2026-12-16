import re

from datetime import datetime, timedelta, timezone

from tests.support.authentication import login_as
from tests.support.users import make_verified_user

from web.models.user import UserRole


def test_anonymous_user_is_redirected_from_admin_dashboard(client):

    response = client.get("/admin/")

    assert response.status_code == 302

    assert response.headers["Location"].startswith(
        "/_test/login-required",
    )


def test_student_cannot_access_admin_dashboard(
    client,
    user_factory,
):

    student = make_verified_user(user_factory)

    login_as(client, student)

    response = client.get("/admin/")

    assert response.status_code == 403


def test_admin_can_access_admin_dashboard(
    client,
    user_factory,
):

    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )

    login_as(client, admin)

    response = client.get("/admin/")

    assert response.status_code == 200

    assert b"Admin dashboard" in response.data

    assert b"Administrator tools" in response.data

    assert response.headers["Cache-Control"] == "no-store"

    assert response.headers["Referrer-Policy"] == "no-referrer"


def test_dashboard_displays_current_operational_counts(
    client,
    user_factory,
    lesson_type_factory,
    package_factory,
    lesson_factory,
):

    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )

    student = make_verified_user(
        user_factory,
        email="active-student@example.com",
    )

    make_verified_user(
        user_factory,
        email="inactive-student@example.com",
        is_active=False,
    )

    # --------------------------------------------------
    # Lesson types
    # --------------------------------------------------

    active_lesson_type = lesson_type_factory(
        name="Active lesson type",
        is_active=True,
    )

    lesson_type_factory(
        name="Inactive lesson type",
        is_active=False,
    )

    # --------------------------------------------------
    # Packages
    # --------------------------------------------------

    package_factory(
        lesson_type=active_lesson_type,
        name="Active package",
        is_active=True,
    )

    package_factory(
        lesson_type=active_lesson_type,
        name="Inactive package",
        is_active=False,
    )

    # --------------------------------------------------
    # Lessons
    # --------------------------------------------------

    future_start = (
        datetime.now(timezone.utc) + timedelta(days=2)
    )

    lesson_factory(
        student=student,
        created_by=admin,
        lesson_type=active_lesson_type,
        start_at=future_start,
        end_at=future_start + timedelta(
            minutes=active_lesson_type.duration_minutes,
        ),
    )

    past_start = (
        datetime.now(timezone.utc) - timedelta(days=2)
    )

    lesson_factory(
        student=student,
        created_by=admin,
        lesson_type=active_lesson_type,
        start_at=past_start,
        end_at=past_start + timedelta(
            minutes=active_lesson_type.duration_minutes,
        ),
    )

    # --------------------------------------------------
    # Request dashboard
    # --------------------------------------------------

    login_as(client, admin)

    response = client.get("/admin/")

    assert response.status_code == 200

    assert b"Active students" in response.data
    assert b"Upcoming booked lessons" in response.data
    assert b"Active lesson types" in response.data
    assert b"Active packages" in response.data

    metric_values = re.findall(
        r'<strong class="admin-metric-value">\s*(\d+)\s*</strong>',
        response.get_data(as_text=True),
    )

    assert metric_values == ["1", "1", "1", "1"]


def test_admin_account_navigation_includes_dashboard_link(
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

    assert b"Admin dashboard" in response.data

    assert b'href="/admin/"' in response.data


def test_student_navigation_does_not_include_admin_dashboard(
    client,
    user_factory,
):

    student = make_verified_user(user_factory)

    login_as(client, student)

    response = client.get("/student/account")

    assert response.status_code == 200

    assert b"Admin dashboard" not in response.data
