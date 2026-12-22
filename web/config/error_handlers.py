from flask import Flask, render_template
from werkzeug.exceptions import HTTPException

# --------------------------------------------------
# Error messages
# --------------------------------------------------

ERROR_MESSAGES = {
    400: (
        "Bad Request",
        "Your request could not be processed. "
        "Please check it and try again.",
    ),
    403: (
        "Access Denied",
        "You don't have permission to access this resource.",
    ),
    404: (
        "Page Not Found",
        "The page you're looking for couldn't be found. "
        "It may have moved or no longer exist.",
    ),
    405: (
        "Method Not Allowed",
        "The requested action isn't available.",
    ),
    413: (
        "Request Too Large",
        "The submitted file or request exceeds the allowed size.",
    ),
    429: (
        "Too Many Requests",
        "You've made too many requests. "
        "Please wait a little before trying again.",
    ),
}


# --------------------------------------------------
# Error handler registration
# --------------------------------------------------

def register_error_handlers(app: Flask) -> None:
    """Register application-wide error handlers."""

    @app.errorhandler(HTTPException)
    def handle_http_exception(error: HTTPException):
        status_code = error.code or 500

        title, message = ERROR_MESSAGES.get(
            status_code,
            (
                error.name,
                "Your request could not be completed.",
            ),
        )

        # Preserve existing HTTP headers, such as:
        # Allow on 405 and Retry-After on 429.
        response = error.get_response()

        response.set_data(
            render_template(
                "errors/error.html",
                status_code=status_code,
                title=title,
                message=message,
            ),
        )

        response.content_type = "text/html; charset=utf-8"

        return response

    @app.errorhandler(500)
    def handle_internal_server_error(error):
        return (
            render_template(
                "errors/error.html",
                status_code=500,
                title="Internal Server Error",
                message=(
                    "Something went wrong on our side. "
                    "Please try again later."
                ),
            ),
            500,
        )
