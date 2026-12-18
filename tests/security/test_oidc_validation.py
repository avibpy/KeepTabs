"""Exercise actual Authlib/JOSE verification with real cryptographic signatures."""

import time

import pytest
from joserfc import jwt
from joserfc.jwk import KeySet, RSAKey

from keeptabs.auth.oidc import OIDC, AuthenticationFailed
from keeptabs.config import Settings


@pytest.fixture(scope="module")
def signing_key() -> RSAKey:
    return RSAKey.generate_key(2048)


def claims(settings: Settings) -> dict[str, object]:
    now = int(time.time())
    return {
        "iss": settings.oidc_issuer,
        "sub": "obviously-fake-test-subject",
        "aud": settings.oidc_client_id,
        "iat": now,
        "auth_time": now,
        "exp": now + 300,
        "nonce": "obviously-fake-nonce",
    }


def test_valid_signed_oidc_token(settings: Settings, signing_key: RSAKey) -> None:
    encoded = jwt.encode({"alg": "RS256"}, claims(settings), signing_key)
    keys = KeySet([RSAKey.import_key(signing_key.as_dict(private=False))])
    assert (
        OIDC(settings).validate_token(encoded, keys, "obviously-fake-nonce")
        == "obviously-fake-test-subject"
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("iss", "https://invalid.example/issuer"),
        ("aud", "wrong-audience"),
        ("azp", "wrong-client"),
        ("nonce", "wrong-nonce"),
        ("exp", 1),
        ("iat", 9999999999),
        ("sub", ""),
        ("sub", None),
        ("aud", ["wrong-audience", "another-audience"]),
    ],
)
def test_invalid_claims_deny(
    settings: Settings, signing_key: RSAKey, field: str, value: object
) -> None:
    data = {**claims(settings), field: value}
    encoded = jwt.encode({"alg": "RS256"}, data, signing_key)
    keys = KeySet([RSAKey.import_key(signing_key.as_dict(private=False))])
    with pytest.raises(AuthenticationFailed):
        OIDC(settings).validate_token(encoded, keys, "obviously-fake-nonce")


def test_wrong_signature_denies(settings: Settings, signing_key: RSAKey) -> None:
    encoded = jwt.encode({"alg": "RS256"}, claims(settings), signing_key)
    other = RSAKey.generate_key(2048)
    with pytest.raises(AuthenticationFailed):
        OIDC(settings).validate_token(encoded, KeySet([other]), "obviously-fake-nonce")


@pytest.mark.parametrize("encoded", ["not-a-jwt", "a.b.c", "", "a" * 20000])
def test_malformed_tokens_deny(settings: Settings, signing_key: RSAKey, encoded: str) -> None:
    with pytest.raises(AuthenticationFailed):
        OIDC(settings).validate_token(encoded, KeySet([signing_key]), "obviously-fake-nonce")


def test_non_allowlisted_algorithm_denies(settings: Settings) -> None:
    from joserfc.jwk import ECKey

    key = ECKey.generate_key("P-256")
    encoded = jwt.encode({"alg": "ES256"}, claims(settings), key)
    with pytest.raises(AuthenticationFailed):
        OIDC(settings).validate_token(encoded, KeySet([key]), "obviously-fake-nonce")
