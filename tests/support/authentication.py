"""Shared authentication helpers for tests."""

from tests.support.users import TEST_PASSWORD


# --------------------------------------------------
# Test helpers
# --------------------------------------------------

def login(
        client,
        user,
        *,
        password=TEST_PASSWORD,
        next_url=None,
):
    """Submit the production login form for a test user."""

    query_string = (
        {"next": next_url}
        if next_url is not None
        else None
    )

    return client.post(
        "/login",
        query_string=query_string,
        data={
            "email": user.email,
            "phone_number": "",
            "password": password,
            "submit": "Submit",
        },
        follow_redirects=False,
    )


def login_as(client, user, *, fresh=True):
    """Authenticate a test user."""

    response = client.post(
        f"/_test/login/{user.id}",
        query_string={"fresh": str(fresh).lower()},
    )

    assert response.status_code == 204
