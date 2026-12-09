from web.models.user import UserRole


# --------------------------------------------------
# Test helpers
# --------------------------------------------------

def login_as(client, user, *, fresh=True):
    """Authenticate a test user."""

    response = client.post(
        f"/_test/login/{user.id}",
        query_string={"fresh": str(fresh).lower()},
    )

    assert response.status_code == 204


# --------------------------------------------------
# 400 - Bad Request
# --------------------------------------------------

def test_bad_request_returns_400(client):
    response = client.post(
        "/_test/errors/invalid-json",
        data='{"broken":',
        content_type="application/json",
    )

    assert response.status_code == 400
    assert b"Bad Request" in response.data


# --------------------------------------------------
# 403 - Forbidden
# --------------------------------------------------

def test_admin_required_rejects_non_admin(client, user_factory):
    student = user_factory(role=UserRole.STUDENT)

    login_as(client, student)

    response = client.get("/_test/errors/admin")

    assert response.status_code == 403
    assert b"Access Denied" in response.data


def test_admin_required_allows_admin(client, user_factory):
    admin = user_factory(role=UserRole.ADMIN)

    login_as(client, admin)

    response = client.get("/_test/errors/admin")

    assert response.status_code == 200
    assert b"Administrator access granted." in response.data


def test_self_or_admin_allows_owner(client, user_factory):
    student = user_factory(role=UserRole.STUDENT)

    login_as(client, student)

    response = client.get(
        f"/_test/errors/users/{student.id}"
    )

    assert response.status_code == 200


def test_self_or_admin_rejects_other_user(client, user_factory):
    student = user_factory(role=UserRole.STUDENT)
    another_student = user_factory(role=UserRole.STUDENT)

    login_as(client, student)

    response = client.get(
        f"/_test/errors/users/{another_student.id}"
    )

    assert response.status_code == 403
    assert b"Access Denied" in response.data


def test_self_or_admin_allows_admin(client, user_factory):
    admin = user_factory(role=UserRole.ADMIN)
    student = user_factory(role=UserRole.STUDENT)

    login_as(client, admin)

    response = client.get(
        f"/_test/errors/users/{student.id}"
    )

    assert response.status_code == 200


# --------------------------------------------------
# Fresh admin authentication
# --------------------------------------------------

def test_fresh_admin_allows_fresh_admin(client, user_factory):
    admin = user_factory(role=UserRole.ADMIN)

    login_as(client, admin)

    response = client.get("/_test/errors/fresh-admin")

    assert response.status_code == 200


def test_fresh_admin_rejects_non_admin(client, user_factory):
    student = user_factory(role=UserRole.STUDENT)

    login_as(client, student)

    response = client.get("/_test/errors/fresh-admin")

    assert response.status_code == 403


def test_fresh_admin_requires_reauthentication(client, user_factory):
    admin = user_factory(role=UserRole.ADMIN)

    login_as(client, admin, fresh=False)

    response = client.get("/_test/errors/fresh-admin")

    assert response.status_code == 302
    assert "/_test/reauthenticate" in response.location


# --------------------------------------------------
# Fresh self-or-admin authentication
# --------------------------------------------------

def test_fresh_self_or_admin_allows_owner(client, user_factory):
    student = user_factory(role=UserRole.STUDENT)

    login_as(client, student)

    response = client.get(
        f"/_test/errors/fresh-users/{student.id}"
    )

    assert response.status_code == 200


def test_fresh_self_or_admin_rejects_other_user(client, user_factory):
    student = user_factory(role=UserRole.STUDENT)
    another_student = user_factory(role=UserRole.STUDENT)

    login_as(client, student)

    response = client.get(
        f"/_test/errors/fresh-users/{another_student.id}"
    )

    assert response.status_code == 403


def test_fresh_self_or_admin_allows_admin(client, user_factory):
    admin = user_factory(role=UserRole.ADMIN)
    student = user_factory(role=UserRole.STUDENT)

    login_as(client, admin)

    response = client.get(
        f"/_test/errors/fresh-users/{student.id}"
    )

    assert response.status_code == 200


def test_fresh_self_or_admin_requires_reauthentication(
        client,
        user_factory,
):
    student = user_factory(role=UserRole.STUDENT)

    login_as(client, student, fresh=False)

    response = client.get(
        f"/_test/errors/fresh-users/{student.id}"
    )

    assert response.status_code == 302
    assert "/_test/reauthenticate" in response.location


# --------------------------------------------------
# 404 - Not Found
# --------------------------------------------------

def test_unknown_route_returns_404(client):
    response = client.get(
        "/this-route-does-not-exist"
    )

    assert response.status_code == 404
    assert b"Page Not Found" in response.data


# --------------------------------------------------
# 405 - Method Not Allowed
# --------------------------------------------------

def test_method_not_allowed_returns_405(client):
    response = client.post("/")

    assert response.status_code == 405
    assert b"Method Not Allowed" in response.data

    assert "GET" in response.headers.get("Allow", "")


# --------------------------------------------------
# 413 - Request Entity Too Large
# --------------------------------------------------

def test_request_too_large_returns_413(client, app, monkeypatch):
    # Temporarily reduce the maximum request size to 8 bytes.
    monkeypatch.setitem(
        app.config,
        "MAX_CONTENT_LENGTH",
        8,
    )

    response = client.post(
        "/_test/errors/upload",
        data=b"0123456789",
    )

    assert response.status_code == 413
    assert b"Request Too Large" in response.data


# --------------------------------------------------
# 429 - Too Many Requests
# --------------------------------------------------

def test_rate_limit_returns_429(client):
    remote_address = "192.0.2.10"

    first_response = client.get(
        "/_test/errors/rate-limit",
        environ_overrides={"REMOTE_ADDR": remote_address},
    )

    second_response = client.get(
        "/_test/errors/rate-limit",
        environ_overrides={"REMOTE_ADDR": remote_address},
    )

    assert first_response.status_code == 200
    assert second_response.status_code == 429
    assert b"Too Many Requests" in second_response.data


# --------------------------------------------------
# 500 - Internal Server Error
# --------------------------------------------------

def test_internal_server_error_returns_500(
        client,
        app,
        monkeypatch,
):
    # Flask normally propagates exceptions when TESTING=True.
    # Disable propagation so the registered 500 handler runs.
    monkeypatch.setitem(
        app.config,
        "PROPAGATE_EXCEPTIONS",
        False,
    )

    response = client.get(
        "/_test/errors/internal"
    )

    assert response.status_code == 500

    assert b"Internal Server Error" in response.data

    # Never expose internal exception details.
    assert b"Intentional test exception" not in response.data
    assert b"Traceback" not in response.data


# --------------------------------------------------
# CSRF protection for state-changing requests
# --------------------------------------------------

def test_logout_rejects_post_without_csrf_token(
        client,
        app,
        monkeypatch,
        user_factory,
):
    student = user_factory(
        role=UserRole.STUDENT,
    )

    login_as(
        client,
        student,
    )

    # Most route tests disable CSRF globally.
    # Enable it specifically for this test.
    monkeypatch.setitem(
        app.config,
        "WTF_CSRF_ENABLED",
        True,
    )

    response = client.post(
        "/logout",
    )

    assert response.status_code == 400

    # The request must be rejected before the logout view runs.
    with client.session_transaction() as browser_session:
        assert browser_session.get("_user_id") == str(student.id)
