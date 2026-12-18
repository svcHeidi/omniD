"""A record with a case signature finds its case by physics; its path is a hint."""
from __future__ import annotations

import copy
import dataclasses
import json
import pickle
from pathlib import Path

import pytest

from omnidriver.core.case_signature import resolve_record_case
from omnidriver.core.introspection import describe_entry
from omnidriver.core.plugin_interface import ConfigValueUndetermined, driver_context
from omnidriver.core.repository import Repository
from omnidriver.core.plugin_profile import CaseFileRule
from omnidriver.core.strict_planning import strict_plan
from omnidriver.core.tutorial_records import (
    ABSENT, PRESENT, CaseSignature, RecordInput, TutorialRecord, TutorialRecordError, WorkflowStep,
)

from plugins.toy import ToyProvider, ToyStack, _profile

_SIGNATURE = CaseSignature(
    selections={"constant/model.json:solver": "wave", "constant/model.json:scheme.type": ("upwind", "central")},
)


def _record(hint: str | None, signature: CaseSignature = _SIGNATURE) -> TutorialRecord:
    return TutorialRecord(
        name="signed", native_case_relpath=hint, signature=signature,
        workflow_steps=(WorkflowStep(
            step_id="solve", command=("touch", "solved.marker"), consumes=("constant/model.json",),
            produces=("solved.marker",),
        ),),
    )


class _Signed(ToyStack):
    RECORDS = {"signed": _record("old/place")}


class _SignedWithRegression(_Signed):
    RECORDS = {"signed": _record("old/place", CaseSignature(selections={"constant/model.json:solver": "wave"}, regression=True))}

    def get_profile(self):
        return _profile(self, (CaseFileRule(
            path="regression/run.sh", kind="case_script", role="case.regression_test", required="conditional",
        ),))


def _case(root: Path, relpath: str, solver: str = "wave", scheme: str = "upwind") -> Path:
    case = root / relpath
    (case / "constant").mkdir(parents=True)
    (case / "constant" / "model.json").write_text(json.dumps({"solver": solver, "scheme": {"type": scheme}}))
    return case


def _resolve(provider, root: Path, record: TutorialRecord | None = None, repository: Repository | None = None):
    context = dataclasses.replace(driver_context(provider, source="test:case-signature"), repository=repository)
    return resolve_record_case(record or provider.RECORDS["signed"], root, driver_context=context)


def _refusal(
    provider, root: Path, record: TutorialRecord | None = None, repository: Repository | None = None,
) -> TutorialRecordError:
    with pytest.raises(TutorialRecordError) as caught:
        _resolve(provider, root, record, repository)
    return caught.value


def test_a_hinted_case_whose_physics_matches_is_used(tmp_path):
    _case(tmp_path, "old/place")
    _case(tmp_path, "elsewhere")
    record, resolution = _resolve(_Signed(), tmp_path)
    assert record.native_case_relpath == "old/place"
    assert resolution["by"] == "hint" and resolution["path"] == "old/place"


def test_a_moved_case_is_found_by_its_physics_and_its_new_path_reported(tmp_path):
    _case(tmp_path, "new/place", scheme="central")
    _case(tmp_path, "other", solver="heat")
    record, resolution = _resolve(_Signed(), tmp_path)
    assert record.native_case_relpath == "new/place"
    assert resolution == {
        "by": "signature", "path": "new/place", "hint": "old/place", "signature": _SIGNATURE.to_json(),
        "unchecked": [],
    }


def test_an_input_that_is_the_records_own_case_moves_with_it(tmp_path):
    _case(tmp_path, "new/place")
    own = RecordInput(name="own", files=(("constant/model.json", "constant/own.json"),), native_relpath="old/place")
    shared = RecordInput(name="shared", files=(("mesh.json", "constant/mesh.json"),), native_relpath="shared/mesh")
    solve = WorkflowStep(
        step_id="solve", command=("touch", "solved.marker"),
        consumes=("constant/model.json", "constant/own.json", "constant/mesh.json"), produces=("solved.marker",),
    )
    record = dataclasses.replace(_record("old/place"), inputs=(own, shared), workflow_steps=(solve,))
    resolved, resolution = _resolve(_Signed(), tmp_path, record)
    assert resolution["by"] == "signature"
    assert {item.name: item.native_relpath for item in resolved.inputs} == {"own": "new/place", "shared": "shared/mesh"}


