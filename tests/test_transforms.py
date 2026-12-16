import pytest

from httpbin_gateway.transforms import mark_so


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("so", "#so#"),
        ("So, so. SO!", "#So#, #so#. #SO#!"),
        ("also sober soso", "also sober soso"),
        ("so-so", "#so#-#so#"),
        ("<p>so</p>", "<p>#so#</p>"),
        ('<div class="so" data-x=so>so</div>', '<div class="so" data-x=so>#so#</div>'),
        ("", ""),
    ],
)
def test_mark_so(source: str, expected: str) -> None:
    assert mark_so(source) == expected
