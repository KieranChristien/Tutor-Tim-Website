from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from itertools import count
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import pytest
from flask import abort, request, session
from flask_login import login_user
from sqlalchemy.engine import make_url

from web import create_app
from web.decorators import (
    admin_required,
    fresh_admin_required,
    fresh_self_or_admin_required,
    self_or_admin_required,
)
from web.extensions import db, limiter, login_manager
from web.models.lesson import Lesson, LessonStatus, LessonType
from web.models.notification import Notification, NotificationChannel
from web.models.outbox import OutboxEvent
from web.models.package import Package, StudentPackage
from web.models.payment import (
    Payment,
    PaymentMethod,
    PaymentProvider,
    PaymentStatus,
)
from web.models.user import User, UserRole
from web.security.passwords import password_hash_fingerprint
from web.services.outbox import enqueue_outbox_event


# ==================================================
# APPLICATION FIXTURES
# ==================================================

@pytest.fixture(scope="session")
def app():
    """
    Create the application against an explicitly named,
    disposable PostgreSQL test database.
    """

    database_uri = os.environ.get("TEST_DATABASE_URI", "").strip()

    if not database_uri:
        pytest.fail(
            "Set TEST_DATABASE_URI to a dedicated PostgreSQL database, "
            "for example tutor_tim_test. Tests will not use DATABASE_URI."
        )

    url = make_url(database_uri)

    if not url.database or not url.database.lower().endswith("_test"):
        pytest.fail(
            "Refusing to run destructive test setup: the database name "
            "in TEST_DATABASE_URI must end with '_test'."
        )

    if url.get_backend_name() != "postgresql":
        pytest.fail(
            "The full test suite requires PostgreSQL; SQLite does not "
            "support the application's exclusion constraints or "
            "row-locking semantics."
        )

    # --------------------------------------------------
    # Preserve environment
    # --------------------------------------------------

    previous = {
        name: os.environ.get(name)
        for name in (
            "DATABASE_URI",
            "FLASK_KEY",
            "FLASK_DEBUG",
            "RATELIMIT_STORAGE_URI",
            "RATELIMIT_HMAC_KEY",
            "AUTH_NOTIFICATION_FERNET_KEY",
            "PUBLIC_BASE_URL",
        )
    }

    flask_app = None
    database_initialized = False

    try:
        # --------------------------------------------------
        # Configure test environment
        # --------------------------------------------------

        os.environ["DATABASE_URI"] = database_uri
        os.environ["FLASK_KEY"] = "pytest-only-secret-key"
        os.environ["FLASK_DEBUG"] = "false"
        os.environ["RATELIMIT_STORAGE_URI"] = "memory://"
        os.environ["RATELIMIT_HMAC_KEY"] = "pytest-only-hmac-key"
        os.environ["AUTH_NOTIFICATION_FERNET_KEY"] = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
        os.environ["PUBLIC_BASE_URL"] = "https://example.test"

        # --------------------------------------------------
        # Create application
        # --------------------------------------------------

        flask_app = create_app()

        flask_app.config.update(
            TESTING=True,
            WTF_CSRF_ENABLED=False,
        )

        # --------------------------------------------------
        # Initialise database
        # --------------------------------------------------

        with flask_app.app_context():
            with db.engine.begin() as connection:
                connection.exec_driver_sql(
                    "CREATE EXTENSION IF NOT EXISTS btree_gist"
                )

            db.create_all()
            database_initialized = True

        yield flask_app

    finally:
        # --------------------------------------------------
        # Dispose of database
        # --------------------------------------------------

        try:
            if flask_app is not None:
                with flask_app.app_context():
                    db.session.remove()

                    try:
                        if database_initialized:
                            db.drop_all()
                    finally:
                        db.engine.dispose()

        finally:
            # --------------------------------------------------
            # Restore environment
            # --------------------------------------------------

            for name, value in previous.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value


@pytest.fixture(autouse=True)
def clean_database(app):
    """
    Give each test an empty database schema and
    a clean SQLAlchemy session.
    """

    with app.app_context():
        db.session.remove()

        db.drop_all()
        db.create_all()

        try:
            yield
        finally:
            db.session.rollback()
            db.session.remove()


@pytest.fixture
def db_session():
    """Provide the current SQLAlchemy session."""

    return db.session


