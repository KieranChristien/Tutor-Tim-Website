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
