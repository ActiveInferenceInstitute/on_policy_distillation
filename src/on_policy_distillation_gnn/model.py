"""Typed model objects for Generalized Notation Notation."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

ArrayF = NDArray[np.float64]


def _declared_shapes(dims: tuple[int, ...]) -> tuple[tuple[int, ...], ...]:
    """The declared shape and, when it ends in singleton axes, its written alias.

    Mirrors upstream GNN v6: ``[3,1]`` accepts the value ``[3]``, while ``[1,3]``
    and ``[1,1]`` have no alias and keep their leading axis.
    """
    stripped = dims
    while len(stripped) > 1 and stripped[-1] == 1:
        stripped = stripped[:-1]
    if stripped != dims and stripped[-1] != 1:
        return (dims, stripped)
    return (dims,)


def _conform_value(value: ArrayF, dims: tuple[int, ...]) -> ArrayF:
    """Conform one parsed parameter value to its declaration the way GNN v6 does.

    A single bracket group inside an ``InitialParameterization`` brace block
    only delimits its value, so ``E1={(0.5, 0.5)}`` is the 1-D ``[0.5, 0.5]``;
    a multi-row block stays 2-D. A ``StateSpaceBlock`` declaration settles
    leading singleton axes: ``R[1,2]`` with ``R={(0.3, 0.7)}`` stays 1x2.
    Only leading singleton axes move; a contradiction is left for the caller's
    size check to reject. Consumers that need a matrix reshape at their own
    model-builder boundary.
    """
    value = np.asarray(value, dtype=np.float64)
    if value.ndim == 0:
        return value
    aliases = _declared_shapes(tuple(int(axis) for axis in dims))
    if value.shape in aliases:
        return value
    core = value
    while core.ndim and core.shape[0] == 1:
        core = core[0]
    for target in aliases:
        lead = 0
        while lead < len(target) and target[lead] == 1:
            lead += 1
        if core.shape == target[lead:]:
            for _ in range(lead):
                core = np.expand_dims(core, 0)
            return core
    return value


@dataclass(frozen=True)
class GnnVariable:
    """A declared variable and its declared initial value.

    ``value`` stores the shape upstream GNN v6 reports: one brace group with one
    bracket group is 1-D, multi-row blocks stay 2-D, and the declaration settles
    leading singleton axes. Reshape at the consumer's model-builder boundary;
    the conformance digest compares this stored shape unchanged.
    """

    name: str
    dims: tuple[int, ...]
    dtype: str
    comment: str = ""
    value: ArrayF | None = None

    def __post_init__(self) -> None:
        if self.value is not None:
            object.__setattr__(self, "value", _conform_value(self.value, self.dims))

    @property
    def size(self) -> int:
        n = 1
        for d in self.dims:
            n *= d
        return n


@dataclass(frozen=True)
class GnnConnection:
    source: str
    target: str
    directed: bool
    label: str | None = None


@dataclass
class GnnModel:
    section: str
    version: str
    name: str
    variables: dict[str, GnnVariable] = field(default_factory=dict)
    connections: list[GnnConnection] = field(default_factory=list)
    ontology: dict[str, str] = field(default_factory=dict)
    model_parameters: dict[str, str] = field(default_factory=dict)
    annotation: str = ""
    equations: list[str] = field(default_factory=list)
    time: str = ""

    def variable(self, name: str) -> GnnVariable:
        if name not in self.variables:
            raise KeyError(f"GNN model declares no variable {name!r}")
        return self.variables[name]

    def has(self, name: str) -> bool:
        return name in self.variables