@pytest.fixture
def client(app):
    """Provide a Flask test client."""

    return app.test_client()


# ==================================================
# ERROR HANDLING AND AUTHENTICATION TEST ROUTES
# ==================================================

@pytest.fixture(scope="session", autouse=True)
def register_error_test_routes(app):
    """
    Register routes used exclusively for testing error
    handling and authentication.

    These routes are registered only on the pytest application,
    not on the production application.
    """

    # Preserve the original Flask-Login configuration.
    original_login_view = login_manager.login_view
    original_refresh_view = login_manager.refresh_view

    try:

        # --------------------------------------------------
        # 400 - Bad Request
        # --------------------------------------------------

        @app.post("/_test/errors/invalid-json")
        def test_invalid_json():
            request.get_json(force=True)
            return "", 204

        # --------------------------------------------------
        # Login and reauthentication destinations
        # --------------------------------------------------

        @app.get("/_test/login-required")
        def test_login_required():
            return "Login required.", 200

        @app.get("/_test/reauthenticate")
        def test_reauthenticate():
            return "Fresh login required.", 200

        login_manager.login_view = "test_login_required"
        login_manager.refresh_view = "test_reauthenticate"

        # --------------------------------------------------
        # Test authentication helper
        # --------------------------------------------------

        @app.post("/_test/login/<int:user_id>")
        def test_login_user(user_id: int):
            user = db.session.get(User, user_id)

            if user is None:
                abort(404)

            fresh = (
                    request.args.get("fresh", "true").lower()
                    in {"true", "1", "yes"}
            )

            login_user(user, fresh=fresh)

            session["_password_hash_fingerprint"] = (
                password_hash_fingerprint(user.password_hash)
            )

            return "", 204

        # --------------------------------------------------
        # Standard authentication tests
        # --------------------------------------------------

        @app.get("/_test/errors/admin")
        @admin_required
        def test_admin_access():
            return "Administrator access granted.", 200

        @app.get("/_test/errors/users/<int:user_id>")
        @self_or_admin_required
        def test_self_or_admin_access(user_id: int):
            return "Account access granted.", 200

        # --------------------------------------------------
        # Fresh authentication tests
        # --------------------------------------------------

        @app.get("/_test/errors/fresh-admin")
        @fresh_admin_required
        def test_fresh_admin_access():
            return "Fresh administrator access granted.", 200

        @app.get("/_test/errors/fresh-users/<int:user_id>")
        @fresh_self_or_admin_required
        def test_fresh_self_or_admin_access(user_id: int):
            return "Fresh account access granted.", 200

        # --------------------------------------------------
        # 405 - Method Not Allowed
        # --------------------------------------------------

        # POST / will produce a genuine 405 response
        # because the homepage only accepts GET.

        # --------------------------------------------------
        # 413 - Request Entity Too Large
        # --------------------------------------------------

        @app.post("/_test/errors/upload")
        def test_upload():
            request.get_data()
            return "", 204

        # --------------------------------------------------
        # 429 - Too Many Requests
        # --------------------------------------------------

        @app.get("/_test/errors/rate-limit")
        @limiter.limit("1 per minute")
        def test_rate_limit():
            return "Request successful.", 200

        # --------------------------------------------------
        # 500 - Internal Server Error
        # --------------------------------------------------

        @app.get("/_test/errors/internal")
        def test_internal_error():
            raise RuntimeError("Intentional test exception.")

        yield app

    finally:
        # Restore the original Flask-Login configuration.
        login_manager.login_view = original_login_view
        login_manager.refresh_view = original_refresh_view


# ==================================================
# USER FACTORY
# ==================================================

@pytest.fixture
def user_factory(db_session):
    sequence = count(1)

    def make_user(
            *,
            role: UserRole = UserRole.STUDENT,
            name: str | None = None,
            email: str | None = None,
            phone_number: str | None = None,
            is_active: bool = True,
            timezone_name: str = "Africa/Johannesburg",
    ) -> User:
        number = next(sequence)

        user = User(
            name=name or f"Test User {number}",
            email=(
                email
                if email is not None
                else f"user{number}@example.test"
            ),
            phone_number=phone_number,
            password_hash="test-password-hash",
            role=role,
            is_active=is_active,
            timezone=timezone_name,
        )

        db_session.add(user)
        db_session.flush()

        return user

    return make_user


