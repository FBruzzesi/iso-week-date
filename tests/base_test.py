from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, Literal
from zoneinfo import ZoneInfo

import pytest

from iso_week_date import IsoWeek, IsoWeekDate
from iso_week_date._base import BaseIsoWeek

if TYPE_CHECKING:
    from datetime import tzinfo
    from typing import TypeVar

    T = TypeVar("T", IsoWeek, IsoWeekDate)


class CustomIsoWeek(IsoWeek):
    """Custom IsoWeek class with offset of 1 day"""

    offset_ = timedelta(days=1)


class CustomIsoWeekDate(IsoWeekDate):
    """Custom IsoWeekDate class with offset of 1 day"""

    offset_ = timedelta(days=1)


isoweek = IsoWeek("2023-W01")
customisoweek = CustomIsoWeek("2023-W01")
isoweekdate = IsoWeekDate("2023-W01-1")
customisoweekdate = CustomIsoWeekDate("2023-W01-1")


def test_abstract_class() -> None:
    with pytest.raises(TypeError, match="Can't instantiate abstract class BaseIsoWeek"):
        BaseIsoWeek()  # type: ignore[abstract,call-arg]


def test_subclass_missing_cls_attributes() -> None:
    msg = re.escape("The following class attributes are missing: ['_format', '_date_format']")
    with pytest.raises(ValueError, match=msg):

        class TestSubclass(BaseIsoWeek):  # pyright: ignore[reportUnusedClass]
            _pattern = "foo"  # type: ignore[assignment]


@pytest.mark.parametrize(
    ("klass", "value"),
    [
        (IsoWeek, "2023-W01"),
        (IsoWeek, "2000-W01"),
        (IsoWeekDate, "2023-W01-1"),
        (IsoWeekDate, "2000-W01-1"),
        # TODO(FBruzzesi): Use Hypothesis to check more cases?
    ],
)
def test_validate_valid(klass: type[T], value: str) -> None:
    """Test validate method"""
    obj = klass(value)
    assert isinstance(obj, klass)


@pytest.mark.parametrize(
    ("klass", "value"),
    [
        (IsoWeek, "abcd-xyz"),
        (IsoWeek, "0000-W01"),
        (IsoWeek, "2023-W00"),
        (IsoWeek, "2023-W53"),
        (IsoWeek, "2023-W54"),
        (IsoWeekDate, "abcd-xyz-1"),
        (IsoWeekDate, "0000-W01-1"),
        (IsoWeekDate, "2023-W00-1"),
        (IsoWeekDate, "2023-W54-1"),
        (IsoWeekDate, "2023-W01-0"),
        (IsoWeekDate, "2023-W01-8"),
    ],
)
def test_validate_invalid(klass: type[T], value: str) -> None:
    """Test validate method"""
    with pytest.raises(ValueError, match=r"(Invalid isoweek date format|Invalid week number)"):
        klass(value)


@pytest.mark.parametrize(
    ("klass", "value"),
    [
        # `$` in a Python regex also matches immediately before a trailing newline, so a `match`
        # based validator accepts these and lets a malformed value reach `value_`, where it breaks
        # `to_compact()` / `to_date()` much later. See `iso_week_date._utils.match_isoweek`.
        (IsoWeek, "2023-W01\n"),
        (IsoWeekDate, "2023-W01-1\n"),
        (IsoWeek, "2023-W01\r\n"),
        (IsoWeek, "2023-W01 "),
        (IsoWeek, " 2023-W01"),
        (IsoWeek, "2023-W01\t"),
        (IsoWeek, "2023-W01\ntrailing"),
        (IsoWeekDate, "2023-W01-1 "),
    ],
)
def test_validate_rejects_surrounding_whitespace(klass: type[T], value: str) -> None:
    """Values that are well-formed apart from surrounding whitespace must be rejected."""
    with pytest.raises(ValueError, match="Invalid isoweek date format"):
        klass(value)


