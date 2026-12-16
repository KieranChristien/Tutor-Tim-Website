from flask import has_request_context, request

from web import db

from web.models.audit_log import AuditActorType, AuditLog
from web.models.user import User


def _validate_text(
    value: str,
    field_name: str,
    max_length: int,
) -> str:
    """Validate and normalise a required audit text field."""

    if not isinstance(value, str):
        raise ValueError(
            f"{field_name} must be a string.",
        )

    value = value.strip()

    if not value:
        raise ValueError(
            f"A valid {field_name} is required.",
        )

    if len(value) > max_length:
        raise ValueError(
            f"{field_name} is too long.",
        )

    return value


def _record_audit_event(
    *,
    actor_type: AuditActorType,
    actor_user_id: int | None,
    action: str,
    entity_type: str,
    entity_id: int | str,
    old_values: dict | None = None,
    new_values: dict | None = None,
    metadata: dict | None = None,
) -> AuditLog:
    """
    Construct and add an audit event.

    The caller owns the transaction.

    This function never flushes or commits the session.
    """

    action = _validate_text(
        action,
        "action",
        100,
    )

    entity_type = _validate_text(
        entity_type,
        "entity_type",
        100,
    )

    # Numeric database IDs must be positive integers.
    # String IDs may also be used for fingerprints or
    # other non-numeric entity identifiers.
    if isinstance(entity_id, bool) or not isinstance(
            entity_id,
            (int, str),
    ):
        raise ValueError(
            "entity_id must be an integer or string.",
        )

    if isinstance(entity_id, int) and entity_id <= 0:
        raise ValueError(
            "Numeric entity IDs must be positive.",
        )

    entity_id = _validate_text(
        str(entity_id),
        "entity_id",
        64,
    )

    # Ensure actor identity follows the database constraint.
    if actor_type == AuditActorType.USER:

        if (
                not isinstance(actor_user_id, int)
                or isinstance(actor_user_id, bool)
                or actor_user_id <= 0
        ):
            raise ValueError(
                "User audit events require a persisted actor.",
            )

    elif actor_user_id is not None:

        raise ValueError(
            "Non-user audit events cannot have a user actor ID.",
        )

    # JSON audit values must be dictionaries.
    for name, value in (
            ("old_values", old_values),
            ("new_values", new_values),
            ("metadata", metadata),
    ):

        if value is not None and not isinstance(value, dict):
            raise ValueError(
                f"{name} must be a dictionary.",
            )

    ip_address = None
    user_agent = None

    if has_request_context():

        ip_address = request.remote_addr

        user_agent = (
            request.user_agent.string[:500]
            if request.user_agent.string
            else None
        )

    event = AuditLog(
        actor_user_id=actor_user_id,
        actor_type=actor_type,

        action=action,
        entity_type=entity_type,
        entity_id=entity_id,

        old_values=old_values,
        new_values=new_values,
        metadata_=metadata,

        ip_address=ip_address,
        user_agent=user_agent,
    )

    db.session.add(event)

    return event


# ==================================================
# SYSTEM
# ==================================================

def record_system_audit_event(
    *,
    action: str,
    entity_type: str,
    entity_id: int | str,
    old_values: dict | None = None,
    new_values: dict | None = None,
    metadata: dict | None = None,
) -> AuditLog:
    """Record an action initiated by the application."""

    return _record_audit_event(
        actor_type=AuditActorType.SYSTEM,
        actor_user_id=None,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        old_values=old_values,
        new_values=new_values,
        metadata=metadata,
    )


# ==================================================
# UNAUTHENTICATED
# ==================================================

def record_unauthenticated_audit_event(
    *,
    action: str,
    entity_type: str,
    entity_id: int | str,
    old_values: dict | None = None,
    new_values: dict | None = None,
    metadata: dict | None = None,
) -> AuditLog:
    """Record an action without an authenticated user session."""

    return _record_audit_event(
        actor_type=AuditActorType.UNAUTHENTICATED,
        actor_user_id=None,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        old_values=old_values,
        new_values=new_values,
        metadata=metadata,
    )


# ==================================================
# AUTHENTICATED USER
# ==================================================

def record_user_audit_event(
    *,
    actor: User,
    action: str,
    entity_type: str,
    entity_id: int | str,
    old_values: dict | None = None,
    new_values: dict | None = None,
    metadata: dict | None = None,
) -> AuditLog:
    """Record an action performed by an identifiable user."""

    if actor is None:
        raise ValueError(
            "A persisted audit actor is required.",
        )

    actor_id = actor.id

    if (
            not isinstance(actor_id, int)
            or isinstance(actor_id, bool)
            or actor_id <= 0
    ):
        raise ValueError(
            "The audit actor must have a persisted user ID.",
        )

    return _record_audit_event(
        actor_type=AuditActorType.USER,
        actor_user_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        old_values=old_values,
        new_values=new_values,
        metadata=metadata,
    )
