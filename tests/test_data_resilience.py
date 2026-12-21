"""Regression checks for bounded, confidential artifact previews."""

import io
import time
from pathlib import Path

import pytest
from PIL import Image

from app import artifacts, safe


def test_dense_numeric_text_does_not_block_the_reader() -> None:
    """A long dotted field without an email must not retry from every digit."""
    text = "0." * 16000
    before = time.process_time()
    assert safe.redact(text) == text
    # Use CPU time and a conservative budget, independent of other running jobs.
    assert time.process_time() - before < 0.5


@pytest.mark.parametrize(
    "value",
    [
        "Example.User+test@example.invalid",
        "연구 자료 [user-name@example.invalid]",
        "github_pat_" + "x" * 24,
        "xoxb-" + "y" * 24,
    ],
)
def test_private_values_stay_out_of_displays(value: str) -> None:
    assert safe.redact(value) == "[비공개]"
    assert safe.clean({"notes": value}) == {"notes": "[비공개]"}


@pytest.mark.parametrize("prefix", ["\n", " \t\r\n", ",,\n", "\ufeff\n\n"])
def test_csv_leading_blank_records_do_not_disable_column_masking(
    tmp_path: Path, prefix: str
) -> None:
    """Use the first populated header, even when a producer emits blank lines."""
    root = tmp_path.resolve()
    data = prefix + "time,client_id,value\n1,hidden-one,2.4\n2,hidden-two,2.5\n"
    (root / "values.csv").write_text(data, encoding="utf-8")
    result = artifacts.preview(root, artifacts.describe(root, "values.csv"))
    assert isinstance(result, dict)
    assert result["rows"] == [
        ["time", "[비공개]", "value"],
        ["1", "[비공개]", "2.4"],
        ["2", "[비공개]", "2.5"],
    ]
    assert not result["truncated"]


@pytest.mark.parametrize("mode", ["LA", "P", "RGBA"])
def test_png_preview_keeps_observation_mask(tmp_path: Path, mode: str) -> None:
    """No-data and partially transparent pixels must retain their original alpha."""
    root = tmp_path.resolve()
    source = Image.new(mode, (3, 1))
    if mode == "P":
        source.putpalette([255, 0, 0, 0, 255, 0, 0, 0, 255])
        source.putdata([0, 1, 2])
        source.info["transparency"] = bytes([0, 127, 255])
    else:
        alpha = Image.frombytes("L", (3, 1), bytes([0, 127, 255]))
        source.putalpha(alpha)
    source.save(root / "mask.png")
    result = artifacts.preview(root, artifacts.describe(root, "mask.png"))
    assert isinstance(result, tuple) and result[1] == "image/png"
    with Image.open(io.BytesIO(result[0])) as rendered:
        assert rendered.convert("RGBA").tobytes() == source.convert("RGBA").tobytes()
