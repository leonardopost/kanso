"""Base class, scalar types and error rendering for the workspace data model.

Every model in this package forbids unknown fields. The exceptions are the maps whose
keys belong to somebody else — a strategy's `config`, an instrument's `attributes` and
`override`, a gate's `params` and `evidence`, an adapter's own table — which are
free-form by contract.

A failed validation leaves this package as `kanso.errors.ValidationError` (exit 3) whose
message names the offending field and the reason, whether the model was built directly or
validated from a mapping.

One reason is rewritten. A string field given a boolean is, in a file an operator wrote, a
bare word YAML read as one: PyYAML's safe loader (6.0.3, measured) reads `on`, `off`,
`yes`, `no`, `true` and `false` in lower, title or upper case as booleans — though not `y`
or `n` — so the ticker `ON` arrives as `True`. The refusal names the field, says the value
is a YAML boolean, and carries the remedy, to quote it. It is done here rather than where
the YAML is read because a loader spec is read as a plain mapping and validated later, by
the loader, so this is the one place every such failure passes. A validator that knows what
the reader can do about a refusal raises `RemedyError`, and the refusal carries that remedy.
"""

from __future__ import annotations

from contextvars import ContextVar
from typing import Annotated, Any, Final, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, RootModel, StringConstraints
from pydantic import ValidationError as PydanticValidationError
from pydantic_core import ErrorDetails, PydanticUndefined

from kanso.errors import ValidationError

SCHEMA_VERSION: Final[Literal[1]] = 1
"""The only workspace schema version this package reads or writes."""

Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
"""A content address: 64 lower-case hex digits."""

HypId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]{3,40}$")]
"""A hypothesis or strategy id."""

CatalogueId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{1,63}$")]
"""A construct, objective or gate id."""

NonEmpty = Annotated[str, StringConstraints(min_length=1)]

ImplPath = Annotated[
    str, StringConstraints(pattern=r"^[a-z_][a-z0-9_]*(\.[a-zA-Z_][a-zA-Z0-9_]*)+$")
]
"""A dotted path to an implementation: a module and the attribute it holds."""

ParamValue = bool | int | float | str
"""A gate or construct parameter: a YAML scalar chosen by an agent."""

Params = dict[str, ParamValue]
FreeForm = dict[str, Any]

_PREFIXES = ("Value error, ", "Assertion failed, ")

_YAML_BOOLEAN_REMEDY: Final = 'quote the value in the YAML, e.g. "ON" rather than ON'


def render_errors(exc: PydanticValidationError) -> str:
    """One line per error, each naming the field path and the reason."""
    parts: list[str] = []
    for err in exc.errors():
        loc = ".".join(str(p) for p in err["loc"])
        msg = err["msg"]
        for prefix in _PREFIXES:
            msg = msg.removeprefix(prefix)
        if _yaml_boolean(err):
            msg = (
                f"{str(err['input']).lower()} is a YAML boolean, not a string; YAML reads "
                "a bare ON, OFF, YES, NO, TRUE or FALSE as one"
            )
        parts.append(f"{loc}: {msg}" if loc else msg)
    return "; ".join(parts)


def _yaml_boolean(err: ErrorDetails) -> bool:
    return err["type"] == "string_type" and isinstance(err["input"], bool)


class RemedyError(ValueError):
    """A validator's refusal that carries what the reader can do about it.

    A validator raises `ValueError`, and pydantic keeps the exception beside the message it
    renders; one raised as this keeps its `remedy` too, so the `ValidationError` the model
    leaves as carries it, as any other refusal in kanso does.
    """

    def __init__(self, message: str, remedy: str) -> None:
        super().__init__(message)
        self.remedy = remedy


def _refused(exc: PydanticValidationError) -> ValidationError:
    """The refusal a failed validation leaves as, with the first remedy one of its errors
    carries: the one for a YAML boolean, or a validator's own (`RemedyError`)."""
    remedies = (_remedy(err) for err in exc.errors())
    return ValidationError(render_errors(exc), next((found for found in remedies if found), None))


def _remedy(err: ErrorDetails) -> str | None:
    if _yaml_boolean(err):
        return _YAML_BOOLEAN_REMEDY
    raised = (err.get("ctx") or {}).get("error")
    return raised.remedy if isinstance(raised, RemedyError) else None


_inside = ContextVar("kanso_schema_validating", default=False)
"""True while an outer model is validating, so nested failures aggregate before they leave."""


class KansoModel(BaseModel):
    """A workspace model: unknown fields are refused, failures are `ValidationError`."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    def __init__(self, **data: Any) -> None:
        if _inside.get():
            super().__init__(**data)
            return
        token = _inside.set(True)
        try:
            super().__init__(**data)
        except PydanticValidationError as exc:
            raise _refused(exc) from None
        finally:
            _inside.reset(token)

    @classmethod
    def model_validate(cls, obj: Any, **kwargs: Any) -> Self:
        token = _inside.set(True)
        try:
            return super().model_validate(obj, **kwargs)
        except PydanticValidationError as exc:
            raise _refused(exc) from None
        finally:
            _inside.reset(token)


class KansoRootModel(RootModel[Any]):
    """A model whose YAML document is an id-keyed map rather than a fixed object."""

    def __init__(self, root: Any = PydanticUndefined, **data: Any) -> None:
        token = _inside.set(True)
        try:
            if root is PydanticUndefined:
                super().__init__(**data)
            else:
                super().__init__(root)
        except PydanticValidationError as exc:
            raise _refused(exc) from None
        finally:
            _inside.reset(token)

    @classmethod
    def model_validate(cls, obj: Any, **kwargs: Any) -> Self:
        token = _inside.set(True)
        try:
            return super().model_validate(obj, **kwargs)
        except PydanticValidationError as exc:
            raise _refused(exc) from None
        finally:
            _inside.reset(token)


class Versioned(KansoModel):
    """A model persisted as a YAML file, which declares its schema version first."""

    schema_: Literal[1] = Field(default=SCHEMA_VERSION, alias="schema")
