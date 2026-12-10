from web.forms.auth import LoginForm


def test_login_form_accepts_default_user_factory_email(
        app,
        user_factory,
):
    """The default test identity must pass the real email validator."""
    user = user_factory()

    with app.test_request_context(
            "/login",
            method="POST",
            data={
                "email": user.email,
                "phone_number": "",
                "password": "ExamplePassword123",
                "submit": "Submit",
            },
    ):
        form = LoginForm()

        assert form.validate_on_submit(), form.errors


def test_default_user_factory_emails_are_unique(
        user_factory,
):
    first = user_factory()
    second = user_factory()

    assert first.email != second.email
    assert first.email.endswith("@example.com")
    assert second.email.endswith("@example.com")