@pytest.mark.parametrize(
    ("klass", "value"),
    [
        (IsoWeek, "2024-W1\uff12"),
        (IsoWeekDate, "202\u0664-W12-1"),
    ],
)
def test_validate_rejects_non_ascii_digits(klass: type[T], value: str) -> None:
    """Mixed digit sets break the chronological ordering of week strings."""
    with pytest.raises(ValueError, match="Invalid isoweek date format"):
        klass(value)
    with pytest.raises(ValueError, match="Invalid isoweek date format"):
        klass.from_compact(value.replace("-", ""))


@pytest.mark.parametrize(
    ("klass", "_date", "expected"),
    [
        (IsoWeek, date(1, 1, 1), "0001-W01"),
        (IsoWeek, date(1, 1, 7), "0001-W01"),
        (IsoWeek, date(9, 3, 2), "0009-W10"),
        (IsoWeek, date(99, 3, 2), "0099-W10"),
        (IsoWeek, date(999, 6, 1), "0999-W22"),
        (IsoWeek, date(1000, 1, 3), "1000-W01"),
        (IsoWeekDate, date(1, 1, 1), "0001-W01-1"),
        (IsoWeekDate, date(1, 1, 7), "0001-W01-7"),
        (IsoWeekDate, date(999, 6, 1), "0999-W22-6"),
    ],
)
def test_from_date_zero_pads_the_iso_year(klass: type[T], _date: date, expected: str) -> None:
    """The ISO year must be zero-padded to four digits for years below 1000.

    `strftime("%G")` cannot be trusted for this: on glibc with Python < 3.14 it renders
    `date(1, 1, 1)` as `"1-W01"`. Because `from_date` builds the instance through `cls.__new__` and
    skips `_validate`, such a value used to be stored unchecked and only broke later in `year` or
    `to_compact()`. `_format_isocalendar` pads explicitly instead.
    """
    from_date = klass.from_date(_date)
    from_datetime = klass.from_datetime(datetime(_date.year, _date.month, _date.day))

    assert from_date.value_ == expected
    assert from_datetime.value_ == expected
    # The invariant that actually matters: whatever `from_date` produces must be a value the
    # class itself would accept.
    assert klass._pattern.fullmatch(from_date.value_) is not None
    assert klass(from_date.value_) == from_date


@pytest.mark.parametrize("value", ["2023-W01", "0001-W01", "2020-W53", "9999-W52"])
def test_isoweek_round_trip(value: str) -> None:
    """Round-trip invariants: every `to_*` output must be accepted by its `from_*` counterpart."""
    obj = IsoWeek(value)

    assert IsoWeek(obj.to_string()) == obj
    assert IsoWeek.from_string(obj.to_string()) == obj
    assert IsoWeek.from_compact(obj.to_compact()) == obj
    assert IsoWeek.from_values(*obj.to_values()) == obj
    assert IsoWeek.from_date(obj.to_date()) == obj
    assert IsoWeek.from_datetime(obj.to_datetime()) == obj


@pytest.mark.parametrize("value", ["2023-W01-1", "0001-W01-7", "2020-W53-4", "9999-W52-5"])
def test_isoweekdate_round_trip(value: str) -> None:
    """Round-trip invariants: every `to_*` output must be accepted by its `from_*` counterpart."""
    obj = IsoWeekDate(value)

    assert IsoWeekDate(obj.to_string()) == obj
    assert IsoWeekDate.from_string(obj.to_string()) == obj
    assert IsoWeekDate.from_compact(obj.to_compact()) == obj
    assert IsoWeekDate.from_values(*obj.to_values()) == obj
    assert IsoWeekDate.from_date(obj.to_date()) == obj
    assert IsoWeekDate.from_datetime(obj.to_datetime()) == obj