def test_a_record_with_no_hint_is_found_by_its_physics(tmp_path):
    _case(tmp_path, "somewhere")
    record, resolution = _resolve(_Signed(), tmp_path, _record(None))
    assert record.native_case_relpath == "somewhere" and resolution["hint"] is None


def test_a_hinted_case_whose_physics_differs_is_refused_naming_what_differs(tmp_path):
    _case(tmp_path, "old/place", solver="heat")
    _case(tmp_path, "new/place")
    refused = _refusal(_Signed(), tmp_path)
    assert refused.code == "record_case_differs"
    detail = refused.diagnostics[0].detail
    assert detail["differs"] == ["constant/model.json:solver"]
    assert detail["declares"]["constant/model.json:solver"] == "heat"
    assert detail["matching_elsewhere"] == ["new/place"]


def test_no_matching_case_is_refused_listing_what_each_candidate_declares(tmp_path):
    _case(tmp_path, "a", solver="heat")
    _case(tmp_path, "b", scheme="spectral")
    refused = _refusal(_Signed(), tmp_path)
    assert refused.code == "record_case_not_found"
    candidates = refused.diagnostics[0].detail["candidates"]
    assert [item["path"] for item in candidates] == ["a", "b"]
    assert candidates[1]["declares"]["constant/model.json:scheme.type"] == "spectral"


def test_several_matching_cases_are_refused_never_guessed(tmp_path):
    _case(tmp_path, "a")
    _case(tmp_path, "b", scheme="central")
    refused = _refusal(_Signed(), tmp_path)
    assert refused.code == "record_case_ambiguous"
    assert [item["path"] for item in refused.diagnostics[0].detail["candidates"]] == ["a", "b"]


def test_a_hidden_directory_is_no_candidate(tmp_path):
    _case(tmp_path, "new/place")
    _case(tmp_path, ".git/copy")
    record, _ = _resolve(_Signed(), tmp_path)
    assert record.native_case_relpath == "new/place"


def test_a_signature_asking_for_the_regression_script_matches_only_a_case_carrying_it(tmp_path):
    _case(tmp_path, "without")
    with_script = _case(tmp_path, "with")
    (with_script / "regression").mkdir()
    (with_script / "regression" / "run.sh").write_text("true\n")
    record, resolution = _resolve(_SignedWithRegression(), tmp_path)
    assert record.native_case_relpath == "with" and resolution["signature"]["regression"] is True


_WITH_DOCUMENT = dataclasses.replace(_SIGNATURE, documents=("system/extraDict",))


def test_a_signature_naming_a_document_matches_only_a_case_holding_it(tmp_path):
    _case(tmp_path, "without", scheme="central")
    with_document = _case(tmp_path, "with")
    (with_document / "system").mkdir()
    (with_document / "system" / "extraDict").write_text("{}\n")
    record, resolution = _resolve(_Signed(), tmp_path, _record("old/place", _WITH_DOCUMENT))
    assert record.native_case_relpath == "with"
    assert resolution["signature"]["documents"] == ["system/extraDict"]


def test_a_hinted_case_missing_a_signature_document_is_refused_naming_it(tmp_path):
    _case(tmp_path, "old/place")
    refused = _refusal(_Signed(), tmp_path, _record("old/place", _WITH_DOCUMENT))
    assert refused.code == "record_case_differs"
    detail = refused.diagnostics[0].detail
    assert detail["differs"] == ["system/extraDict"] and detail["declares"]["system/extraDict"] is False


def test_a_case_missing_a_signature_document_is_still_listed_as_a_near_miss(tmp_path):
    _case(tmp_path, "a")
    refused = _refusal(_Signed(), tmp_path, _record("old/place", _WITH_DOCUMENT))
    assert refused.code == "record_case_not_found"
    assert refused.diagnostics[0].detail["candidates"] == [{
        "path": "a",
        "declares": {
            "constant/model.json:solver": "wave", "constant/model.json:scheme.type": "upwind",
            "system/extraDict": False,
        },
        "differs": ["system/extraDict"],
    }]


