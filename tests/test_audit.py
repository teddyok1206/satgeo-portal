"""Keep research images out of the public repository."""

from scripts import audit


def test_only_reviewed_screenshots_pass() -> None:
    for path in audit.IMAGES:
        blob = (audit.ROOT / path).read_bytes()
        assert audit.allowed(path) and audit.inspect(blob, path)
        assert not audit.inspect(blob + b"x", path)
        assert not audit.inspect(blob)
    assert not audit.allowed("docs/images/result.png")
    assert not audit.allowed("docs/result.png")
