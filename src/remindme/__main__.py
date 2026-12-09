"""Command-line entry point."""

import sys

from remindme import __version__


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if "--version" in args:
        print(f"RemindMe {__version__}")
        return 0

    from remindme.app import main as run_app  # lazy: keeps --version fast and Qt-free

    return run_app(args)


if __name__ == "__main__":
    sys.exit(main())