@pytest.mark.parametrize(("value", "n"), [("2023-W01", 1), ("2023-W01", 5), ("2020-W53", 52)])
def test_isoweek_arithmetic_round_trip(value: str, n: int) -> None:
    """`(obj + n) - n == obj` and `(obj + n) - obj == n`."""
    obj = IsoWeek(value)

    assert (obj + n) - n == obj
    assert (obj + n) - obj == n
    assert (obj - n) + n == obj


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (IsoWeek("2023-W01"), IsoWeek("2023-W02")),
        (IsoWeekDate("2023-W01-1"), IsoWeekDate("2023-W01-2")),
    ],
)
def test_next(value: T, expected: T) -> None:
    """Test __next__ method"""
    assert next(value) == expected


def test_str_repr() -> None:
    assert isoweek.__repr__() == f"IsoWeek({isoweek.value_}) with offset {isoweek.offset_}"
    assert str(isoweek) == isoweek.value_

    assert isoweekdate.__repr__() == f"IsoWeekDate({isoweekdate.value_}) with offset {isoweekdate.offset_}"
    assert str(isoweekdate) == isoweekdate.value_


@pytest.mark.parametrize("start", ("2023-W01",))
@pytest.mark.parametrize("n_weeks_out", (52,))
@pytest.mark.parametrize("step", (1, 2, 3))
@pytest.mark.parametrize("inclusive", ("both", "left", "right", "neither"))
@pytest.mark.parametrize("as_str", (True, False))
def test_range_valid(
    start: str,
    n_weeks_out: int,
    step: int,
    inclusive: Literal["both", "left", "right", "neither"],
    as_str: bool,
) -> None:
    """Tests range method of IsoWeek class"""
    _start = IsoWeek(start)
    _end = _start + n_weeks_out

    _range = tuple(IsoWeek.range(_start, _end, step=step, inclusive=inclusive, as_str=as_str))
    assert all(isinstance(w, str if as_str else IsoWeek) for w in _range)

    # Asserted against the values themselves rather than a length formula: the grid is anchored at
    # `start` and `inclusive` only removes the two endpoints from it. A count alone accepted the
    # earlier off-by-one, where a start-exclusive call shifted the whole grid and so dropped `end`
    # too. `end` is on the grid only when the span divides by `step`, and there is nothing for
    # `inclusive` to drop when it is not.
    grid = [_start + i for i in range(0, n_weeks_out + 1, step)]
    expected = [
        week
        for week in grid
        if not (week == _start and inclusive in {"right", "neither"})
        and not (week == _end and inclusive in {"left", "neither"})
    ]

    assert list(_range) == ([str(week) for week in expected] if as_str else expected)


@pytest.mark.parametrize(
    ("end", "inclusive", "expected"),
    [
        # `end` is on the grid, so `inclusive` has both endpoints to keep or drop.
        ("2025-W05", "both", ("2025-W01", "2025-W03", "2025-W05")),
        ("2025-W05", "left", ("2025-W01", "2025-W03")),
        ("2025-W05", "right", ("2025-W03", "2025-W05")),
        ("2025-W05", "neither", ("2025-W03",)),
        # `end` is off the grid, so it is never generated and there is no `end` to drop.
        ("2025-W06", "both", ("2025-W01", "2025-W03", "2025-W05")),
        ("2025-W06", "left", ("2025-W01", "2025-W03", "2025-W05")),
        ("2025-W06", "right", ("2025-W03", "2025-W05")),
        ("2025-W06", "neither", ("2025-W03", "2025-W05")),
    ],
)
def test_range_keeps_the_endpoint_that_inclusive_names(
    end: str,
    inclusive: Literal["both", "left", "right", "neither"],
    expected: tuple[str, ...],
) -> None:
    """A stepped range must still honour the endpoints, `end` included.

    Every start-exclusive call used to shift the grid by one week instead of dropping `start` from
    it, so `inclusive="right"` returned `('2025-W02', '2025-W04')`: neither endpoint, and values that
    are not `start + k * step` at all.
    """
    assert tuple(IsoWeek.range("2025-W01", end, step=2, inclusive=inclusive)) == expected


