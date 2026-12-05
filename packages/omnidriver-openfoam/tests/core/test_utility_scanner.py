"""A supplied repository's utilities, each described from its C++ and its solver's manifest, on verbatim native
snippets and manifests."""
from __future__ import annotations

from pathlib import Path

import pytest

from omnidriver.openfoam.utility_scanner import read_manifest, repository_utilities, utility_sources

# cond2cardiacFOAM main, applications/utilities/refine1Dgraph: Make/files, and refine1Dgraph.C's main from
# argList::noParallel to the reads of its two options.
REFINE_MAKE_FILES = r'''../c2cVtkUnstructuredToFoam/vtkUnstructuredReader.C
refine1Dgraph.C

EXE = $(FOAM_USER_APPBIN)/refine1Dgraph
'''
REFINE_MAIN = r'''    argList::noParallel();
    argList::noFunctionObjects();
    argList::addArgument("input", "Input legacy ASCII VTK line graph");
    argList::addArgument("output", "Output legacy ASCII VTK POLYDATA file");
    argList::addOption
    (
        "maxEdgeLength",
        "scalar",
        "Maximum segment length after refinement (m). "
        "Default 3e-4 m (0.3 mm)."
    );
    argList::addOption
    (
        "internalRole",
        "label",
        "Role value written on inserted nodes for the node-role field "
        "(default: 1 for NodeType, 0 for nodeRole/node_role/role)"
    );

    #include "setRootCase.H"

    // Dummy Time: the VTK reader only needs an objectRegistry, no case files
    autoPtr<Time> runTimePtr(Time::New());
    const Time& runTime = runTimePtr();

    const fileName inputFile(args.get<fileName>(1).expand());
    const fileName outputFile(args.get<fileName>(2).expand());

    const scalar maxEdgeLength(args.getOrDefault<scalar>("maxEdgeLength", 3e-4));
    const label internalRole(args.getOrDefault<label>("internalRole", -1));
'''

# cardiacFOAM applications/utilities/setIonicRestartState: Make/files, and setIonicRestartState.C's main from
# its -dict option to createNamedMesh.H, then the read of -dict.
RESTART_MAKE_FILES = r'''setIonicRestartState.C

EXE = $(FOAM_USER_APPBIN)/setIonicRestartState
'''
RESTART_MAIN = r'''    argList::addNote
    (
        "Write the per-cell ionic restart state (<Model>State) of the"
        " myocardium from one single-cell state file per ionicHeterogeneity"
        " namedRegions region."
    );
    argList::addOption
    (
        "dict",
        "file",
        "State map dictionary (default: system/setIonicRestartStateDict)"
    );

    #include "addRegionOption.H"
    #include "setRootCase.H"
    #include "createTime.H"
    #include "createNamedMesh.H"
    const fileName dictPath
    (
        casePath
        (
            args.getOrDefault<fileName>
            (
                "dict",
                fileName("system/setIonicRestartStateDict")
            ),
            runTime
        )
    );
'''


# cardiacFOAM main, applications/utilities/redistributeRestartState/utility.manifest.toml, verbatim: it carries keys
# omniD does not read (inputs, requires_mesh, category) and ``<...>`` patterns.
RESTART_MANIFEST = r'''# applications/utilities/redistributeRestartState/utility.manifest.toml

name = "redistributeRestartState"
description = "Move the per-cell <Model>State restart files of the ionic and active-tension models across the processor boundary."

purpose = """
decomposePar and reconstructPar leave the <Model>State files alone. This
utility gathers processor*/<time>/<Model>State into <time>/<Model>State with
each processor's cellProcAddressing (default), or scatters <time>/<Model>State
into the processor directories (-decompose), so a reconstructed case is a
complete restart point and a serial state can start a parallel run.
"""

inputs = [
  "processor*/constant/polyMesh/cellProcAddressing",
  "processor*/<time>/<Model>State",
  "<time>/<Model>State",
]

outputs = [
  "<time>/<Model>State",
  "processor*/<time>/<Model>State",
]

requires_mesh = false

example = "redistributeRestartState -latestTime"

category = "parallel"
'''


def _utility(root: Path, name: str, make_files: str, main: str, manifest: str | None = None) -> Path:
    folder = root / "applications" / "utilities" / name
    (folder / "Make").mkdir(parents=True)
    (folder / "Make" / "files").write_text(make_files)
    (folder / f"{name}.C").write_text(main)
    if manifest is not None:
        (folder / "utility.manifest.toml").write_text(manifest)
    return root