# ==================================================
# LESSON TYPE FACTORY
# ==================================================

@pytest.fixture
def lesson_type_factory(db_session):
    sequence = count(1)

    def make_lesson_type(
            *,
            name: str | None = None,
            duration_minutes: int = 60,
            slot_interval_minutes: int = 60,
            is_active: bool = True,
    ) -> LessonType:
        number = next(sequence)

        item = LessonType(
            name=name or f"Lesson type {number}",
            duration_minutes=duration_minutes,
            slot_interval_minutes=slot_interval_minutes,
            is_active=is_active,
        )

        db_session.add(item)
        db_session.flush()

        return item

    return make_lesson_type


# ==================================================
# PACKAGE FACTORY
# ==================================================

@pytest.fixture
def package_factory(db_session, lesson_type_factory):
    sequence = count(1)

    def make_package(
            *,
            lesson_type: LessonType | None = None,
            name: str | None = None,
            lesson_count: int = 5,
            price: Decimal = Decimal("500.00"),
            currency: str = "EUR",
            is_active: bool = True,
    ) -> Package:
        number = next(sequence)

        lesson_type = lesson_type or lesson_type_factory()

        package = Package(
            lesson_type_id=lesson_type.id,
            name=name or f"Package {number}",
            lesson_count=lesson_count,
            price=price,
            currency=currency,
            is_active=is_active,
        )

        db_session.add(package)
        db_session.flush()

        return package

    return make_package


# ==================================================
# STUDENT PACKAGE FACTORY
# ==================================================

@pytest.fixture
def student_package_factory(db_session, user_factory, package_factory):
    def make_student_package(
            *,
            student: User | None = None,
            package: Package | None = None,
            credits_granted: int | None = None,
            credits_remaining: int | None = None,
            price_paid: Decimal | None = None,
            currency: str | None = None,
            status=None,
            acquisition_idempotency_key: str | None = None,
    ) -> StudentPackage:
        from web.models.package import StudentPackageStatus

        student = student or user_factory()
        package = package or package_factory()

        granted = (
            credits_granted
            if credits_granted is not None
            else package.lesson_count
        )

        remaining = (
            credits_remaining
            if credits_remaining is not None
            else 0
        )

        item = StudentPackage(
            student_id=student.id,
            package_id=package.id,
            lesson_type_id=package.lesson_type_id,
            credits_granted=granted,
            credits_remaining=remaining,
            price_paid=(
                price_paid
                if price_paid is not None
                else package.price
            ),
            currency=currency or package.currency,
            status=status or StudentPackageStatus.PENDING_PAYMENT,
            acquisition_idempotency_key=acquisition_idempotency_key,
        )

        db_session.add(item)
        db_session.flush()

        return item

    return make_student_package


# ==================================================
# PAYMENT FACTORY
# ==================================================

@pytest.fixture
def payment_factory(db_session, student_package_factory, user_factory):
    sequence = count(1)

    def make_payment(
            *,
            student_package: StudentPackage | None = None,
            created_by: User | None = None,
            provider: PaymentProvider = PaymentProvider.PAYPAL,
            method: PaymentMethod = PaymentMethod.HOSTED_CHECKOUT,
            status: PaymentStatus = PaymentStatus.PENDING,
            amount: Decimal | None = None,
            currency: str | None = None,
            refunded_amount: Decimal = Decimal("0.00"),
            provider_reference: str | None = None,
            paid_at: datetime | None = None,
            idempotency_key: str | None = None,
    ) -> Payment:
        number = next(sequence)

        student_package = (
                student_package
                or student_package_factory()
        )

        package_student = db_session.get(
            User,
            student_package.student_id,
        )

        created_by = (
                created_by
                or package_student
                or user_factory()
        )

        payment = Payment(
            student_package_id=student_package.id,
            created_by_id=created_by.id if created_by else None,
            provider=provider,
            method=method,
            status=status,
            amount=(
                amount
                if amount is not None
                else student_package.price_paid
            ),
            refunded_amount=refunded_amount,
            currency=currency or student_package.currency,
            provider_reference=provider_reference,
            idempotency_key=(
                    idempotency_key
                    or f"payment-idempotency-{number}"
            ),
            paid_at=paid_at,
        )

        db_session.add(payment)
        db_session.flush()

        return payment

    return make_payment


