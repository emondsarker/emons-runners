#!/usr/bin/env python3
"""Generate signed license keys for customers.

NOT shipped with the product — run locally to create keys.

Usage:
    python scripts/generate_license.py --name "John Doe" --email "john@co.com"
    python scripts/generate_license.py --name "Jane" --email "jane@co.com" --expires 2027-02-20
    python scripts/generate_license.py --generate-keys  # one-time RSA key generation
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
from datetime import date, datetime
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa


KEYS_DIR = Path(__file__).parent.parent / "keys"
PRIVATE_KEY_PATH = KEYS_DIR / "private.pem"
PUBLIC_KEY_PATH = KEYS_DIR / "public.pem"
EMBEDDED_PUBLIC_KEY = (
    Path(__file__).parent.parent / "src" / "emons_runners" / "licensing" / "public_key.pem"
)


def generate_keys() -> None:
    """Generate RSA key pair for license signing."""
    KEYS_DIR.mkdir(parents=True, exist_ok=True)

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    # Save private key
    PRIVATE_KEY_PATH.write_bytes(
        private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    print(f"Private key saved: {PRIVATE_KEY_PATH}")

    # Save public key
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    PUBLIC_KEY_PATH.write_bytes(public_pem)
    print(f"Public key saved: {PUBLIC_KEY_PATH}")

    # Copy to embedded location
    EMBEDDED_PUBLIC_KEY.parent.mkdir(parents=True, exist_ok=True)
    EMBEDDED_PUBLIC_KEY.write_bytes(public_pem)
    print(f"Embedded public key: {EMBEDDED_PUBLIC_KEY}")

    print("\nDone! Keep keys/private.pem SECRET. Never ship it.")


def generate_license(
    name: str,
    email: str,
    expires: str | None = None,
    features: list[str] | None = None,
) -> str:
    """Generate a signed license key string."""
    if not PRIVATE_KEY_PATH.is_file():
        print("ERROR: Private key not found. Run with --generate-keys first.", file=sys.stderr)
        sys.exit(1)

    private_key = serialization.load_pem_private_key(
        PRIVATE_KEY_PATH.read_bytes(),
        password=None,
    )

    payload = {
        "licensee": name,
        "email": email,
        "issued_at": date.today().isoformat(),
        "expires_at": expires,
        "features": features or ["all"],
    }

    # Sign the payload
    payload_bytes = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    signature = private_key.sign(  # type: ignore[union-attr]
        payload_bytes,
        padding.PKCS1v15(),
        hashes.SHA256(),
    )

    # Add signature to payload and encode
    payload["signature"] = base64.b64encode(signature).decode()
    license_key = base64.b64encode(json.dumps(payload).encode()).decode()

    return license_key


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Emon's Runners license keys")
    parser.add_argument("--generate-keys", action="store_true", help="Generate RSA key pair (one-time)")
    parser.add_argument("--name", help="Licensee name")
    parser.add_argument("--email", help="Licensee email")
    parser.add_argument("--expires", help="Expiry date (YYYY-MM-DD), omit for lifetime")
    parser.add_argument("--features", nargs="*", default=["all"], help="Licensed features")

    args = parser.parse_args()

    if args.generate_keys:
        generate_keys()
        return

    if not args.name or not args.email:
        parser.error("--name and --email are required")

    if args.expires:
        try:
            datetime.strptime(args.expires, "%Y-%m-%d")
        except ValueError:
            parser.error("--expires must be in YYYY-MM-DD format")

    license_key = generate_license(args.name, args.email, args.expires, args.features)

    print(f"\nLicense generated for: {args.name} <{args.email}>")
    if args.expires:
        print(f"Expires: {args.expires}")
    else:
        print("Expires: LIFETIME")
    print(f"\nLicense key:\n{license_key}")
    print(f"\nCustomer runs: runner activate {license_key}")


if __name__ == "__main__":
    main()
