"""The parser entry points take file CONTENT, and should say so when given a path.

``parse_ppj_devices(data)`` wants bytes.  Handed a path string -- the natural
mistake, since every documented invocation passes a filename on the command
line -- it reached ``data[8:12].hex()`` in its own error path and died with
``AttributeError: 'str' object has no attribute 'hex'``.  The traceback points
at the magic-number check, which is not where the mistake is, and says nothing
about what the function actually wanted.

These tests pin a clear refusal instead, and pin that the real validation still
happens for real bytes: a TypeError for the wrong kind of argument must not
start swallowing the ValueError that tells you a genuine file is not a PPJ.
"""
from __future__ import annotations

import pytest

import parse_landmark as P


_GOOD_PPJ = b'\x00' * 8 + P.PPJ_MAGIC + b'\x00' * 64
# The PPD header carries its device-type count at 0xe5, so the buffer has to
# reach past it; zeros there mean "no device types", which is what we want.
_GOOD_PPD = P.PPD_MAGIC + b'\x00' * 512


class TestAPathIsNotFileContent:
    """The failure that prompted this: a filename where bytes belong."""

    def test_devices_rejects_a_path_string(self) -> None:
        with pytest.raises(TypeError) as err:
            P.parse_ppj_devices('Landmark/Projects/example/example.ppj')
        assert 'bytes' in str(err.value)

    def test_the_refusal_says_what_to_pass_instead(self) -> None:
        with pytest.raises(TypeError) as err:
            P.parse_ppj_devices('example.ppj')
        message = str(err.value)
        assert 'str' in message, 'the message should name what was given'
        assert 'read_bytes' in message or 'content' in message, (
            'the message should point at the fix, not just the type'
        )

    def test_macros_rejects_a_path_string(self) -> None:
        with pytest.raises(TypeError):
            P.parse_ppj_macros('example.ppj')

    def test_ppd_rejects_a_path_string(self) -> None:
        with pytest.raises(TypeError):
            P.parse_ppd_device_types('example.ppd')

    @pytest.mark.parametrize('bad', [None, 42, ['bytes'], {'data': 1}])
    def test_other_wrong_types_are_refused_too(self, bad) -> None:
        with pytest.raises(TypeError):
            P.parse_ppj_devices(bad)


class TestRealBytesStillGetRealValidation:
    """A TypeError must not replace the checks that matter for actual files."""

    def test_wrong_magic_is_still_a_valueerror(self) -> None:
        with pytest.raises(ValueError) as err:
            P.parse_ppj_devices(b'\x00' * 8 + b'NOPE' + b'\x00' * 64)
        assert 'magic' in str(err.value).lower()

    def test_the_magic_error_still_reports_the_bytes_it_saw(self) -> None:
        with pytest.raises(ValueError) as err:
            P.parse_ppj_devices(b'\x00' * 8 + b'\xde\xad\xbe\xef' + b'\x00' * 64)
        assert 'deadbeef' in str(err.value).lower()

    def test_a_short_buffer_is_a_valueerror_not_an_indexerror(self) -> None:
        with pytest.raises(ValueError):
            P.parse_ppj_devices(b'\x00\x01\x02')

    def test_valid_magic_is_accepted(self) -> None:
        assert P.parse_ppj_devices(_GOOD_PPJ) == []

    def test_a_bytearray_is_acceptable_content(self) -> None:
        """bytearray and memoryview are bytes-like; only str is the mistake."""
        assert P.parse_ppj_devices(bytearray(_GOOD_PPJ)) == []

    def test_ppd_accepts_valid_bytes(self) -> None:
        assert isinstance(P.parse_ppd_device_types(_GOOD_PPD), list)