@pytest.mark.parametrize("documents", [
    "system/extraDict", ("",), ("../outside",), ("/absolute",), (1,), ("constant/model.json",), ("a", "a"),
])
def test_malformed_signature_documents_are_refused(documents):
    with pytest.raises(TutorialRecordError):
        CaseSignature(selections={"constant/model.json:solver": "wave"}, documents=documents)


def test_a_stack_with_no_reader_cannot_resolve_a_signed_record(tmp_path):
    _case(tmp_path, "old/place")
    provider = ToyProvider(tutorial_records={"signed": _record("old/place")})
    context = driver_context(provider, source="test:case-signature")
    with pytest.raises(TutorialRecordError) as caught:
        resolve_record_case(_record("old/place"), tmp_path, driver_context=context)
    assert caught.value.code == "record_case_unreadable"


def test_a_record_with_no_signature_is_taken_at_its_path(tmp_path):
    record = TutorialRecord(name="plain", native_case_relpath="anywhere", workflow_steps=())
    resolved, resolution = _resolve(_Signed(), tmp_path, record)
    assert resolved is record and resolution == {"by": "path", "path": "anywhere"}


@pytest.mark.parametrize("selections", [
    {}, {"no-separator": "x"}, {"doc:": "x"}, {"doc:a..b": "x"}, {"../doc:key": "x"}, {"doc:key": ""}, {"doc:key": ()},
    {"doc:key": 1.5}, {"doc:key": (ABSENT, "")}, {"doc:key": None},
])
def test_a_malformed_signature_is_refused(selections):
    with pytest.raises(TutorialRecordError):
        CaseSignature(selections=selections)


def test_a_record_needs_a_hint_or_a_signature():
    with pytest.raises(TutorialRecordError, match="native_case_relpath or a signature"):
        TutorialRecord(name="nowhere", native_case_relpath=None, workflow_steps=())


def test_describe_and_plan_report_where_the_case_was_found(tmp_path):
    cases_root = tmp_path / "cases"
    _case(cases_root, "new/place")
    context = driver_context(_Signed(), source="test:case-signature")
    described = describe_entry("signed", overrides={"cases_root": str(cases_root)}, driver_context=context)
    assert described["entry"]["entry_path"] == "new/place"
    assert described["entry"]["case_resolution"]["by"] == "signature"
    assert described["entry"]["case_resolution"]["signature"]["documents"] == []

    report = strict_plan(
        "signed", overrides={"cases_root": str(cases_root)}, driver_context=context, scratch_root=tmp_path / "scratch",
    )
    assert report.resolved_entry["entry_path"] == "new/place"
    assert report.resolved_entry["case_resolution"]["hint"] == "old/place"
    assert report.run_document.resolvedEntry["caseResolution"]["path"] == "new/place"
    moved = [d for d in report.to_json()["workflow_diagnostics"] if d["code"] == "record_case_found_by_signature"]
    assert [d["level"] for d in moved] == ["info"]


_ABSENT_OR_OFF = CaseSignature(selections={
    "constant/model.json:solver": "wave", "constant/model.json:verifier": (ABSENT, "off"),
    "constant/model.json:network": ABSENT,
})


def _set(case: Path, **keys) -> None:
    model = case / "constant" / "model.json"
    model.write_text(json.dumps({**json.loads(model.read_text()), **keys}))


def test_absent_matches_a_key_the_case_does_not_set_and_an_alternative_one_it_sets(tmp_path):
    _case(tmp_path, "a")
    _set(_case(tmp_path, "b"), verifier="off")
    _set(_case(tmp_path, "c"), verifier="exact")
    _set(_case(tmp_path, "d"), network={"graph": "tree"})
    refused = _refusal(_Signed(), tmp_path, _record("old/place", _ABSENT_OR_OFF))
    assert refused.code == "record_case_ambiguous"
    candidates = refused.diagnostics[0].detail["candidates"]
    assert [item["path"] for item in candidates] == ["a", "b"]
    assert candidates[0]["declares"] == {
        "constant/model.json:solver": "wave", "constant/model.json:verifier": "absent",
        "constant/model.json:network": "absent",
    }


