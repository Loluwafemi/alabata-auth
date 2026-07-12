### app/tests/test_otp_service.py
from app.services.otp_service import generate_otp, hash_otp, verify_otp


def test_generate_otp_default_length_and_digits_only():
    code = generate_otp()
    assert len(code) == 6
    assert code.isdigit()


def test_generate_otp_custom_length():
    code = generate_otp(length=4)
    assert len(code) == 4
    assert code.isdigit()


def test_hash_otp_is_deterministic_for_same_inputs():
    h1 = hash_otp("sess_abc", "123456")
    h2 = hash_otp("sess_abc", "123456")
    assert h1 == h2


def test_hash_otp_differs_across_sessions_for_same_code():
    h1 = hash_otp("sess_abc", "123456")
    h2 = hash_otp("sess_xyz", "123456")
    assert h1 != h2


def test_verify_otp_true_for_correct_code():
    session_id = "sess_abc"
    code = "123456"
    stored_hash = hash_otp(session_id, code)
    assert verify_otp(session_id, code, stored_hash) is True


def test_verify_otp_false_for_wrong_code():
    session_id = "sess_abc"
    stored_hash = hash_otp(session_id, "123456")
    assert verify_otp(session_id, "654321", stored_hash) is False


def test_verify_otp_false_for_wrong_session_id():
    stored_hash = hash_otp("sess_abc", "123456")
    assert verify_otp("sess_other", "123456", stored_hash) is False