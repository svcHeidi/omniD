"""A problem's mathematics comes from a supplied cardiac-mms checkout, and agrees with that checkout's own NumPy
reference modules."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy
import pytest
import sympy

from omnidriver.verifier.convergence import exact_values, source_values
from omnidriver.verifier.mms import MMS_ROOT_ENV, MmsRootError, generate, resolve_mms_root
from omnidriver.verifier.problem import load_problem


def _refused(code: str, **call) -> str:
    with pytest.raises(MmsRootError) as caught:
        load_problem(**call)
    assert caught.value.code == code
    return str(caught.value)


def test_no_checkout_supplied_is_refused_by_name_and_says_where_to_get_one(monkeypatch):
    monkeypatch.delenv(MMS_ROOT_ENV)
    message = _refused("mms_root_not_supplied", problem_id="fda_monodomain")
    assert "--mms-root" in message and MMS_ROOT_ENV in message and "git clone --branch v1" in message


def test_a_supplied_root_beats_the_environment(mms_root, monkeypatch):
    monkeypatch.setenv(MMS_ROOT_ENV, "/nowhere")
    assert resolve_mms_root(mms_root) == mms_root
    assert load_problem("fda_monodomain", mms_root)["id"] == "fda_monodomain"
    assert "/nowhere" in _refused("mms_root_invalid", problem_id="fda_monodomain")


def test_the_environment_names_the_checkout_when_none_is_given(mms_root, monkeypatch):
    monkeypatch.setenv(MMS_ROOT_ENV, str(mms_root))
    assert resolve_mms_root(None) == mms_root


def test_a_directory_that_is_no_checkout_is_refused_naming_the_missing_generator(tmp_path):
    assert "fda_monodomain_mms.py" in _refused("mms_root_invalid", problem_id="fda_monodomain", mms_root=tmp_path)


def test_a_generator_already_imported_from_another_checkout_is_refused(mms_root, tmp_path):
    load_problem("fda_monodomain")
    (tmp_path / "fda_monodomain_mms.py").write_text("")
    message = _refused("mms_root_invalid", problem_id="fda_monodomain", mms_root=tmp_path)
    assert "already imported" in message and str(mms_root) in message


def test_the_checkout_is_on_the_path_only_while_a_generator_is_imported(mms_root):
    generate("fda_monodomain_mms", mms_root)
    assert str(mms_root) not in sys.path


def test_a_generator_without_what_the_verifier_reads_is_refused(monkeypatch):
    load_problem("fda_monodomain")
    monkeypatch.delattr(sys.modules["fda_monodomain_mms"], "ionic_rates")
    assert "ionic_rates" in _refused("mms_root_invalid", problem_id="fda_monodomain")


def test_a_conductivity_that_prints_as_another_number_is_refused(monkeypatch):
    load_problem("fda_monodomain")
    third = sympy.Rational(1, 3)
    monkeypatch.setattr(sys.modules["fda_monodomain_mms"], "SIGMA_DIAG", (third, third, third))
    assert "no decimal" in _refused("mms_root_invalid", problem_id="fda_monodomain")


def test_the_generators_eigenvalue_must_be_the_diagonal_sums_the_data_writes(monkeypatch):
    load_problem("fda_monodomain")
    monkeypatch.setattr(sys.modules["fda_monodomain_mms"], "eigenvalue", lambda d: d)
    assert "eigenvalue" in _refused("mms_root_invalid", problem_id="fda_monodomain")


def test_rotated_fields_that_are_not_the_factors_the_data_writes_are_refused(monkeypatch):
    load_problem("anisotropic_monodomain")
    module = sys.modules["rotated_monodomain_mms"]
    fields = module.fields

    def shifted(tensor):
        return {**fields(tensor), "u1": fields(tensor)["u1"] + 1}

    monkeypatch.setattr(module, "fields", shifted)
    assert "fields" in _refused("mms_root_invalid", problem_id="anisotropic_monodomain")


def test_the_conductivity_decimals_are_the_ones_the_generator_prints():
    parameters = load_problem("fda_monodomain")["parameters"]
    fda = sys.modules["fda_monodomain_mms"]
    assert [sympy.Rational(str(parameters[name])) for name in ("sigma_xx", "sigma_yy", "sigma_zz")] == list(
        fda.SIGMA_DIAG)
    assert parameters["sigma_yy"] == 0.12158542


def _reference(mms_root: Path, name: str):
    spec = importlib.util.spec_from_file_location(f"cardiac_mms_reference_{name}", mms_root / "reference" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _points(dimension: int) -> numpy.ndarray:
    return numpy.random.default_rng(11).uniform(0, 1, (8, dimension))


def _agree(actual, expected) -> None:
    expected = numpy.asarray(expected, dtype=float)
    numpy.testing.assert_allclose(actual, expected, rtol=1e-12, atol=1e-12 * max(1.0, float(numpy.abs(expected).max())))


def _reference_at(function, points: numpy.ndarray, time: float) -> numpy.ndarray:
    padded = numpy.zeros((len(points), 3))
    padded[:, :points.shape[1]] = points
    return numpy.broadcast_to(function(*padded.T, time), (len(points),))


@pytest.mark.parametrize("time", [0.0, 0.07, 0.2])
@pytest.mark.parametrize("dimension", [1, 2, 3])
def test_the_fda_exact_fields_source_and_current_agree_with_cardiac_mms_own_reference(mms_root, dimension, time):
    problem = load_problem("fda_monodomain")
    reference = _reference(mms_root, "fda_monodomain")
    points = _points(dimension)
    exact = {name: exact_values(problem, dimension, name, time, points) for name in problem["exact"]}
    for name, native in {"V": "Vm", "u1": "u1", "u2": "u2", "u3": "u3"}.items():
        _agree(exact[name], _reference_at(getattr(reference, f"{native}_d{dimension}"), points, time))
    assert source_values(problem, dimension, time, points) == [0] * len(points)
    # The cell model's current on the exact fields, with the native Beta the problem gives a solver.
    scope = {**problem["parameters"], "Beta": problem["derived"]["Beta"]["native"][str(dimension)]}
    current = [eval(problem["cell_model"]["Iion"], {"__builtins__": {}},
                    {**scope, **{name: exact[name][i] for name in exact}}) for i in range(len(points))]
    _agree(current, _reference_at(getattr(reference, f"Iion_d{dimension}"), points, time))


@pytest.mark.parametrize("time", [0.0, 0.07, 0.2])
def test_the_rotated_exact_fields_and_source_agree_with_cardiac_mms_own_reference(mms_root, time):
    problem = load_problem("anisotropic_monodomain")
    reference = _reference(mms_root, "rotated_monodomain")
    points = _points(3)
    for name, native in {"V": "Vm", "u1": "u1", "u2": "u2", "u3": "u3"}.items():
        _agree(exact_values(problem, 3, name, time, points), _reference_at(getattr(reference, native), points, time))
    _agree(source_values(problem, 3, time, points), _reference_at(reference.S, points, time))