def test_a_case_setting_a_key_the_signature_wants_absent_differs_and_says_present(tmp_path):
    _set(_case(tmp_path, "old/place"), verifier="exact", network={"graph": "tree"})
    detail = _refusal(_Signed(), tmp_path, _record("old/place", _ABSENT_OR_OFF)).diagnostics[0].detail
    assert detail["differs"] == ["constant/model.json:verifier", "constant/model.json:network"]
    assert detail["declares"]["constant/model.json:verifier"] == "exact"
    assert detail["declares"]["constant/model.json:network"] == "present"


def test_a_missing_document_is_no_absence(tmp_path):
    (tmp_path / "old" / "place").mkdir(parents=True)
    signature = CaseSignature(selections={"constant/model.json:network": ABSENT})
    detail = _refusal(_Signed(), tmp_path, _record("old/place", signature)).diagnostics[0].detail
    assert detail["differs"] == ["constant/model.json:network"]
    assert detail["declares"] == {"constant/model.json:network": None}


def test_a_document_the_reader_refuses_is_unreadable_never_absent(tmp_path):
    case = _case(tmp_path, "old/place")
    (case / "constant" / "model.json").write_text("{ not json")
    refused = _refusal(_Signed(), tmp_path, _record("old/place", _ABSENT_OR_OFF))
    assert refused.code == "record_case_unreadable"
    detail = refused.diagnostics[0].detail
    assert (detail["path"], detail["document"], detail["status"]) == ("old/place", "constant/model.json", "unreadable")


class _Undetermining(_Signed):
    """Reads ``{"verifier": {"#deferred": reason}}`` as a key the case alone cannot settle."""

    def get_config_value_reader(self):
        read = super().get_config_value_reader()

        def undetermining(case_root, document, key_path):
            value = read(case_root, document, key_path)
            if isinstance(value, dict) and "#deferred" in value:
                raise ConfigValueUndetermined(value["#deferred"])
            return value

        return undetermining


def test_an_unreadable_sibling_is_unchecked_and_the_one_match_is_found(tmp_path):
    _case(tmp_path, "new/place")
    (_case(tmp_path, "broken") / "constant" / "model.json").write_text("{ not json")
    record, resolution = _resolve(_Signed(), tmp_path)
    assert record.native_case_relpath == "new/place"
    assert resolution["by"] == "signature"
    [skipped] = resolution["unchecked"]
    assert (skipped["path"], skipped["document"], skipped["status"]) == ("broken", "constant/model.json", "unreadable")
    assert skipped["slots"] == ["constant/model.json:solver", "constant/model.json:scheme.type"]


def test_an_undetermined_key_never_matches_absent(tmp_path):
    _set(_case(tmp_path, "a"), verifier={"#deferred": "an include outside the case"})
    _set(_case(tmp_path, "b"), verifier="off")
    record, resolution = _resolve(_Undetermining(), tmp_path, _record("old/place", _ABSENT_OR_OFF))
    assert record.native_case_relpath == "b"
    assert resolution["unchecked"] == [{
        "path": "a", "document": "constant/model.json", "status": "undetermined",
        "reason": "an include outside the case", "slots": ["constant/model.json:verifier"],
    }]


def test_a_sibling_that_differs_elsewhere_is_no_unchecked_case(tmp_path):
    _set(_case(tmp_path, "a", solver="heat"), verifier={"#deferred": "an include outside the case"})
    _case(tmp_path, "b")
    _, resolution = _resolve(_Undetermining(), tmp_path, _record("old/place", _ABSENT_OR_OFF))
    assert resolution["path"] == "b" and resolution["unchecked"] == []


def test_a_hinted_case_the_reader_cannot_settle_is_refused(tmp_path):
    _set(_case(tmp_path, "old/place"), verifier={"#deferred": "an include outside the case"})
    _case(tmp_path, "elsewhere")
    refused = _refusal(_Undetermining(), tmp_path, _record("old/place", _ABSENT_OR_OFF))
    assert refused.code == "record_case_unreadable"
    assert refused.diagnostics[0].detail["status"] == "undetermined"


