"""Safe errors raised by downstream service clients."""


class CatalogUnavailable(Exception):
    """Catalog Service could not answer a read request safely."""

    def __init__(self, message: str = "The catalog service is unavailable.") -> None:
        super().__init__(message)


class CatalogRejected(CatalogUnavailable):
    """Catalog rejected a request; retrying through AI would hide the error."""

    def __init__(self) -> None:
        super().__init__("The catalog rejected the search request.")


class CatalogInvalidResponse(CatalogUnavailable):
    """Catalog returned malformed or schema-invalid data."""

    def __init__(self) -> None:
        super().__init__("The catalog returned an invalid response.")