def test_compact_pattern_derives_from_the_dashed_pattern() -> None:
    """`_compact_pattern` is what `from_compact` matches, so it cannot drift from `_pattern` unnoticed.

    It was dead code carrying a coverage exemption while `from_compact` checked only the string
    length, leaving the dashed `_validate` to produce the error.
    """
    assert IsoWeek._compact_pattern.fullmatch("2023W01") is not None
    assert IsoWeekDate._compact_pattern.fullmatch("2023W011") is not None

    # The dashed form is exactly what the compact pattern must not accept.
    assert IsoWeek._compact_pattern.fullmatch("2023-W01") is None
    assert IsoWeekDate._compact_pattern.fullmatch("2023-W01-1") is None


@pytest.mark.parametrize(
    ("compact", "expected"),
    [
        ("2023W01", isoweek),
        ("2023W011", isoweekdate),
    ],
)
def test_from_compact_accepts_the_compact_form(compact: str, expected: T) -> None:
    """A well-formed compact value round-trips to the same object as the dashed one."""
    assert type(expected).from_compact(compact) == expected


@pytest.mark.parametrize(
    ("value", "compact_format"),
    [
        ("2023W0x", "YYYYWNN"),
        ("2023W54", "YYYYWNN"),
        ("2023W00", "YYYYWNN"),
        ("0000W01", "YYYYWNN"),
        ("2023-W01", "YYYYWNN"),
        ("2023W0110", "YYYYWNND"),
        ("2023W011x", "YYYYWNND"),
        ("2023W0118", "YYYYWNND"),
    ],
)
def test_from_compact_reports_the_compact_format(value: str, compact_format: str) -> None:
    """A malformed compact value is reported against the format the caller actually used.

    The dashed `_validate` used to produce this error, naming `YYYY-WNN` for a value the caller had
    written without dashes.
    """
    cls: type[IsoWeek | IsoWeekDate] = IsoWeek if compact_format == "YYYYWNN" else IsoWeekDate

    with pytest.raises(ValueError, match=re.escape(f"'{compact_format}' pattern")):
        cls.from_compact(value)


def test_quarters() -> None:
    """Tests quarter property of IsoWeek class"""
    min_quarter, max_quarter = 1, 4
    assert all(
        min_quarter <= w.quarter <= max_quarter for w in IsoWeek.range("2020-W01", "2025-W52", step=1, as_str=False)
    )

    assert all(
        min_quarter <= w.quarter <= max_quarter
        for w in IsoWeekDate.range("2020-W01-1", "2025-W52-7", step=1, as_str=False)
    )


@pytest.mark.parametrize(
    ("kwargs", "expected_exception", "err_msg"),
    [
        ({"start": "2023-W03"}, ValueError, "`start` must be before `end` value"),
        ({"end": "2022-W52"}, ValueError, "`start` must be before `end` value"),
        ({"step": 1.0}, TypeError, "`step` must be integer"),
        ({"step": True}, TypeError, "`step` must be integer"),
        ({"step": 0}, ValueError, "`step` value must be greater than or equal to 1"),
        (
            {"inclusive": "invalid"},
            ValueError,
            re.escape("Invalid `inclusive` value. Must be one of"),
        ),
    ],
)
def test_range_invalid(kwargs: dict[str, Any], expected_exception: type[Exception], err_msg: str) -> None:
    """Tests range method of IsoWeek class with invalid arguments"""
    default_kwargs = {
        "start": "2023-W01",
        "end": "2023-W02",
        "step": 1,
        "inclusive": "both",
    }

    kwargs = {**default_kwargs, **kwargs}

    with pytest.raises(expected_exception=expected_exception, match=err_msg):
        IsoWeek.range(**kwargs)


