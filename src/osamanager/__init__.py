def __getattr__(name: str) -> object:
    """Load package-level conveniences only when requested."""

    if name == "create_app":
        from osamanager.main import create_app  # noqa: PLC0415

        return create_app
    message = f"module {__name__!r} has no attribute {name!r}"
    raise AttributeError(message)


__all__ = ["create_app"]
