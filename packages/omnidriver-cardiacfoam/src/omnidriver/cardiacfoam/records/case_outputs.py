"""What several cardiacFOAM records' steps write, stated once; a record imports the facts its own run showed."""

from __future__ import annotations

from omnidriver.openfoam.polymesh import POLY_MESH_FILES

#: The electro files a record signs or patches (``electro_files``).
ELECTRO_PROPERTIES = "constant/electroProperties"
MYOCARDIUM_PROPERTIES = "constant/myocardiumProperties"
IONIC_PROPERTIES = "constant/ionicProperties"
CONDUCTION_SYSTEM_PROPERTIES = "constant/conductionSystemProperties"
TORSO_PROPERTIES = "constant/torsoProperties"
ECG_PROPERTIES = "constant/ecgProperties"
ACTIVE_TENSION_PROPERTIES = "constant/activeTensionProperties"

#: The files every reaction-diffusion tissue reads; an eikonal one reads no ionicProperties.
REACTION_DIFFUSION_FILES = (ELECTRO_PROPERTIES, MYOCARDIUM_PROPERTIES, IONIC_PROPERTIES)
EIKONAL_FILES = (ELECTRO_PROPERTIES, MYOCARDIUM_PROPERTIES)


def electro_slot(document: str, key: str) -> str:
    """A case signature's slot for the dotted ``key`` as ``document`` holds it."""
    return f"{document}:{key}"


def with_default_values(*documents: str) -> tuple[str, ...]:
    """What ``electroDictionaries::write`` leaves at the end of a tissue run: each file it read, renamed
    ``<file>.withDefaultValues`` and rewritten. A single cell's ``end`` does not call it, so a record declares it
    only when its own run writes it, naming the files its case reads."""
    return tuple(f"{document}.withDefaultValues" for document in documents)


#: ``blockMesh`` on one zone-free ``hex (`` block writes exactly these.
POLY_MESH_OUTPUTS: tuple[str, ...] = ("constant/polyMesh", *POLY_MESH_FILES)


def gmsh_to_foam_outputs(*physical_volumes: str) -> tuple[str, ...]:
    """What ``gmshToFoam <mesh>.msh`` writes for a gmsh template whose
    ``Physical Volume``s are ``physical_volumes``: :data:`POLY_MESH_OUTPUTS`,
    the three zone files, and one ``constant/polyMesh/sets/<volume>`` cell
    set per volume.

    A record whose template names volumes other than the single
    ``Physical Volume("internal")`` confirms its own set in a run before
    declaring it.
    """
    if not physical_volumes:
        raise ValueError("gmsh_to_foam_outputs needs the template's Physical Volume names")
    return POLY_MESH_OUTPUTS + (
        "constant/polyMesh/cellZones",
        "constant/polyMesh/faceZones",
        "constant/polyMesh/pointZones",
    ) + tuple(f"constant/polyMesh/sets/{volume}" for volume in physical_volumes)