@pytest.mark.parametrize(
    ("klass", "cls_method", "args", "expected"),
    [
        (IsoWeek, "from_string", ("2023-W01",), isoweek),
        (IsoWeek, "from_compact", ("2023W01",), isoweek),
        (IsoWeek, "from_date", (date(2023, 1, 2),), isoweek),
        (IsoWeek, "from_datetime", (datetime(2023, 1, 2, 12, tzinfo=timezone.utc),), isoweek),
        (IsoWeekDate, "from_string", ("2023-W01-1",), isoweekdate),
        (IsoWeekDate, "from_compact", ("2023W011",), isoweekdate),
        (IsoWeekDate, "from_date", (date(2023, 1, 2),), isoweekdate),
        (IsoWeekDate, "from_datetime", (datetime(2023, 1, 2, 12, tzinfo=timezone.utc),), isoweekdate),
        (IsoWeek, "from_values", (2023, 1), isoweek),
        (IsoWeekDate, "from_values", (2023, 1, 1), isoweekdate),
    ],
)
def test_valid_parser(klass: type[T], cls_method: str, args: tuple[Any, ...], expected: T) -> None:
    """Test ParserMixin methods with valid values"""
    assert getattr(klass, cls_method)(*args) == expected
    if cls_method not in {"from_compact", "from_values"}:
        assert klass._cast(*args) == expected


@pytest.mark.parametrize(
    ("klass", "cls_method", "value", "expected_exception", "err_msg"),
    [
        (IsoWeekDate, "from_string", 1234, TypeError, "Expected `str` type, found"),
        (IsoWeekDate, "from_compact", date(2023, 1, 2), TypeError, "Expected `str` type, found"),
        (IsoWeekDate, "from_compact", "2023W0112", ValueError, "Invalid isoweek date format"),
        (IsoWeekDate, "from_date", (1, 2, 3, 4), TypeError, "Expected `date` type, found"),
        (IsoWeekDate, "from_datetime", "2023-W01", TypeError, "Expected `datetime` type, found"),
        (IsoWeek, "_cast", 1234, NotImplementedError, "Cannot cast type"),
        (IsoWeek, "_cast", (1, 2, 3, 4), NotImplementedError, "Cannot cast type"),
    ],
)
def test_invalid_parser(
    klass: type[T], cls_method: str, value: Any, expected_exception: type[Exception], err_msg: str
) -> None:
    """Test ParserMixin methods with invalid value types"""
    with pytest.raises(expected_exception=expected_exception, match=err_msg):
        getattr(klass, cls_method)(value)


@pytest.mark.parametrize("iso_obj", [isoweek, isoweekdate])
def test_converter(iso_obj: T) -> None:
    """Tests to_* methods"""
    min_matches = 2
    assert iso_obj.to_string() == iso_obj.value_
    assert iso_obj.to_compact() == iso_obj.value_.replace("-", "")

    _values = iso_obj.to_values()
    assert len(_values) >= min_matches
    assert all(isinstance(v, int) for v in _values)

    assert isinstance(iso_obj.to_date(), date)
    assert isinstance(iso_obj.to_datetime(), datetime)


@pytest.mark.parametrize(
    ("value", "other", "comparison_op", "expected"),
    [
        (isoweek, "2023-W01", "__eq__", True),
        (isoweek, "2023-W02", "__ne__", True),
        (isoweek, "2023-W01", "__le__", True),
        (isoweek, "2023-W02", "__le__", True),
        (isoweek, "2023-W01", "__ge__", True),
        (isoweek, "2022-W52", "__ge__", True),
        (isoweek, "2023-W02", "__lt__", True),
        (isoweek, "2022-W52", "__gt__", True),
        (isoweekdate, "2023-W02-1", "__eq__", False),
        (isoweekdate, "2023-W01-1", "__ne__", False),
        (isoweekdate, "2022-W52-1", "__le__", False),
        (isoweekdate, "2023-W02-1", "__ge__", False),
        (isoweekdate, "2023-W01-1", "__lt__", False),
        (isoweekdate, "2022-W52-1", "__lt__", False),
        (isoweekdate, "2023-W01-1", "__gt__", False),
        (isoweekdate, "2023-W02-1", "__gt__", False),
    ],
)
def test_comparisons(value: T, other: str | T, comparison_op: str, expected: bool) -> None:
    """Tests comparison methods of ISO Week classes"""
    _other = value.__class__._cast(other)
    assert getattr(value, comparison_op)(_other) == expected


