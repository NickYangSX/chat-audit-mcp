"""Gate B — third-party-toolchain consumer simulation (Pydantic v2).

This module models a downstream consumer that speaks only the *public wire
contract*: it never imports ``evidence_mcp`` types, never sees the producer's
Python objects, and parses a plain JSON dict independently.

What this proves: a third-party toolchain with its own model stack (Pydantic)
can consume the wire JSON, preserve the three-state gate semantics, and agree
with the public JSON Schema.

What this does NOT prove: that an external human developer implemented an
adapter from the docs. That is real Gate B and still requires an external
implementer. See INDEPENDENT_IMPLEMENTER_TASK.md.

Contract-free rule: this module never modifies the frozen schema or the
evidence_mcp package. If a parse fails, the failure is reported, not papered
over by loosening the contract.
"""

from __future__ import annotations

import re
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# The timestamp shape is taken from the *public* schema's utcInstant definition
# (docs/evidence-bundle.schema.json), not from evidence_mcp internals.
_UTC = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?Z$"
UtcInstant = Annotated[str, Field(pattern=_UTC)]

# Every model is strict. Pydantic's default lax mode coerces "false" -> False,
# 0 -> False, "5" -> 5 and "yes" -> True, while the public schema (JSON Schema
# types boolean/integer) rejects those inputs. A lax consumer would therefore
# accept wires the contract forbids and could silently collapse a malformed
# gate fact into a passing-looking value. strict=True makes the consumer agree
# with the schema on JSON types.
_CONSUMER_CONFIG = ConfigDict(extra="forbid", frozen=True, strict=True)


def _unique(values: list[str]) -> list[str]:
    """Mirror the schema's ``uniqueItems: true`` on basis_refs."""
    if len(set(values)) != len(values):
        raise ValueError("basis_refs must be unique")
    return values

# required-and-nullable: the field must be present, and null means "unknown",
# which is distinct from false / 0. Pydantic's `T | None` with the field present
# in the input models exactly that; extra="forbid" rejects undeclared keys.
NullableBool = bool | None


class ConsumerRequest(BaseModel):
    """Consumer-side view of the wire request, defined from public JSON only."""

    model_config = _CONSUMER_CONFIG

    start: UtcInstant
    end: UtcInstant
    query_filters: list[Any] | None = None
    max_messages: Annotated[int | None, Field(ge=1)] = None
    page_size: Annotated[int | None, Field(ge=1)] = None
    offset: Annotated[int, Field(ge=0)] = 0


class ConsumerBundle(BaseModel):
    """Consumer-side view of the wire bundle, defined from public JSON only.

    The five gate facts are required-and-nullable. We use a model validator to
    reproduce the public schema's conditional rule: a true coverage claim
    requires at least one basis_ref.
    """

    model_config = _CONSUMER_CONFIG

    source_exhausted: NullableBool
    record_errors: Annotated[int | None, Field(ge=0)]
    scope_coverage_proven: NullableBool
    results_exhausted: NullableBool
    cap_has_more: NullableBool
    basis_refs: list[Annotated[str, Field(min_length=1)]] = Field(
        default_factory=list
    )
    declared_start: UtcInstant | None = None
    declared_end: UtcInstant | None = None
    observed_first: UtcInstant | None = None
    observed_last: UtcInstant | None = None

    @field_validator("basis_refs")
    @classmethod
    def _basis_refs_unique(cls, value: list[str]) -> list[str]:
        return _unique(value)

    @model_validator(mode="after")
    def _coverage_claim_needs_refs(self) -> ConsumerBundle:
        # Mirrors the schema's allOf/if/then. No evidence_mcp code involved.
        if self.scope_coverage_proven is True and not self.basis_refs:
            raise ValueError(
                "scope_coverage_proven=true requires non-empty basis_refs"
            )
        return self


class ConsumerEnvelope(BaseModel):
    """Top-level wire envelope: {\"request\": ..., \"bundle\": ...}."""

    model_config = _CONSUMER_CONFIG

    request: ConsumerRequest
    bundle: ConsumerBundle


def parse_wire(payload: dict[str, Any]) -> ConsumerEnvelope:
    """Parse a producer wire dict using only the consumer's own models."""
    return ConsumerEnvelope.model_validate(payload)


def is_utc_instant(value: str) -> bool:
    """Reusable self-check for the consumer's timestamp grammar."""
    return re.match(_UTC, value) is not None
