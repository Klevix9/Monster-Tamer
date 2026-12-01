from app.security import hash_password, verify_password


def test_hash_is_salted_and_verifies():
    a, b = hash_password("Pikachu@12"), hash_password("Pikachu@12")
    assert a != b
    assert verify_password("Pikachu@12", a) and verify_password("Pikachu@12", b)
    assert not verify_password("pikachu@12", a)


def test_verify_rejects_malformed_hashes():
    for stored in ("", "plaintext", "md5$1$2$3$aa$bb", "scrypt$x$8$1$zz$zz"):
        assert verify_password("anything", stored) is False
