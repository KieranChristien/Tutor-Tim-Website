
def test_homepage_returns_success(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.data


def test_privacy_page_returns_success(client):
    response = client.get("/privacy")
    assert response.status_code == 200
    assert response.data


def test_unknown_route_returns_404(client):
    response = client.get("/this-route-does-not-exist")
    assert response.status_code == 404
