"""Application-wide HTTP request and response hooks."""

from uuid import uuid4

from flask import Flask, Response, g


def register_request_hooks(app: Flask) -> None:
    """Register global request ID and response security hooks."""

    @app.before_request
    def assign_request_id() -> None:
        """Generate an internal correlation ID for each request."""

        g.request_id = uuid4().hex

    @app.after_request
    def add_response_headers(response: Response) -> Response:
        """Add global security and request correlation headers."""

        security_headers = {
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "strict-origin-when-cross-origin",
            "Permissions-Policy": (
                "camera=(), microphone=(), geolocation=()"
            ),
        }

        for name, value in security_headers.items():
            response.headers.setdefault(name, value)

        request_id = getattr(g, "request_id", None)

        if request_id:
            response.headers["X-Request-ID"] = request_id

        return response
