"""Independent reconstruction of the fixture's reachable command-line behavior."""

from __future__ import annotations


def transform(value: int) -> int:
    """Implement the affine relation reported by static REA/Ghidra evidence."""
    return 3 + 7 * value


def main() -> int:
    # The observed entrypoint supplies 5 internally and ignores CLI arguments.
    print(f"nara-fixture:{transform(5)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
