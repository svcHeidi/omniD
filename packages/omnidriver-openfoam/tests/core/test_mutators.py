from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

import pytest

from omnidriver.core.tutorial_records import TutorialRecordError
from omnidriver.openfoam.dictionary_reader import read_foam_entries, read_foam_entry
from omnidriver.openfoam.mutators import remove_foam_dict, update_foam_entry
from openfoam_assertions import assert_foam_entry


def assert_entry_present(testcase: unittest.TestCase, text: str, key: str, value: str) -> None:
    """Assert `key <value>;` appears in `text`, tolerant of column alignment."""
    pattern = rf"{re.escape(key)}\s+{re.escape(value)};"
    testcase.assertRegex(text, pattern)


class TestScopedMutators(unittest.TestCase):
    def test_updates_only_within_scope(self) -> None:
        text = "\n".join(
            [
                "myocardiumSolver monodomainSolver;",
                "",
                "monodomainSolverCoeffs",
                "{",
                "    ionicModel TNNP;",
                "}",
                "",
                "singleCellSolverCoeffs",
                "{",
                "    ionicModel BuenoOrovio;",
                "}",
                "",
            ]
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "electroProperties"
            path.write_text(text)

            update_foam_entry(
                path,
                "ionicModel",
                "Gaur",
                scope="singleCellSolverCoeffs",
            )

            assert_foam_entry(
                path, "ionicModel", "TNNP", scope="monodomainSolverCoeffs"
            )
            assert_foam_entry(
                path, "ionicModel", "Gaur", scope="singleCellSolverCoeffs"
            )

    def test_nested_scope_path(self) -> None:
        text = "\n".join(
            [
                "outer",
                "{",
                "    inner",
                "    {",
                "        target 1;",
                "    }",
                "}",
                "",
            ]
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "dict"
            path.write_text(text)

            update_foam_entry(path, "target", 2, scope=("outer", "inner"))
            assert_foam_entry(path, "target", "2", scope=("outer", "inner"))

    def test_quoted_regex_style_scope_name_is_matched(self) -> None:
        # OpenFOAM's fvSolution commonly names a solver block with a quoted
        # alternation, e.g. "phiE|phiEFinal|phiI|phiIFinal" { ... }; a
        # trailing \b would not match here since both characters around the
        # closing quote are non-word.
        text = "\n".join(
            [
                "solvers",
                "{",
                '    "phiE|phiEFinal|phiI|phiIFinal"',
                "    {",
                "        tolerance 1e-06;",
                "    }",
                "}",
                "",
            ]
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "fvSolution"
            path.write_text(text)

            update_foam_entry(
                path, "tolerance", 1e-15,
                scope=("solvers", '"phiE|phiEFinal|phiI|phiIFinal"'),
            )
            self.assertIn("tolerance    1e-15;", path.read_text())

    def test_missing_scope_raises(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "dict"
            path.write_text("a { b 1; }\n")

            with self.assertRaises(KeyError):
                update_foam_entry(path, "b", 2, scope="missing")

    def test_falls_back_for_c_style_comments(self) -> None:
        """A ``/* ... { ... */`` block comment's literal brace defeats tier
        1's comment-unaware brace counting; the foamlib tier picks it up."""
        text = "\n".join(
            [
                "someDict",
                "{",
                "    /* This is a block comment with a brace { inside it */",
                "    value 1;",
                "}",
                "",
            ]
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "dict"
            path.write_text(text)

            update_foam_entry(path, "value", 2, scope="someDict")

            updated = path.read_text()
            self.assertIn("value    2;", updated)
            self.assertIn("a brace { inside it", updated)

    def test_remove_foam_dict_removes_nested_dictionary(self) -> None:
        text = "\n".join(
            [
                "outer",
                "{",
                "    keep 1;",
                "    removeMe",
                "    {",
                "        nested",
                "        {",
                "            value 1;",
                "        }",
                "    }",
                "    after 2;",
                "}",
                "",
            ]
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "dict"
            path.write_text(text)

            remove_foam_dict(path, "removeMe", scope="outer")

            updated = path.read_text()
            assert_entry_present(self, updated, "keep", "1")
            assert_entry_present(self, updated, "after", "2")
            self.assertNotIn("removeMe", updated)
            self.assertNotIn("value 1;", updated)

    def test_remove_foam_dict_missing_ok_tolerates_absent_scope(
        self,
    ) -> None:
        # missing_ok must also cover the scope itself being absent, not just
        # dict_name being absent within an existing scope.
        text = "\n".join(
            [
                "outer",
                "{",
                "    keep 1;",
                "}",
                "",
            ]
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "dict"
            path.write_text(text)

            remove_foam_dict(
                path,
                "xMin",
                scope=["outer", "neverExisted"],
                missing_ok=True,
            )

            self.assertEqual(path.read_text(), text)

            with self.assertRaises(KeyError):
                remove_foam_dict(
                    path,
                    "xMin",
                    scope=["outer", "neverExisted"],
                    missing_ok=False,
                )


class TestScopeDoesNotDescendIntoNestedDicts(unittest.TestCase):
    """A scope names one dictionary, not that dictionary and everything
    under it: resolving a scope to a line span and scanning it without a
    depth check would otherwise match keys belonging to nested
    sub-dictionaries too."""

    NESTED = "\n".join(
        [
            "monodomainSolverCoeffs",
            "{",
            "    ionicModel TNNP;",
            "    externalStimulus",
            "    {",
            "        stimulusIntensity 50000;",
            "    }",
            "}",
            "",
        ]
    )

    def _write(self, temp_dir: str) -> Path:
        path = Path(temp_dir) / "electroProperties"
        path.write_text(self.NESTED)
        return path

    def test_read_scoped_to_parent_ignores_nested_key(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = self._write(temp_dir)

            # stimulusIntensity is a child of externalStimulus, NOT of
            # monodomainSolverCoeffs -- so this scope has no such key.
            self.assertIsNone(
                read_foam_entry(
                    path, "stimulusIntensity", scope="monodomainSolverCoeffs"
                )
            )

    def test_write_scoped_to_parent_refuses_nested_key(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = self._write(temp_dir)

            with self.assertRaises(KeyError):
                update_foam_entry(
                    path, "stimulusIntensity", 99999, scope="monodomainSolverCoeffs"
                )

            # and the nested value must be left untouched
            self.assertIn("stimulusIntensity 50000;", path.read_text())

    def test_direct_child_of_scope_still_resolves(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = self._write(temp_dir)

            self.assertEqual(
                read_foam_entry(path, "ionicModel", scope="monodomainSolverCoeffs"),
                "TNNP",
            )
            update_foam_entry(
                path, "ionicModel", "Gaur", scope="monodomainSolverCoeffs"
            )
            self.assertIn("ionicModel    Gaur;", path.read_text())

    GRANDCHILD = "\n".join(
        [
            "monodomainSolverCoeffs",
            "{",
            "    outputVariables",
            "    {",
            "        ionic",
            "        {",
            "            export (Vm Jsi);",
            "        }",
            "    }",
            "}",
            "",
        ]
    )

    def test_scope_path_may_not_skip_an_intermediate_dict(self) -> None:
        # 'ionic' is a grandchild of monodomainSolverCoeffs, reachable only
        # through outputVariables -- a scope path that omits that level names
        # a dictionary which does not exist.
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "electroProperties"
            path.write_text(self.GRANDCHILD)
            skipping = ["monodomainSolverCoeffs", "ionic"]

            self.assertIsNone(read_foam_entry(path, "export", scope=skipping))
            with self.assertRaises(KeyError):
                update_foam_entry(path, "export", "(Vm)", scope=skipping)

            # the fully-qualified path still works
            full = ["monodomainSolverCoeffs", "outputVariables", "ionic"]
            self.assertEqual(read_foam_entry(path, "export", scope=full), "(Vm Jsi)")

    def test_nested_key_still_reachable_via_full_scope_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = self._write(temp_dir)
            scope = ["monodomainSolverCoeffs", "externalStimulus"]

            self.assertEqual(
                read_foam_entry(path, "stimulusIntensity", scope=scope), "50000"
            )
            update_foam_entry(path, "stimulusIntensity", 75000, scope=scope)
            self.assertIn("stimulusIntensity    75000;", path.read_text())


class TestReadFoamEntryIsEnvironmentIndependent(unittest.TestCase):
    """Reading a dict must not depend on whether OpenFOAM is sourced:
    foamDictionary would respell values (``0.0`` -> ``0``) and evaluate
    ``#calc``/``#codeStream`` entries, neither acceptable for a read."""

    def test_returns_the_literal_spelling_from_the_file(self) -> None:
        text = "\n".join(
            [
                "coeffs",
                "{",
                "    activationThreshold 0.0;",
                "    stimulusLocationMin (0 0 5.5e-3);",
                "    initialODEStep 1e-6;",
                "}",
                "",
            ]
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "electroProperties"
            path.write_text(text)

            self.assertEqual(
                read_foam_entry(path, "activationThreshold", scope="coeffs"), "0.0"
            )
            self.assertEqual(
                read_foam_entry(path, "stimulusLocationMin", scope="coeffs"),
                "(0 0 5.5e-3)",
            )
            self.assertEqual(
                read_foam_entry(path, "initialODEStep", scope="coeffs"), "1e-6"
            )

    def test_resolves_a_scope_written_as_an_inline_block(self) -> None:
        # `solvers { V { tolerance 1e-5; } }` is legal OpenFOAM, and the
        # line-based scope machinery must not resolve it to a degenerate range.
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "fvSolution"
            path.write_text(
                "solvers { V { tolerance 1e-5; } p { tolerance 1e-7; } }\n"
            )

            self.assertEqual(
                read_foam_entry(path, "tolerance", scope=["solvers", "V"]), "1e-5"
            )
            self.assertEqual(
                read_foam_entry(path, "tolerance", scope=["solvers", "p"]), "1e-7"
            )

    def test_writes_into_a_scope_written_as_an_inline_block(self) -> None:
        # The read path handles inline blocks; the write path indexes real
        # lines, so it must splice the new entry back into the original line
        # rather than reformat the file -- minimal-diff writing is a property
        # of the Python writer alone.
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "fvSolution"
            path.write_text(
                "solvers { V { tolerance 1e-5; } p { tolerance 1e-7; } }\n"
            )

            update_foam_entry(
                path, "tolerance", "1e-9", scope=["solvers", "V"]
            )

            self.assertEqual(
                read_foam_entry(path, "tolerance", scope=["solvers", "V"]), "1e-9"
            )
            # the sibling block must be untouched, and the file must still be
            # one line -- no wholesale reformat
            self.assertEqual(
                read_foam_entry(path, "tolerance", scope=["solvers", "p"]), "1e-7"
            )
            self.assertEqual(len(path.read_text().splitlines()), 1)

    def test_does_not_evaluate_dictionary_directives(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "testDict"
            path.write_text('a #calc "3.0 * 7.0";\n')

            # The literal entry, never the evaluated 21.
            self.assertEqual(read_foam_entry(path, "a"), '#calc "3.0 * 7.0"')


class TestUpdateFoamEntryUsesLineTier(unittest.TestCase):
    """update_foam_entry runs the line-based tier 1 unconditionally."""

    def test_updates_an_existing_scalar_entry(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "controlDict"
            path.write_text("deltaT 1e-06;\n")

            update_foam_entry(path, "deltaT", 0.0001)

            self.assertIn("deltaT    0.0001;", path.read_text())


def test_update_foam_entry_falls_back_for_brace_in_quoted_string(tmp_path):
    """A brace inside a quoted value defeats tier 1's brace counting; the
    foamlib tier must pick it up."""
    path = tmp_path / "d"
    path.write_text(
        "FoamFile { version 2.0; class dictionary; object d; }\n"
        'note  "a value with { an unbalanced brace";\n'
        "solvers\n{\n    Vm { tolerance 1e-11; }\n}\n"
    )
    update_foam_entry(path, "tolerance", 1e-12, scope=["solvers", "Vm"])
    text = path.read_text()
    assert "1e-12" in text
    assert 'note  "a value with { an unbalanced brace";' in text


def test_remove_foam_dict_falls_back_for_brace_in_quoted_string(tmp_path):
    """Same defeats-the-scanner fixture as the update_foam_entry test above,
    for remove_foam_dict's own early _resolve_search_region call."""
    path = tmp_path / "d"
    path.write_text(
        "FoamFile { version 2.0; class dictionary; object d; }\n"
        'note  "a value with { an unbalanced brace";\n'
        "solvers\n{\n    Vm { tolerance 1e-11; }\n}\n"
    )
    remove_foam_dict(path, "Vm", scope=["solvers"])
    text = path.read_text()
    assert "Vm" not in text
    assert 'note  "a value with { an unbalanced brace";' in text


def test_remove_foam_dict_falls_back_when_name_matches_a_scalar_entry(tmp_path):
    """remove_foam_dict must handle a name that's a scalar (`xMin -1.0;`),
    not a `{ ... }` block."""
    path = tmp_path / "d"
    path.write_text(
        "FoamFile { version 2.0; class dictionary; object d; }\n"
        "groundPatches\n{\n    xMin -1.0;\n    yMin 0.0;\n}\n"
    )
    remove_foam_dict(path, "xMin", scope=["groundPatches"])
    text = path.read_text()
    assert "xMin" not in text
    assert "yMin 0.0;" in text


def test_remove_foam_dict_missing_ok_still_uses_fallback(tmp_path):
    """missing_ok=True must not disable the foamlib fallback entirely: a
    target the line scanner can't parse but that genuinely exists must
    still be removed, not silently skipped."""
    path = tmp_path / "d"
    path.write_text(
        "FoamFile { version 2.0; class dictionary; object d; }\n"
        'note  "a value with { an unbalanced brace";\n'
        "solvers\n{\n    Vm { tolerance 1e-11; }\n}\n"
    )
    remove_foam_dict(path, "Vm", scope=["solvers"], missing_ok=True)
    text = path.read_text()
    assert "Vm" not in text
    assert 'note  "a value with { an unbalanced brace";' in text


def test_scope_resolution_does_not_treat_a_scalar_entry_as_a_block(tmp_path):
    """A scalar entry sharing a scope name must not be silently treated as
    a block by walking forward into an unrelated sibling's braces."""
    path = tmp_path / "d"
    path.write_text(
        "FoamFile { version 2.0; class dictionary; object d; }\n"
        "outer\n{\n"
        "    Vm 5;\n"
        "    unrelatedBlock\n    {\n        tolerance 1e-9;\n    }\n"
        "}\n"
    )
    assert read_foam_entry(path, "tolerance", scope=["outer", "Vm"]) is None


REGEX_KEYED = (
    "FoamFile { version 2.0; class dictionary; object fvSolution; }\n"
    "solvers\n"
    "{\n"
    '    "Vm|VmFinal|u|uFinal"\n'
    "    {\n"
    "        solver          PCG;\n"
    "        tolerance       1e-11;\n"
    "    }\n"
    '    "psi|psiFinal"\n'
    "    {\n"
    "        solver          PCG;\n"
    "        tolerance       1e-11;\n"
    "    }\n"
    "}\n"
)


def test_regex_key_resolves_member_name(tmp_path):
    path = tmp_path / "fvSolution"
    path.write_text(REGEX_KEYED)
    assert read_foam_entry(path, "tolerance", scope=["solvers", "Vm"]) == "1e-11"


def test_regex_key_write_targets_the_matching_block(tmp_path):
    path = tmp_path / "fvSolution"
    path.write_text(REGEX_KEYED)
    update_foam_entry(path, "tolerance", 1e-12, scope=["solvers", "psi"])
    text = path.read_text()
    assert text.count("1e-12") == 1
    assert text.index("1e-12") > text.index('"psi|psiFinal"')


def test_literal_key_wins_over_pattern(tmp_path):
    path = tmp_path / "fvSolution"
    path.write_text(
        "FoamFile { version 2.0; class dictionary; object fvSolution; }\n"
        "solvers\n{\n"
        '    "Vm|psi" { tolerance 1e-11; }\n'
        "    Vm       { tolerance 1e-09; }\n"
        "}\n"
    )
    assert read_foam_entry(path, "tolerance", scope=["solvers", "Vm"]) == "1e-09"


def test_last_declared_pattern_wins(tmp_path):
    path = tmp_path / "fvSolution"
    path.write_text(
        "FoamFile { version 2.0; class dictionary; object fvSolution; }\n"
        "solvers\n{\n"
        '    "V.*"  { tolerance 1e-11; }\n'
        '    "Vm.*" { tolerance 1e-09; }\n'
        "}\n"
    )
    assert read_foam_entry(path, "tolerance", scope=["solvers", "Vm"]) == "1e-09"


def test_name_matching_no_pattern_still_fails_closed(tmp_path):
    path = tmp_path / "fvSolution"
    path.write_text(REGEX_KEYED)
    assert read_foam_entry(path, "tolerance", scope=["solvers", "nope"]) is None


#: cardiacFOAM's tutorials/manufacturedSolutions/bidomain/system/fvSchemes, verbatim.
_BIDOMAIN_FV_SCHEMES = Path(__file__).parent / "fixtures" / "fvSchemes.manufacturedBidomain"


def test_a_quoted_key_whose_literal_twin_the_scope_holds_is_refused_not_appended(tmp_path):
    path = tmp_path / "fvSchemes"
    path.write_bytes(_BIDOMAIN_FV_SCHEMES.read_bytes())
    with pytest.raises(TutorialRecordError) as refused:
        update_foam_entry(path, '"ddt(Vm)"', "Euler", scope=["ddtSchemes"], add_if_missing=True)
    assert refused.value.code == "shadowed_key"
    assert "ddt(Vm)" in str(refused.value)
    assert path.read_bytes() == _BIDOMAIN_FV_SCHEMES.read_bytes()


def test_the_unquoted_key_replaces_the_entry_in_place(tmp_path):
    path = tmp_path / "fvSchemes"
    path.write_bytes(_BIDOMAIN_FV_SCHEMES.read_bytes())
    update_foam_entry(path, "ddt(Vm)", "Euler", scope=["ddtSchemes"], add_if_missing=True)
    assert read_foam_entry(path, "ddt(Vm)", scope=["ddtSchemes"]) == "Euler"
    assert path.read_text().count("ddt(Vm)") == 1


def test_a_quoted_pattern_beside_a_literal_it_does_not_spell_is_still_written(tmp_path):
    path = tmp_path / "fvSchemes"
    path.write_bytes(_BIDOMAIN_FV_SCHEMES.read_bytes())
    update_foam_entry(path, "div(phi)", "Gauss upwind", scope=["divSchemes"], add_if_missing=True)
    update_foam_entry(path, '"div\\(.*\\)"', "Gauss linear", scope=["divSchemes"], add_if_missing=True)
    assert read_foam_entry(path, '"div\\(.*\\)"', scope=["divSchemes"]).split() == ["Gauss", "linear"]
    assert read_foam_entry(path, "div(phi)", scope=["divSchemes"]).split() == ["Gauss", "upwind"]


def test_a_quoted_pattern_that_can_match_only_its_literal_twin_is_refused(tmp_path):
    path = tmp_path / "fvSchemes"
    path.write_bytes(_BIDOMAIN_FV_SCHEMES.read_bytes())
    update_foam_entry(path, "div(phi)", "Gauss upwind", scope=["divSchemes"], add_if_missing=True)
    with pytest.raises(TutorialRecordError) as refused:
        update_foam_entry(path, '"div\\(phi\\)"', "Gauss linear", scope=["divSchemes"], add_if_missing=True)
    assert refused.value.code == "shadowed_key" and "div(phi) unquoted" in str(refused.value)


def test_a_quoted_scope_segment_whose_unquoted_block_the_dictionary_holds_is_refused(tmp_path):
    path = tmp_path / "fvSolution"
    path.write_text(
        "FoamFile { version 2.0; class dictionary; object fvSolution; }\n"
        "solvers\n{\n    Vm\n    {\n        tolerance 1e-11;\n    }\n}\n"
    )
    before = path.read_text()
    with pytest.raises(TutorialRecordError) as refused:
        update_foam_entry(path, "tolerance", 1e-12, scope=["solvers", '"Vm"'], add_if_missing=True)
    assert refused.value.code == "shadowed_key"
    assert path.read_text() == before


_SINGLE_PATTERN_BLOCK = (
    "FoamFile { version 2.0; class dictionary; object fvSolution; }\n"
    "solvers\n{\n"
    '    "Vm|VmFinal"\n    {\n        tolerance 1e-11;\n    }\n'
    "}\n"
)


def test_remove_foam_dict_resolves_a_pattern_keyed_member(tmp_path):
    """remove_foam_dict's own separate scan for the dict being removed must
    also resolve quoted-regex headers, like _find_dict_block_bounds does
    for scope-path segments."""
    path = tmp_path / "fvSolution"
    path.write_text(_SINGLE_PATTERN_BLOCK)
    remove_foam_dict(path, "Vm", scope=["solvers"])
    text = path.read_text()
    assert "Vm|VmFinal" not in text
    assert "tolerance" not in text


@pytest.mark.parametrize(
    "payload",
    [
        "1e-6;  rogue  1",
        '#calc "2*3"',
        "#codeStream { code #{ os << 1; #}; }",
        "0.3;\n    endTime 99",
    ],
)
def test_update_foam_entry_rejects_injected_value(tmp_path, payload):
    path = tmp_path / "controlDict"
    path.write_text(
        "FoamFile { version 2.0; class dictionary; object controlDict; }\n"
        "deltaT 1e-06;\n"
    )
    original = path.read_text()
    with pytest.raises(ValueError):
        update_foam_entry(path, "deltaT", payload)
    assert path.read_text() == original


def test_update_foam_entry_still_accepts_ordinary_values(tmp_path):
    path = tmp_path / "controlDict"
    path.write_text(
        "FoamFile { version 2.0; class dictionary; object controlDict; }\n"
        "deltaT 1e-06;\n"
    )
    update_foam_entry(path, "deltaT", "5e-06")
    assert "5e-06" in path.read_text()


class TestReadFoamEntry(unittest.TestCase):
    """read_foam_entry returns the raw value string for a key, or None."""

    def test_reads_top_level_key(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "f"
            p.write_text("myocardiumSolver monodomainSolver;\n")
            result = read_foam_entry(p, "myocardiumSolver")
            self.assertEqual(result, "monodomainSolver")

    def test_reads_scoped_key(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "f"
            p.write_text(
                "myocardiumSolver monodomainSolver;\n"
                "monodomainSolverCoeffs\n"
                "{\n"
                "    ionicModel TNNP;\n"
                "    solutionAlgorithm implicit;\n"
                "}\n"
            )
            result = read_foam_entry(p, "ionicModel", scope="monodomainSolverCoeffs")
            self.assertEqual(result, "TNNP")

    def test_reads_nested_scope_key(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "f"
            p.write_text(
                "singleCellSolverCoeffs\n"
                "{\n"
                "    singleCellStimulus\n"
                "    {\n"
                "        stim_amplitude 60;\n"
                "    }\n"
                "}\n"
            )
            result = read_foam_entry(
                p, "stim_amplitude",
                scope=["singleCellSolverCoeffs", "singleCellStimulus"],
            )
            self.assertEqual(result, "60")

    def test_missing_key_returns_none(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "f"
            p.write_text("myocardiumSolver monodomainSolver;\n")
            result = read_foam_entry(p, "notAKey")
            self.assertIsNone(result)

    def test_missing_scope_returns_none(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "f"
            p.write_text("myocardiumSolver monodomainSolver;\n")
            result = read_foam_entry(p, "ionicModel", scope="noSuchBlock")
            self.assertIsNone(result)

    def test_strips_inline_comment_from_value(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "f"
            p.write_text("solutionAlgorithm implicit; // time discretisation\n")
            result = read_foam_entry(p, "solutionAlgorithm")
            self.assertEqual(result, "implicit")

    def test_nonexistent_file_returns_none(self) -> None:
        result = read_foam_entry(Path("/no/such/file"), "key")
        self.assertIsNone(result)


def test_read_foam_entries_takes_every_top_level_key_in_one_pass(tmp_path):
    """A sub-dictionary's keys, comments, a directive and a uniform list's braces do not count as top-level entries."""
    path = tmp_path / "graph"
    path.write_text(
        "FoamFile { version 2.0; object graph; }\n"
        "#include \"other\"\n"
        "rootNode\n0;\n"
        "// pvjNodes (9);\n"
        "pvjNodes /* the junctions */ (5 10);\n"
        "pvjResistances 2{100};\n"
        "pointFields { label { rootNode 7; } }\n"
        "conductionEdges\n2\n(\n4(0 1 0.1 1)\n4(1 2 0.1 1)\n);\n"
    )
    found = read_foam_entries(path, ("rootNode", "pvjNodes", "pvjResistances", "conductionEdges", "points", "pointFields"))
    assert {key: " ".join(value.split()) for key, value in found.items()} == {
        "rootNode": "0", "pvjNodes": "(5 10)", "pvjResistances": "2{100}",
        "conductionEdges": "2 ( 4(0 1 0.1 1) 4(1 2 0.1 1) )",
    }
    for key in ("rootNode", "pvjNodes", "conductionEdges"):
        assert read_foam_entry(path, key).split() == found[key].split()


# From cardiacFOAM's leadFieldECG/sphericalShell system/blockMeshDict, with its banner comment.
_EVAL_BLOCK_MESH_DICT = """\
/*--------------------------------*- C++ -*----------------------------------*\\
| =========                 |                                                 |
\\*---------------------------------------------------------------------------*/
N   12;
#includeIfPresent "<case>/local/mesh"

r1  0.5;

k   #eval{ round($N/4) };
nt  #eval{ 3*$k };
nP  #eval{ 2*$k };
nM  $nP;
"""


def test_an_entry_in_a_file_foamlib_cannot_decode_is_spliced_in_place(tmp_path):
    """foamlib decodes no ``#eval`` line, which OpenFOAM expands itself; the entry beside it is still written."""
    path = tmp_path / "blockMeshDict"
    path.write_text(_EVAL_BLOCK_MESH_DICT)
    update_foam_entry(path, "N", 16)
    assert path.read_text() == _EVAL_BLOCK_MESH_DICT.replace("N   12;", "N    16;")
    with pytest.raises(ValueError):
        update_foam_entry(path, "notThere", 1)
