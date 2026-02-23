"""License-related exceptions."""


class LicenseError(Exception):
    """Base license error."""


class LicenseInvalidError(LicenseError):
    """License signature is invalid or tampered."""


class LicenseExpiredError(LicenseError):
    """License has expired."""


class LicenseNotFoundError(LicenseError):
    """No license file found."""
