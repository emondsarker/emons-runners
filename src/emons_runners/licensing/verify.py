"""License key verification using RSA signature check.

License key format (base64-encoded JSON):
{
    "licensee": "John Doe",
    "email": "john@example.com",
    "issued_at": "2026-02-20",
    "expires_at": "2027-02-20",  // null = lifetime
    "features": ["all"],
    "signature": "<base64 RSA-SHA256 signature of above fields>"
}
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from emons_runners.licensing.exceptions import (
    LicenseExpiredError,
    LicenseInvalidError,
    LicenseNotFoundError,
)


@dataclass
class LicenseInfo:
    """Decoded license information."""

    licensee: str
    email: str
    issued_at: str
    expires_at: str | None  # None = lifetime
    features: list[str]

    @property
    def is_lifetime(self) -> bool:
        return self.expires_at is None

    @property
    def expiry_date(self) -> date | None:
        if self.expires_at is None:
            return None
        return datetime.strptime(self.expires_at, "%Y-%m-%d").date()

    @property
    def is_expired(self) -> bool:
        exp = self.expiry_date
        if exp is None:
            return False
        return date.today() > exp


class LicenseManager:
    """Verify and manage license keys."""

    def __init__(self, public_key_path: Path | None = None) -> None:
        if public_key_path is None:
            public_key_path = Path(__file__).parent / "public_key.pem"
        self._public_key_path = public_key_path
        self._public_key: rsa.RSAPublicKey | None = None
        self._license: LicenseInfo | None = None

    def _load_public_key(self) -> rsa.RSAPublicKey:
        if self._public_key is not None:
            return self._public_key

        if not self._public_key_path.is_file():
            raise LicenseInvalidError("Public key not found — package may be corrupted")

        pem_data = self._public_key_path.read_bytes()
        key = serialization.load_pem_public_key(pem_data)
        if not isinstance(key, rsa.RSAPublicKey):
            raise LicenseInvalidError("Invalid public key type")
        self._public_key = key
        return self._public_key

    def verify(self, license_key: str) -> LicenseInfo:
        """Verify a base64 license key string. Returns LicenseInfo if valid.

        Raises:
            LicenseInvalidError: If signature is invalid.
            LicenseExpiredError: If license has expired.
        """
        try:
            raw_json = base64.b64decode(license_key)
            data = json.loads(raw_json)
        except (ValueError, json.JSONDecodeError) as exc:
            raise LicenseInvalidError(f"Malformed license key: {exc}") from exc

        signature_b64 = data.pop("signature", None)
        if not signature_b64:
            raise LicenseInvalidError("License key missing signature")

        try:
            signature = base64.b64decode(signature_b64)
        except ValueError as exc:
            raise LicenseInvalidError(f"Invalid signature encoding: {exc}") from exc

        # Reconstruct the signed payload (sorted keys for determinism)
        payload = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()

        public_key = self._load_public_key()
        try:
            public_key.verify(
                signature,
                payload,
                padding.PKCS1v15(),
                hashes.SHA256(),
            )
        except Exception as exc:
            raise LicenseInvalidError(f"Invalid license signature: {exc}") from exc

        info = LicenseInfo(
            licensee=data.get("licensee", ""),
            email=data.get("email", ""),
            issued_at=data.get("issued_at", ""),
            expires_at=data.get("expires_at"),
            features=data.get("features", []),
        )

        if info.is_expired:
            raise LicenseExpiredError(
                f"License expired on {info.expires_at}. Contact support for renewal."
            )

        self._license = info
        return info

    def load_from_file(self, path: Path) -> LicenseInfo:
        """Load and verify a license from a file."""
        if not path.is_file():
            raise LicenseNotFoundError(f"License file not found: {path}")
        key = path.read_text().strip()
        return self.verify(key)

    def is_valid(self) -> bool:
        """Check if a valid license has been loaded."""
        return self._license is not None and not self._license.is_expired

    @property
    def license_info(self) -> LicenseInfo | None:
        return self._license
