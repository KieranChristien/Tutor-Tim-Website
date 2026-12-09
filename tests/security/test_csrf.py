from tests.support.authentication import login_as
from web.models.user import UserRole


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
