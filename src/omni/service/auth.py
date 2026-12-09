"""Bearer tokens for the service: hashed at rest, compared in constant time.

A token is never stored in the clear. What is kept is its SHA-256, and a
presented token is hashed and compared with :func:`hmac.compare_digest`, so a
leaked file of digests does not hand over working tokens. Each token carries
the scopes it may use, because a service that only asks "is this a token"
cannot tell a reader from a writer.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass, field

#: Scopes a token can hold.
SCOPES = frozenset({"read", "write"})


class AuthError(Exception):
    """A request the service refuses before it does any work."""

    def __init__(self, reason: str, *, status: int = 401) -> None:
        """Carry the HTTP status the refusal maps to."""
        super().__init__(reason)
        self.reason = reason
        self.status = status


def hash_token(plaintext: str) -> str:
    """The digest a token is stored and compared by."""
    return hashlib.sha256(plaintext.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Token:
    """One issued token: a name for the audit line, its digest, and its scopes."""

    name: str
    digest: str
    scopes: frozenset[str] = field(default_factory=lambda: frozenset({"read"}))

    def __post_init__(self) -> None:
        """Refuse a token with an unknown scope or no name."""
        unknown = set(self.scopes) - SCOPES
        if unknown:
            raise AuthError(f"unknown scopes: {sorted(unknown)}", status=500)
        if not self.name.strip():
            raise AuthError("a token needs a name for the audit line", status=500)


def issue(name: str, scopes: frozenset[str] = frozenset({"read"})) -> tuple[str, Token]:
    """Mint a token: hand the caller the plaintext once, keep only the digest."""
    plaintext = secrets.token_urlsafe(32)
    return plaintext, Token(name=name, digest=hash_token(plaintext), scopes=scopes)


class TokenStore:
    """The tokens this service accepts, by digest."""

    def __init__(self, tokens: tuple[Token, ...] = ()) -> None:
        """Hold the tokens, refusing two with the same digest."""
        self._by_digest: dict[str, Token] = {}
        for token in tokens:
            self.add(token)

    def add(self, token: Token) -> None:
        """Accept one more token."""
        if token.digest in self._by_digest:
            raise AuthError(f"two tokens share the digest of {token.name!r}", status=500)
        self._by_digest[token.digest] = token

    def __len__(self) -> int:
        """How many tokens are accepted."""
        return len(self._by_digest)

    def authenticate(self, header: str | None) -> Token:
        """The token behind an ``Authorization`` header, or a refusal."""
        if not header:
            raise AuthError("missing Authorization header")
        scheme, _, presented = header.partition(" ")
        if scheme.lower() != "bearer" or not presented.strip():
            raise AuthError("Authorization must be 'Bearer <token>'")
        digest = hash_token(presented.strip())
        found: Token | None = None
        for known_digest, token in self._by_digest.items():
            if hmac.compare_digest(known_digest, digest):
                found = token
        if found is None:
            raise AuthError("unknown token")
        return found

    def require(self, header: str | None, scope: str) -> Token:
        """The token behind the header, when it holds ``scope``."""
        token = self.authenticate(header)
        if scope not in token.scopes:
            raise AuthError(f"token {token.name!r} may not {scope}", status=403)
        return token