# ==================================================
# LESSON FACTORY
# ==================================================

@pytest.fixture
def lesson_factory(db_session, user_factory, lesson_type_factory):
    sequence = count(1)

    def make_lesson(
            *,
            student: User | None = None,
            created_by: User | None = None,
            lesson_type: LessonType | None = None,
            start_at: datetime | None = None,
            end_at: datetime | None = None,
            status: LessonStatus = LessonStatus.BOOKED,
    ) -> Lesson:
        number = next(sequence)

        student = student or user_factory()

        created_by = (
                created_by
                or user_factory(role=UserRole.ADMIN)
        )

        lesson_type = lesson_type or lesson_type_factory()

        start = (
                start_at
                or datetime(
            2030, 1, 1, 9, 0, tzinfo=timezone.utc
        ) + timedelta(days=number)
        )

        end = (
                end_at
                or start + timedelta(minutes=lesson_type.duration_minutes)
        )

        lesson = Lesson(
            student_id=student.id,
            created_by_id=created_by.id,
            lesson_type_id=lesson_type.id,
            start_at=start,
            end_at=end,
            status=status,
        )

        db_session.add(lesson)
        db_session.flush()

        return lesson

    return make_lesson


# ==================================================
# OUTBOX FACTORY
# ==================================================

@pytest.fixture
def outbox_factory(db_session):
    sequence = count(1)

    def make_outbox(
            *,
            event_type: str = "test.event",
            event_key: str | None = None,
            payload: dict | None = None,
            max_attempts: int = 12,
    ) -> OutboxEvent:
        number = next(sequence)

        return enqueue_outbox_event(
            event_type,
            payload if payload is not None else {"number": number},
            event_key=event_key or f"test-event-{number}",
            aggregate_type="test",
            aggregate_id=number,
            max_attempts=max_attempts,
        )

    return make_outbox


# ==================================================
# NOTIFICATION FACTORY
# ==================================================

@pytest.fixture
def notification_factory(db_session):
    sequence = count(1)

    def make_notification(
            *,
            scheduled_at: datetime | None = None,
            available_at: datetime | None = None,
            max_attempts: int = 8,
            idempotency_key: str | None = None,
    ) -> Notification:
        number = next(sequence)

        notification = Notification(
            channel=NotificationChannel.EMAIL,
            recipient=f"recipient{number}@example.test",
            template_key="lesson.reminder",
            payload={"lesson_id": number},
            idempotency_key=(
                    idempotency_key
                    or f"notification-{number}"
            ),
            scheduled_at=scheduled_at,
            available_at=(
                    available_at
                    or datetime.now(timezone.utc) - timedelta(seconds=1)
            ),
            max_attempts=max_attempts,
        )

        db_session.add(notification)
        db_session.flush()

        return notification

    return make_notification


# ==================================================
# PAID PURCHASE FACTORY
# ==================================================

@pytest.fixture
def paid_purchase_factory(
        db_session,
        user_factory,
        package_factory,
        student_package_factory,
        payment_factory,
):
    sequence = count(1)

    def make_paid_purchase(
            *,
            price: Decimal = Decimal("500.00"),
    ):
        from web.models.package import StudentPackageStatus
        from web.services.payment_processing import confirm_payment_success

        number = next(sequence)

        student = user_factory()
        catalog_package = package_factory(price=price)

        student_package = student_package_factory(
            student=student,
            package=catalog_package,
            credits_granted=catalog_package.lesson_count,
            credits_remaining=0,
            price_paid=price,
            currency=catalog_package.currency,
            status=StudentPackageStatus.PENDING_PAYMENT,
        )

        payment = payment_factory(
            student_package=student_package,
            created_by=student,
            amount=price,
            currency=catalog_package.currency,
            idempotency_key=f"paid-purchase-{number}",
        )

        confirm_payment_success(
            payment_id=payment.id,
            provider_reference=f"provider-reference-{number}",
            idempotency_key=f"credit-grant-{number}",
        )

        db_session.flush()

        return student, catalog_package, student_package, payment

    return make_paid_purchase