def _manifest(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "utility.manifest.toml"
    path.write_text(text)
    return path


def test_a_utility_is_found_by_the_make_files_that_builds_it(tmp_path):
    _utility(tmp_path, "refine1Dgraph", REFINE_MAKE_FILES, REFINE_MAIN)
    ((folder, sources),) = utility_sources(tmp_path).values()
    assert folder == tmp_path / "applications" / "utilities" / "refine1Dgraph"
    assert [path.name for path in sources] == ["refine1Dgraph.C"]


def test_a_utility_without_a_manifest_is_described_from_its_cxx(tmp_path):
    root = _utility(tmp_path, "refine1Dgraph", REFINE_MAKE_FILES, REFINE_MAIN)
    utility = repository_utilities(root)["refine1Dgraph"]
    assert (utility.description, utility.outputs) == ("", ())
    assert utility.command_line == {
        "options": [
            {"name": "-internalRole", "takes_value": True, "default": "-1",
             "source": "applications/utilities/refine1Dgraph/refine1Dgraph.C:12"},
            {"name": "-maxEdgeLength", "takes_value": True, "default": "3e-4",
             "source": "applications/utilities/refine1Dgraph/refine1Dgraph.C:5"},
        ],
        "standard_options": [],
        "arguments": ["input", "output"],
    }


def test_an_option_an_openfoam_header_adds_and_a_cast_default_are_read(tmp_path):
    root = _utility(tmp_path, "setIonicRestartState", RESTART_MAKE_FILES, RESTART_MAIN)
    command_line = repository_utilities(root)["setIonicRestartState"].command_line
    assert command_line["standard_options"] == ["-region"]
    assert [(option["name"], option["default"]) for option in command_line["options"]] == [
        ("-dict", "system/setIonicRestartStateDict"),
    ]


def test_the_solvers_manifest_gives_the_prose_and_outputs_and_its_other_keys_are_left_alone(tmp_path):
    fields = read_manifest(_manifest(tmp_path, RESTART_MANIFEST), name="redistributeRestartState")
    assert set(fields) == {"description", "purpose", "example", "outputs"}
    assert fields["example"] == "redistributeRestartState -latestTime"
    assert fields["outputs"] == ("<time>/<Model>State", "processor*/<time>/<Model>State")


def test_a_time_segment_marks_an_output_written_per_instance(tmp_path):
    text = 'name = "u"\ndescription = "d"\noutputs = ["{time}/", "postProcessing/{time}/x.csv"]\n'
    assert read_manifest(_manifest(tmp_path, text), name="u")["outputs"] == ("{instance}/", "postProcessing/{instance}/x.csv")


@pytest.mark.parametrize("text, refusal", [
    ('name = "v"\ndescription = "d"\n', "the Make/files EXE rule beside it builds 'u'"),
    ('name = "u"\n', "'description' is required"),
    ('name = "u"\ndescription = "d"\npurpose = 3\n', "'purpose' must be a string"),
    ('name = "u"\ndescription = "d"\noutputs = "0/x"\n', "'outputs' must be a list"),
    ('name = "u"\ndescription = "d"\noutputs = ["/abs/x"]\n', "must stay inside the case"),
    ('name = "u"\ndescription = "d"\noutputs = ["../x"]\n', "must stay inside the case"),
    ('name = "u"\ndescription = "d"\noutputs = ["{case}/x"]\n', "placeholder other than"),
])
def test_a_malformed_field_omnid_reads_is_refused_by_name(tmp_path, text, refusal):
    with pytest.raises(ValueError, match=refusal.replace("(", r"\(")):
        read_manifest(_manifest(tmp_path, text), name="u")


def test_a_malformed_manifest_is_that_utilitys_problem_alone(tmp_path):
    _utility(tmp_path, "refine1Dgraph", REFINE_MAKE_FILES, REFINE_MAIN, manifest='name = "refine"\ndescription = "d"\n')
    root = _utility(tmp_path, "setIonicRestartState", RESTART_MAKE_FILES, RESTART_MAIN)
    utilities = repository_utilities(root)
    assert set(utilities) == {"refine1Dgraph", "setIonicRestartState"}
    broken = utilities["refine1Dgraph"]
    assert "'name' is 'refine'; the Make/files EXE rule beside it builds 'refine1Dgraph'" in broken.manifest_problem
    assert broken.command_line == {
        "options": [
            {"name": "-internalRole", "takes_value": True, "default": "-1",
             "source": "applications/utilities/refine1Dgraph/refine1Dgraph.C:12"},
            {"name": "-maxEdgeLength", "takes_value": True, "default": "3e-4",
             "source": "applications/utilities/refine1Dgraph/refine1Dgraph.C:5"},
        ],
        "standard_options": [],
        "arguments": ["input", "output"],
    }
    assert (broken.description, broken.outputs) == ("", ())
    assert utilities["setIonicRestartState"].manifest_problem == ""


def test_a_manifest_that_is_not_toml_is_that_utilitys_problem_too(tmp_path):
    root = _utility(tmp_path, "refine1Dgraph", REFINE_MAKE_FILES, REFINE_MAIN, manifest="name = \n")
    assert "cannot read the utility manifest" in repository_utilities(root)["refine1Dgraph"].manifest_problem


def test_the_openfoam_layer_hands_every_stack_the_repositorys_utilities(tmp_path):
    from types import SimpleNamespace

    from omnidriver.core.provider_stack import ProviderStack
    from omnidriver.openfoam.environment import OpenFOAMEnvironmentPlugin

    root = _utility(
        tmp_path, "redistributeRestartState",
        "redistributeRestartState.C\n\nEXE = $(FOAM_USER_APPBIN)/redistributeRestartState\n", "", RESTART_MANIFEST,
    )
    stack = ProviderStack((OpenFOAMEnvironmentPlugin(),))
    utility = stack.call("get_utilities", repository=SimpleNamespace(root=root))["redistributeRestartState"]
    assert utility.description.startswith("Move the per-cell <Model>State restart files")