@pytest.mark.parametrize(
    "other",
    ["2023-W01", datetime(2023, 1, 1, tzinfo=timezone.utc), date(2023, 1, 1), 123, 42.0, customisoweek],
)
def test_eq_other_types(other: Any) -> None:
    """Tests __eq__ method of IsoWeek class with other types"""
    assert isoweek != other


@pytest.mark.parametrize(
    ("other", "comparison_op"),
    [
        ("2023-W01", "__lt__"),
        ("abc", "__gt__"),
        (123, "__ge__"),
        (list("abc"), "__le__"),
    ],
)
def test_comparisons_invalid_type(other: Any, comparison_op: str) -> None:
    """Tests comparison methods of IsoWeek class with invalid types"""
    err_msg = "Cannot compare `IsoWeek` with type"
    with pytest.raises(TypeError) as exc_info:
        getattr(isoweek, comparison_op)(other)

    assert err_msg in str(exc_info.value)


@pytest.mark.parametrize(
    "comparison_op",
    [
        "__lt__",
        "__gt__",
        "__ge__",
        "__le__",
    ],
)
def test_comparisons_invalid_offset(comparison_op: str) -> None:
    """Tests comparison methods of IsoWeek class with invalid arguments"""
    err_msg = "Cannot compare `IsoWeek`'s with different offsets"
    with pytest.raises(TypeError) as exc_info:
        getattr(isoweek, comparison_op)(customisoweek)

    assert err_msg in str(exc_info.value)


@pytest.mark.parametrize(
    ("obj", "fmt"),
    [
        (isoweek, "YYYYWNN"),
        (customisoweek, "YYYYWNN"),
        (isoweekdate, "YYYYWNND"),
        (customisoweekdate, "YYYYWNND"),
    ],
)
def test_compact_format(obj: BaseIsoWeek, fmt: str) -> None:
    assert obj._compact_format == fmt


def test_from_today() -> None:
    assert IsoWeek.from_today() == IsoWeek.from_datetime(datetime.now())
    assert IsoWeekDate.from_today() == IsoWeekDate.from_datetime(datetime.now())


@pytest.mark.parametrize(
    "time_zone",
    [timezone.utc, ZoneInfo("Europe/Berlin"), ZoneInfo("America/Los_Angeles"), ZoneInfo("Pacific/Kwajalein")],
)
def test_from_today_with_time_zone(time_zone: tzinfo) -> None:
    assert IsoWeek.from_today(time_zone=time_zone) == IsoWeek.from_datetime(datetime.now(tz=time_zone))
    assert IsoWeekDate.from_today(time_zone=time_zone) == IsoWeekDate.from_datetime(datetime.now(tz=time_zone))


def test_is_before() -> None:
    """Tests is_before method of IsoWeek class"""
    assert isoweek.is_before(isoweek + 1)
    assert not isoweekdate.is_before(isoweekdate - 1)

    assert customisoweekdate.is_before(customisoweekdate + 1)
    assert not customisoweek.is_before(customisoweek - 1)


def test_is_after() -> None:
    """Tests is_after method of IsoWeek class"""
    assert not isoweekdate.is_after(isoweekdate + 1)
    assert isoweek.is_after(isoweek - 1)

    assert not customisoweek.is_after(customisoweek + 1)
    assert customisoweekdate.is_after(customisoweekdate - 1)
