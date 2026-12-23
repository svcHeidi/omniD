"""What the ``sphericalShell`` manufactured-solution records share: the cubed sphere's cell count and the verifier that
follows it, the time controls, the sealed-wall gradient, the ECG ``Allrun -ecg`` links in, and the meshing routes.

``scripts/check-case-writes.py`` scans this package: nothing here writes a case.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from omnidriver.core.tutorial_records import (
    AxisContract, AxisPatch, AxisResult, Derivation, TutorialRecordError, WorkflowStep,
)

from .case_outputs import ELECTRO_PROPERTIES
from .manufactured_solution_axes import (
    CONTROL_DICT_DOCUMENT, allrun_time_controls, case_value, control_dict_axis, number_cells_axis, stated_n,
)
from .routes import block_mesh_step, gmsh_route

_BLOCK_MESH_DICT = "system/blockMeshDict"
_FV_SCHEMES = "system/fvSchemes"
FV_SOLUTION = "system/fvSolution"

#: What every shell ``Allrun`` meshes at when given no ``-N`` or ``-seed``.
_ALLRUN_N = 12
_ALLRUN_SEED = 1
_TEMPLATE = "shell.geo.template"
_MESH = "shell.msh"

#: The time step the shell ``Allrun``s take at N = 10; it scales it with the cell size squared.
_ALLRUN_STEP_AT_TEN = 0.00892857

_WALL_GRADIENTS = ("sealed", "stock")
_SEALED = "sealedWallLeastSquares"
_STOCK = "leastSquares"

def mesh_steps(*physical_volumes: str) -> tuple[WorkflowStep, ...]:
    """The two meshing routes of the shell cases: ``blockMesh`` (hex), and ``gmsh``, ``gmshToFoam`` and ``checkMesh``
    (tet) on ``shell.geo.template``, whose ``Physical Volume`` names are ``physical_volumes``."""
    return (
        block_mesh_step((_BLOCK_MESH_DICT, CONTROL_DICT_DOCUMENT)),
        *gmsh_route(_TEMPLATE, _MESH, *physical_volumes, allrun_n=_ALLRUN_N, allrun_seed=_ALLRUN_SEED),
    )


def variants(*after_fields: str) -> dict[str, tuple[str, ...]]:
    """The ``hex`` and ``tet`` workflow variants of a shell record: its mesh, ``setManufacturedFields``, then the steps
    ``after_fields``."""
    return {
        "hex": ("mesh", "checkMesh", "setManufacturedFields", *after_fields),
        "tet": ("gmsh", "gmshToFoam", "checkMesh", "setManufacturedFields", *after_fields),
    }


def shell_number_cells_axis(name: str) -> AxisContract:
    """``numberCells`` of the shell's cubed sphere: N in ``system/blockMeshDict``, a multiple of 4, since its
    ``#eval`` splits each layer into k = N/4 parts, as the Allrun refuses any other N on the hex route."""
    cells = number_cells_axis(name, documents=(_BLOCK_MESH_DICT,))

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        if value % 4:
            raise TutorialRecordError(
                f"numberCells axis {name!r}: the shell's hex mesh takes a multiple of 4, not {value}", code="axis_rule",
            )
        return cells.resolve(value, staged_case_root)

    return AxisContract(
        name=name, value_kind="integer", unit=None, exclusive_minimum=0, resolve=resolve,
        description=f"{cells.description} A multiple of 4: the cubed sphere has k = N/4 cells per layer part.",
    )


def verifier_n(document: str, verification_model: tuple[str, ...] = ("verificationModel",)) -> Derivation:
    """The ``N`` the verifier names its output after and counts the shell by (``verification_model`` is the key path of
    its ``verificationModel`` block in ``document``): the one ``N`` a study states, as ``Allrun -N`` writes it to
    ``local/verification`` beside the mesh's own."""

    def derive(stated: Mapping[str, Any], staged_case_root: Path) -> tuple[AxisPatch, ...]:
        del staged_case_root  # this derivation reads nothing from the staged case
        n = stated_n(stated)
        if n is None:
            return ()
        return (AxisPatch(
            document=document, key_path=verification_model + ("N",), value=n, value_kind="integer", yields=True,
        ),)

    return Derivation(
        name="shellVerifierN", derive=derive,
        description=(
            "When the study states N (numberCells or tetNumberCells), the verifier's N is that N, as the Allrun writes "
            "it: the verifier names postProcessing/3D_<hex|tet>_<N>_cells.dat after it. A study key on that N "
            "replaces the derived one."
        ),
    )