def test_no_match_and_several_matches_list_the_unchecked_cases(tmp_path):
    _set(_case(tmp_path, "deferred"), verifier={"#deferred": "an include outside the case"})
    _case(tmp_path, "other", solver="heat")
    refused = _refusal(_Undetermining(), tmp_path, _record("old/place", _ABSENT_OR_OFF))
    assert refused.code == "record_case_not_found"
    detail = refused.diagnostics[0].detail
    assert [item["path"] for item in detail["unchecked"]] == ["deferred"]
    assert [item["path"] for item in detail["candidates"]] == ["other"]

    _case(tmp_path, "a")
    _case(tmp_path, "b")
    refused = _refusal(_Undetermining(), tmp_path, _record("old/place", _ABSENT_OR_OFF))
    assert refused.code == "record_case_ambiguous"
    assert [item["path"] for item in refused.diagnostics[0].detail["unchecked"]] == ["deferred"]


def test_a_plan_warns_naming_the_cases_its_search_could_not_check(tmp_path):
    cases_root = tmp_path / "cases"
    _case(cases_root, "new/place")
    (_case(cases_root, "broken") / "constant" / "model.json").write_text("{ not json")
    report = strict_plan(
        "signed", overrides={"cases_root": str(cases_root)}, driver_context=driver_context(_Signed(), source="test"),
        scratch_root=tmp_path / "scratch",
    )
    assert report.resolved_entry["entry_path"] == "new/place"
    [warning] = [d for d in report.to_json()["workflow_diagnostics"] if d["code"] == "record_case_search_unchecked"]
    assert warning["level"] == "warning" and "broken" in warning["message"]
    assert [item["path"] for item in warning["detail"]["unchecked"]] == ["broken"]
    assert report.run_document.status == "planned"


def test_absent_is_reported_readably_and_survives_copy_and_pickle():
    assert _ABSENT_OR_OFF.to_json()["selections"]["constant/model.json:verifier"] == ["absent", "off"]
    assert copy.deepcopy(ABSENT) is ABSENT and pickle.loads(pickle.dumps(ABSENT)) is ABSENT
    assert copy.deepcopy(_ABSENT_OR_OFF) == _ABSENT_OR_OFF


def _repository(root: Path, configuration_checks: str | None) -> Repository:
    return Repository(
        root=root, plugin="toy", tutorials=root, source=root / "src", scripts=root / "scripts",
        configuration_checks=(root / configuration_checks).resolve() if configuration_checks else None,
    )


def test_the_search_skips_the_repositorys_configuration_checks(tmp_path):
    _case(tmp_path, "new/place")
    _case(tmp_path, "checks/variant")
    refused = _refusal(_Signed(), tmp_path, repository=_repository(tmp_path, None))
    assert [item["path"] for item in refused.diagnostics[0].detail["candidates"]] == ["checks/variant", "new/place"]
    record, resolution = _resolve(_Signed(), tmp_path, repository=_repository(tmp_path, "checks"))
    assert record.native_case_relpath == "new/place" and resolution["by"] == "signature"


def test_a_search_refusal_names_the_configuration_checks_it_skipped(tmp_path):
    _case(tmp_path, "checks/variant")
    refused = _refusal(_Signed(), tmp_path, repository=_repository(tmp_path, "checks"))
    assert refused.code == "record_case_not_found"
    assert refused.diagnostics[0].detail["excluded"] == str((tmp_path / "checks").resolve())


def test_a_hint_may_point_into_the_configuration_checks(tmp_path):
    _case(tmp_path, "checks/variant")
    record, resolution = _resolve(
        _Signed(), tmp_path, _record("checks/variant"), repository=_repository(tmp_path, "checks"),
    )
    assert resolution == {"by": "hint", "path": "checks/variant", "signature": _SIGNATURE.to_json()}


def test_present_matches_a_key_the_case_sets_whatever_it_sets_and_not_one_it_lacks(tmp_path):
    signature = CaseSignature(selections={"constant/model.json:solver": "wave", "constant/model.json:override": PRESENT})
    _case(tmp_path, "plain")
    _set(_case(tmp_path, "overridden"), override={"gain": 2.5})
    record, resolution = _resolve(_Signed(), tmp_path, _record("old/place", signature))
    assert record.native_case_relpath == "overridden" and resolution["by"] == "signature"
    assert signature.to_json()["selections"]["constant/model.json:override"] == ["present"]
