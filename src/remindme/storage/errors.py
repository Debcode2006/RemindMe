"""Storage errors. The app turns these into clear messages; none of them lose user data."""

from pathlib import Path


class DatabaseError(Exception):
    """Base class for storage problems."""


class DatabaseUnavailable(DatabaseError):  # noqa: N818
    """The database file exists but cannot be opened right now (locked, or access problem)."""


class DatabaseCorrupt(DatabaseError):  # noqa: N818
    """The database is damaged and no healthy backup exists. The file is left untouched."""

    def __init__(self, path: Path):
        super().__init__(f"The database at {path} is damaged and no usable backup was found.")
        self.path = path


class DatabaseTooNew(DatabaseError):  # noqa: N818
    """The database was written by a newer version of the app."""

    def __init__(self, found: int, supported: int):
        super().__init__(
            f"The database is schema version {found}; this version supports up to {supported}."
        )
        self.found = found
        self.supported = supported
