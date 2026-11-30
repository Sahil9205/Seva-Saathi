from app.security.redaction import safe_log_fields


def test_password_field_is_redacted() -> None:
    redacted = safe_log_fields({"password": "hunter2", "note": "id 9999-9999-9999"})
    assert redacted["password"] == "[redacted]"
    assert "9999" not in redacted["note"]