def time_controls() -> Derivation:
    """:func:`allrun_time_controls` for the shell: the step at N = 10 and the mesh dictionary whose ``N`` the case has."""
    return allrun_time_controls(_ALLRUN_STEP_AT_TEN, mesh_document=_BLOCK_MESH_DICT)


def time_axes() -> tuple[AxisContract, AxisContract]:
    """``Allrun -dt`` and ``-endTime``, which :func:`time_controls` follows."""
    return (
        control_dict_axis("dt", ("deltaT",), "Time step (Allrun -dt): system/controlDict's deltaT."),
        control_dict_axis(
            "endTime", ("endTime", "writeInterval"),
            "End time (Allrun -endTime): system/controlDict's endTime, and its writeInterval. deltaT follows it unless "
            "dt is stated.",
        ),
    )


def _scheme_name(scheme: Any) -> str:
    """A gradient scheme's name: the first word of an entry such as ``sealedWallLeastSquares hybrid``."""
    return str(scheme[0] if isinstance(scheme, tuple) else scheme).split()[0]


def wall_gradient_axis(name: str) -> AxisContract:
    """``Allrun -wallGradient``: the gradient of the potentials at the sealed wall. sealed is the case's own;
    stock replaces each ``sealedWallLeastSquares`` entry of its ``gradSchemes`` by ``leastSquares``."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        if value not in _WALL_GRADIENTS:
            raise TutorialRecordError(
                f"wallGradient axis {name!r}: {value!r} is not one of {list(_WALL_GRADIENTS)}", code="axis_rule",
            )
        if value == "sealed":
            return AxisResult()
        schemes = case_value(staged_case_root, _FV_SCHEMES, ("gradSchemes",))
        sealed = [
            str(key) for key in (schemes.keys() if hasattr(schemes, "keys") else ())
            if key is not None and _scheme_name(schemes[key]) == _SEALED
        ]
        if not sealed:
            raise TutorialRecordError(
                f"wallGradient axis {name!r}: {_FV_SCHEMES} gradSchemes holds no {_SEALED} entry to replace",
                code="axis_rule",
            )
        return AxisResult(patches=tuple(
            AxisPatch(document=_FV_SCHEMES, key_path=("gradSchemes", term), value=_STOCK, value_kind="string")
            for term in sealed
        ))

    return AxisContract(
        name=name, value_kind="enum", unit=None, resolve=resolve,
        description=(
            f"The gradient at the sealed wall, one of {list(_WALL_GRADIENTS)} (Allrun -wallGradient). sealed, the "
            f"case's own, is {_SEALED}; stock replaces every {_SEALED} entry of system/fvSchemes gradSchemes by {_STOCK}."
        ),
    )


def ecg_axis(name: str, *, with_ecg: str) -> AxisContract:
    """``Allrun -ecg``: whether the record links electroProperties to its ``with_ecg`` variant, whose ``ecg yes``
    reads the case's ecgProperties, or to ``noECG``, the case's default."""

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        del value, staged_case_root  # the record's variant_links reads the value
        return AxisResult()

    return AxisContract(
        name=name, value_kind="boolean", unit=None, resolve=resolve,
        description=(
            f"Whether the ECG runs (Allrun -ecg): true links {ELECTRO_PROPERTIES} to electroProperties.{with_ecg}, "
            "which reads the case's ecgProperties; false to electroProperties.noECG, the case's default."
        ),
    )


def key_axis(
    name: str, document: str, key_path: tuple[str, ...], description: str, *, kind: str,
    words: Mapping[str, Any] | tuple[str, ...] | None = None, exclusive_minimum: float | None = None,
) -> AxisContract:
    """A named axis that is one key of the case: the ``Allrun`` option that writes ``key_path`` of ``document``.
    With ``words``, the axis takes one of them (``kind`` ``"enum"``) and writes what it maps to, itself when ``words``
    is a tuple; the Allrun refuses any other word, as the axis does."""
    table = None if words is None else dict(words) if isinstance(words, Mapping) else {word: word for word in words}

    def resolve(value: Any, staged_case_root: Path) -> AxisResult:
        del staged_case_root  # this axis reads nothing from the staged case
        written = value
        if table is not None:
            if value not in table:
                raise TutorialRecordError(f"{name} axis: {value!r} is not one of {list(table)}", code="axis_rule")
            written = table[value]
        value_kind = "boolean" if isinstance(written, bool) else "enum" if isinstance(written, str) else kind
        return AxisResult(patches=(AxisPatch(document=document, key_path=key_path, value=written, value_kind=value_kind),))

    return AxisContract(
        name=name, value_kind=kind, unit=None, exclusive_minimum=exclusive_minimum, resolve=resolve,
        description=description,
    )
