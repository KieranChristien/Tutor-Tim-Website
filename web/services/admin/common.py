from web.models.user import User, UserRole


def _validate_admin(actor: User) -> None:
    """Ensure the operation is performed by an administrator."""

    if actor is None or actor.role != UserRole.ADMIN:
        raise PermissionError(
            "Only administrators can perform this operation.",
        )

    if (
            not isinstance(actor.id, int)
            or isinstance(actor.id, bool)
            or actor.id <= 0
    ):
        raise ValueError(
            "A persisted administrator account is required.",
        )
