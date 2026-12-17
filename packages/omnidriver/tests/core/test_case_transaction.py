"""Commit is core's, and a refused commit leaves the case as it was."""
import os
from pathlib import Path

import pytest

from omnidriver.core import case_transaction, case_write

_root_makes_chmod_tests_meaningless = pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0,
    reason="root ignores the write-permission bit this test injects a failure with",
)


def _parameter():
    """The transaction executor itself does not read this parameter; it exists only to satisfy `CaseMutationRequest.__post_init__`."""
    return case_write.ParameterAssignment(
        qualified_id="$TEST.value", owner="org.a", document="constant/a",
        key_path=("value",), value=1.0, value_kind="scalar",
        source="case",
    )


def _plan(case_root: Path, files):
    request = case_write.CaseMutationRequest(
        mode="clone_and_patch", case_root=case_root, adapter_id="org.a",
        workflow="w", source_artifacts=(), parameters=(_parameter(),),
        requested_by="test",
    )
    return case_write.CaseWritePlan(
        request=request, files=tuple(files),
        semantic_owner_id="org.a", stack_identity="0" * 64,
    )


def _rendered(path, content, *, exists_before=False, before_digest=None, mode=None):
    return case_write.RenderedFile(
        path=path, content=content, mode=mode, exists_before=exists_before,
        before_digest=before_digest, renderer_id="org.r", format="f",
    )


def test_a_plan_writes_every_file_and_records_their_digests(tmp_path):
    plan = _plan(tmp_path, [
        _rendered("constant/a", b"one\n"),
        _rendered("system/b", b"two\n"),
    ])
    record = case_transaction.commit_case_write(
        plan, driver_context=object(),
    )
    assert (tmp_path / "constant" / "a").read_bytes() == b"one\n"
    assert (tmp_path / "system" / "b").read_bytes() == b"two\n"
    assert record == ("constant/a", "system/b")


@_root_makes_chmod_tests_meaningless
def test_an_overwritten_file_is_restored_when_a_later_write_fails(tmp_path):
    (tmp_path / "constant").mkdir()
    existing = tmp_path / "constant" / "a"
    existing.write_bytes(b"original\n")
    before = case_write.digest_bytes(b"original\n")

    plan = _plan(tmp_path, [
        _rendered("constant/a", b"replaced\n", exists_before=True, before_digest=before),
        _rendered("constant/unwritable/b", b"two\n"),
    ])
    (tmp_path / "constant" / "unwritable").mkdir()
    (tmp_path / "constant" / "unwritable").chmod(0o500)
    try:
        with pytest.raises(case_transaction.CaseTransactionError):
            case_transaction.commit_case_write(
                plan, driver_context=object(),
            )
        assert existing.read_bytes() == b"original\n"
    finally:
        (tmp_path / "constant" / "unwritable").chmod(0o700)


@_root_makes_chmod_tests_meaningless
def test_a_newly_created_file_is_removed_on_rollback(tmp_path):
    plan = _plan(tmp_path, [
        _rendered("constant/new", b"one\n"),
        _rendered("constant/unwritable/b", b"two\n"),
    ])
    (tmp_path / "constant").mkdir()
    (tmp_path / "constant" / "unwritable").mkdir()
    (tmp_path / "constant" / "unwritable").chmod(0o500)
    try:
        with pytest.raises(case_transaction.CaseTransactionError):
            case_transaction.commit_case_write(
                plan, driver_context=object(),
            )
        assert not (tmp_path / "constant" / "new").exists()
    finally:
        (tmp_path / "constant" / "unwritable").chmod(0o700)


@_root_makes_chmod_tests_meaningless
def test_a_directory_created_only_for_the_transaction_is_removed_on_rollback(tmp_path):
    plan = _plan(tmp_path, [
        _rendered("brand/new/dir/file", b"one\n"),
        _rendered("constant/unwritable/b", b"two\n"),
    ])
    (tmp_path / "constant").mkdir()
    (tmp_path / "constant" / "unwritable").mkdir()
    (tmp_path / "constant" / "unwritable").chmod(0o500)
    try:
        with pytest.raises(case_transaction.CaseTransactionError):
            case_transaction.commit_case_write(
                plan, driver_context=object(),
            )
        assert not (tmp_path / "brand").exists()
    finally:
        (tmp_path / "constant" / "unwritable").chmod(0o700)


def test_a_file_mode_is_preserved_across_replacement(tmp_path):
    (tmp_path / "constant").mkdir()
    script = tmp_path / "constant" / "Allrun"
    script.write_bytes(b"#!/bin/sh\n")
    script.chmod(0o755)
    before = case_write.digest_bytes(b"#!/bin/sh\n")
    plan = _plan(tmp_path, [
        _rendered("constant/Allrun", b"#!/bin/sh\necho hi\n",
                  exists_before=True, before_digest=before, mode=0o755),
    ])
    case_transaction.commit_case_write(plan, driver_context=object())
    assert script.stat().st_mode & 0o777 == 0o755


def test_a_path_escaping_the_case_is_refused_at_commit_too(tmp_path):
    """`RenderedFile` refuses it at construction."""
    outside = tmp_path.parent / "outside"
    outside.mkdir(exist_ok=True)
    (tmp_path / "constant").mkdir()
    (tmp_path / "constant" / "escape").symlink_to(outside / "target")
    plan = _plan(tmp_path, [_rendered("constant/escape", b"x\n")])
    with pytest.raises(case_transaction.CaseTransactionError, match="symlink"):
        case_transaction.commit_case_write(plan, driver_context=object())


def test_a_second_attempt_under_a_held_lease_is_refused(tmp_path):
    from omnidriver.core.runtime.attempt_lease import acquire_case_lease

    plan = _plan(tmp_path, [_rendered("constant/a", b"one\n")])
    with acquire_case_lease(tmp_path):
        with pytest.raises(case_transaction.CaseTransactionError, match="lease"):
            case_transaction.commit_case_write(
                plan, driver_context=object(),
            )


def test_case_lease_held_reuses_the_callers_own_lease(tmp_path):
    """`--apply` calls this from inside `cli.py`'s own already-held case lease (`_dispatch_context`)."""
    from omnidriver.core.runtime.attempt_lease import acquire_case_lease

    plan = _plan(tmp_path, [_rendered("constant/a", b"one\n")])
    with acquire_case_lease(tmp_path):
        record = case_transaction.commit_case_write(
            plan, driver_context=object(),
            case_lease_held=True,
        )
    assert record == ("constant/a",)
    assert (tmp_path / "constant" / "a").read_bytes() == b"one\n"


def test_case_lease_held_refuses_an_unverified_claim(tmp_path):
    """`case_lease_held=True` is checked, not merely trusted: a caller that does not actually hold the lease is refused loudly, not left to proceed with no serialization at all."""
    plan = _plan(tmp_path, [_rendered("constant/a", b"one\n")])
    with pytest.raises(case_transaction.CaseTransactionError, match="case_lease_held"):
        case_transaction.commit_case_write(
            plan, driver_context=object(),
            case_lease_held=True,
        )
    assert not (tmp_path / "constant" / "a").exists()


# --------------------------------------------------------------------------
# An unwrapped PermissionError must not escape commit_case_write. mode=0o000 is
# a plan-legal RenderedFile.mode, so this is reachable by ordinary use.
# --------------------------------------------------------------------------


@_root_makes_chmod_tests_meaningless
def test_an_unreadable_existing_file_is_wrapped_not_leaked(tmp_path):
    """Commit a `RenderedFile(mode=0o000)`, then a second transaction overwriting that same path."""
    first = _plan(tmp_path, [_rendered("constant/a", b"one\n", mode=0o000)])
    case_transaction.commit_case_write(first, driver_context=object())
    assert (tmp_path / "constant" / "a").stat().st_mode & 0o777 == 0o000

    before = case_write.digest_bytes(b"one\n")
    second = _plan(tmp_path, [
        _rendered("constant/a", b"two\n", exists_before=True, before_digest=before),
    ])
    try:
        with pytest.raises(case_transaction.CaseTransactionError, match="constant/a"):
            case_transaction.commit_case_write(
                second, driver_context=object(),
            )
    finally:
        (tmp_path / "constant" / "a").chmod(0o644)


# --------------------------------------------------------------------------
# When the case root does not resolve, the refusal must name that real
# cause, not a generic "write lease is already held".
# --------------------------------------------------------------------------


def test_a_missing_case_root_reports_the_real_cause_not_a_held_lease(tmp_path):
    missing = tmp_path / "does-not-exist-yet"
    plan = _plan(missing, [_rendered("constant/a", b"one\n")])
    with pytest.raises(case_transaction.CaseTransactionError) as excinfo:
        case_transaction.commit_case_write(plan, driver_context=object())
    message = str(excinfo.value)
    assert "does not exist" in message
    assert "already held" not in message


# ---------------------------------------------------------------------------
# A renderer's ``exists_before`` claim is rechecked against the real filesystem
# before any write: committing a wrong "this file is new" would replace the
# whole file with only the just-rendered keys.
# ---------------------------------------------------------------------------


def test_commit_refuses_a_render_claiming_new_when_the_target_already_exists_on_disk(tmp_path):
    (tmp_path / "constant").mkdir()
    (tmp_path / "constant" / "a").write_text("already here\n")
    plan = _plan(tmp_path, [
        _rendered("constant/a", b"replaced\n", exists_before=False),
    ])
    with pytest.raises(case_transaction.CaseTransactionError, match="exists_before"):
        case_transaction.commit_case_write(plan, driver_context=object())
    # Refused BEFORE any write: the real file is untouched.
    assert (tmp_path / "constant" / "a").read_text() == "already here\n"


def test_commit_refuses_a_render_claiming_existing_when_the_target_is_missing(tmp_path):
    plan = _plan(tmp_path, [
        _rendered(
            "constant/a", b"replaced\n", exists_before=True,
            before_digest=case_write.digest_bytes(b"whatever was assumed\n"),
        ),
    ])
    with pytest.raises(case_transaction.CaseTransactionError, match="exists_before"):
        case_transaction.commit_case_write(plan, driver_context=object())
    assert not (tmp_path / "constant" / "a").exists()


def test_a_verify_that_refuses_rolls_the_commit_back_and_raises_as_it_is(tmp_path):
    (tmp_path / "constant").mkdir()
    existing = tmp_path / "constant" / "a"
    existing.write_bytes(b"original\n")
    plan = _plan(tmp_path, [
        _rendered("constant/a", b"replaced\n", exists_before=True,
                  before_digest=case_write.digest_bytes(b"original\n")),
        _rendered("constant/new", b"one\n"),
    ])

    def refuse():
        assert existing.read_bytes() == b"replaced\n"
        raise ValueError("the case breaks a rule")

    with pytest.raises(ValueError, match="breaks a rule"):
        case_transaction.commit_case_write(plan, driver_context=object(), verify=refuse)

    assert existing.read_bytes() == b"original\n"
    assert not (tmp_path / "constant" / "new").exists()


def test_the_commit_marker_names_the_edit_while_it_runs_and_is_gone_once_it_ends(tmp_path):
    plan = _plan(tmp_path, [_rendered("constant/a", b"one\n"), _rendered("system/b", b"two\n")])
    seen = []
    case_transaction.commit_case_write(
        plan, driver_context=object(), verify=lambda: seen.append(case_transaction.interrupted_commit(tmp_path)),
    )
    assert seen == [("constant/a", "system/b")]
    assert case_transaction.interrupted_commit(tmp_path) is None


def test_a_commit_a_kill_cut_short_leaves_its_marker(tmp_path):
    import subprocess
    import sys
    import textwrap

    (tmp_path / "constant").mkdir()
    (tmp_path / "constant" / "a").write_bytes(b"original\n")
    probe = textwrap.dedent(
        f"""
        import os, signal
        from pathlib import Path
        from omnidriver.core import case_transaction, case_write

        real = case_transaction.atomic_write_bytes
        written = []

        def die_after_the_first_file(target, content, **kwargs):
            real(target, content, **kwargs)
            written.append(target)
            if len(written) == 2:
                os.kill(os.getpid(), signal.SIGKILL)

        case_transaction.atomic_write_bytes = die_after_the_first_file
        root = Path({str(tmp_path)!r})
        files = (
            case_write.RenderedFile(
                path="constant/a", content=b"new\\n", mode=None, exists_before=True,
                before_digest=case_write.digest_bytes(b"original\\n"), renderer_id="r", format="f"),
            case_write.RenderedFile(
                path="constant/b", content=b"two\\n", mode=None, exists_before=False,
                before_digest=None, renderer_id="r", format="f"),
        )
        request = case_write.CaseMutationRequest(
            mode="clone_and_patch", case_root=root, adapter_id="a", workflow="w", source_artifacts=("x",),
            parameters=(), requested_by="t")
        plan = case_write.CaseWritePlan(request=request, files=files, semantic_owner_id="a", stack_identity="0" * 64)
        case_transaction.commit_case_write(plan, driver_context=object())
        """
    )
    result = subprocess.run([sys.executable, "-c", probe])
    assert result.returncode == -9
    assert (tmp_path / "constant" / "a").read_bytes() == b"new\n"
    assert case_transaction.interrupted_commit(tmp_path) == ("constant/a", "constant/b")


def test_a_commit_leaves_nothing_but_the_files_it_wrote(tmp_path):
    plan = _plan(tmp_path, [_rendered("constant/a", b"one\n")])
    case_transaction.commit_case_write(plan, driver_context=object())
    assert sorted(path.relative_to(tmp_path).as_posix() for path in tmp_path.rglob("*")) == [
        "constant", "constant/a",
    ]


def test_an_interrupt_during_a_commit_restores_the_case(tmp_path, monkeypatch):
    (tmp_path / "constant").mkdir()
    existing = tmp_path / "constant" / "a"
    existing.write_bytes(b"original\n")
    before = case_write.digest_bytes(b"original\n")
    real = case_transaction.atomic_write_bytes

    def _interrupted_on_the_second_file(target, content, **kwargs):
        if target.name == "b":
            raise KeyboardInterrupt("simulated interruption")
        return real(target, content, **kwargs)

    monkeypatch.setattr(case_transaction, "atomic_write_bytes", _interrupted_on_the_second_file)
    plan = _plan(tmp_path, [
        _rendered("constant/a", b"new\n", exists_before=True, before_digest=before),
        _rendered("constant/b", b"two\n"),
    ])
    with pytest.raises(KeyboardInterrupt):
        case_transaction.commit_case_write(plan, driver_context=object())

    assert existing.read_bytes() == b"original\n"
    assert not (tmp_path / "constant" / "b").exists()


@_root_makes_chmod_tests_meaningless
def test_a_rollback_that_itself_fails_names_the_path_and_says_to_plan_again(tmp_path, monkeypatch):
    (tmp_path / "constant").mkdir()
    (tmp_path / "constant" / "a").write_bytes(b"original\n")
    before = case_write.digest_bytes(b"original\n")
    real = case_transaction.atomic_write_bytes

    def _cannot_restore(target, content, **kwargs):
        if content == b"original\n":
            raise OSError("restore failed")
        return real(target, content, **kwargs)

    monkeypatch.setattr(case_transaction, "atomic_write_bytes", _cannot_restore)
    plan = _plan(tmp_path, [
        _rendered("constant/a", b"new\n", exists_before=True, before_digest=before),
        _rendered("constant/unwritable/b", b"two\n"),
    ])
    (tmp_path / "constant" / "unwritable").mkdir()
    (tmp_path / "constant" / "unwritable").chmod(0o500)
    try:
        with pytest.raises(case_transaction.CaseTransactionError, match="rollback failed") as excinfo:
            case_transaction.commit_case_write(plan, driver_context=object())
    finally:
        (tmp_path / "constant" / "unwritable").chmod(0o700)
    assert "constant/a" in str(excinfo.value)
    assert "plan again" in str(excinfo.value)
    assert case_transaction.interrupted_commit(tmp_path) == ("constant/a", "constant/unwritable/b")


def test_a_second_signal_during_the_rollback_waits_for_it_to_finish(tmp_path, monkeypatch):
    import signal

    (tmp_path / "constant").mkdir()
    existing = tmp_path / "constant" / "a"
    existing.write_bytes(b"original\n")
    real = case_transaction.atomic_write_bytes

    def _signalled_while_restoring(target, content, **kwargs):
        if content == b"original\n":
            signal.raise_signal(signal.SIGINT)
        return real(target, content, **kwargs)

    monkeypatch.setattr(case_transaction, "atomic_write_bytes", _signalled_while_restoring)
    plan = _plan(tmp_path, [
        _rendered("constant/a", b"new\n", exists_before=True, before_digest=case_write.digest_bytes(b"original\n")),
    ])

    def refuse():
        raise ValueError("the case breaks a rule")

    previous = signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        with pytest.raises(KeyboardInterrupt):
            case_transaction.commit_case_write(plan, driver_context=object(), verify=refuse)
    finally:
        signal.signal(signal.SIGINT, previous)

    assert existing.read_bytes() == b"original\n"
    assert case_transaction.interrupted_commit(tmp_path) is None


def test_only_the_files_a_commit_reached_are_restored(tmp_path, monkeypatch):
    (tmp_path / "constant").mkdir()
    for name in ("a", "c"):
        (tmp_path / "constant" / name).write_bytes(b"original\n")
    digest = case_write.digest_bytes(b"original\n")
    real = case_transaction.atomic_write_bytes
    touched = []

    def _fails_on_b(target, content, **kwargs):
        touched.append(target.name)
        if target.name == "b":
            raise OSError("disk full")
        return real(target, content, **kwargs)

    monkeypatch.setattr(case_transaction, "atomic_write_bytes", _fails_on_b)
    plan = _plan(tmp_path, [
        _rendered("constant/a", b"new\n", exists_before=True, before_digest=digest),
        _rendered("constant/b", b"two\n"),
        _rendered("constant/c", b"new\n", exists_before=True, before_digest=digest),
    ])
    with pytest.raises(case_transaction.CaseTransactionError, match="disk full"):
        case_transaction.commit_case_write(plan, driver_context=object())

    assert "c" not in touched
    assert (tmp_path / "constant" / "a").read_bytes() == b"original\n"


@pytest.mark.parametrize("stop", [KeyboardInterrupt(), SystemExit(143)], ids=["interrupt", "terminate"])
def test_a_signal_stays_what_propagates_when_its_rollback_then_fails(tmp_path, monkeypatch, capsys, stop):
    (tmp_path / "constant").mkdir()
    (tmp_path / "constant" / "a").write_bytes(b"original\n")
    real = case_transaction.atomic_write_bytes

    def _stopped_on_b_and_unable_to_restore(target, content, **kwargs):
        if target.name == "b":
            raise stop
        if content == b"original\n":
            raise OSError("restore failed")
        return real(target, content, **kwargs)

    monkeypatch.setattr(case_transaction, "atomic_write_bytes", _stopped_on_b_and_unable_to_restore)
    plan = _plan(tmp_path, [
        _rendered("constant/a", b"new\n", exists_before=True, before_digest=case_write.digest_bytes(b"original\n")),
        _rendered("constant/b", b"two\n"),
    ])
    with pytest.raises(type(stop)) as excinfo:
        case_transaction.commit_case_write(plan, driver_context=object())

    assert excinfo.value is stop
    assert any("rollback failed" in note for note in stop.__notes__)
    assert "rollback failed" in capsys.readouterr().err
    assert case_transaction.interrupted_commit(tmp_path) == ("constant/a", "constant/b")


def test_a_file_that_changed_since_it_was_rendered_is_refused_before_any_write(tmp_path):
    (tmp_path / "constant").mkdir()
    (tmp_path / "constant" / "a").write_bytes(b"edited by someone else\n")
    plan = _plan(tmp_path, [
        _rendered("constant/b", b"two\n"),
        _rendered("constant/a", b"new\n", exists_before=True, before_digest=case_write.digest_bytes(b"original\n")),
    ])
    with pytest.raises(case_transaction.CaseTransactionError, match="changed since it was rendered"):
        case_transaction.commit_case_write(plan, driver_context=object())

    assert (tmp_path / "constant" / "a").read_bytes() == b"edited by someone else\n"
    assert not (tmp_path / "constant" / "b").exists()
    assert case_transaction.interrupted_commit(tmp_path) is None


def _variants(tmp_path) -> Path:
    constant = tmp_path / "constant"
    constant.mkdir()
    (constant / "a.one").write_bytes(b"one\n")
    (constant / "a.two").write_bytes(b"two\n")
    (constant / "a").symlink_to("a.one")
    return constant


def _link(path, target, *, before):
    return case_write.RenderedFile(
        path=path, content=b"", mode=None, exists_before=True, before_digest=case_write.digest_bytes(before),
        renderer_id="org.r", format="link", link_to=target,
    )


def test_a_write_through_a_link_to_a_file_beside_it_writes_that_file_and_keeps_the_link(tmp_path):
    constant = _variants(tmp_path)
    plan = _plan(tmp_path, [_rendered("constant/a", b"edited\n", exists_before=True, before_digest=case_write.digest_bytes(b"one\n"))])
    case_transaction.commit_case_write(plan, driver_context=object())
    assert os.readlink(constant / "a") == "a.one"
    assert (constant / "a.one").read_bytes() == b"edited\n"
    assert (constant / "a.two").read_bytes() == b"two\n"


def test_a_link_to_a_file_elsewhere_is_still_refused(tmp_path):
    constant = tmp_path / "constant"
    constant.mkdir()
    (tmp_path / "elsewhere").write_bytes(b"x\n")
    (constant / "a").symlink_to("../elsewhere")
    plan = _plan(tmp_path, [_rendered("constant/a", b"y\n", exists_before=True, before_digest=case_write.digest_bytes(b"x\n"))])
    with pytest.raises(case_transaction.CaseTransactionError, match="symlink"):
        case_transaction.commit_case_write(plan, driver_context=object())
    assert (tmp_path / "elsewhere").read_bytes() == b"x\n"


def test_a_plan_re_points_a_link_to_another_variant(tmp_path):
    constant = _variants(tmp_path)
    case_transaction.commit_case_write(_plan(tmp_path, [_link("constant/a", "a.two", before=b"one\n")]), driver_context=object())
    assert os.readlink(constant / "a") == "a.two"
    assert (constant / "a").read_bytes() == b"two\n"


def test_a_plan_links_a_plain_file_a_stager_left_in_place_of_the_link(tmp_path):
    constant = tmp_path / "constant"
    constant.mkdir()
    (constant / "a.two").write_bytes(b"two\n")
    (constant / "a").write_bytes(b"one\n")
    case_transaction.commit_case_write(_plan(tmp_path, [_link("constant/a", "a.two", before=b"one\n")]), driver_context=object())
    assert os.readlink(constant / "a") == "a.two"


def test_a_link_to_no_file_beside_it_is_refused(tmp_path):
    _variants(tmp_path)
    with pytest.raises(case_transaction.CaseTransactionError, match="no file beside it"):
        case_transaction.commit_case_write(_plan(tmp_path, [_link("constant/a", "a.three", before=b"one\n")]), driver_context=object())


def test_a_link_names_a_file_in_its_own_directory_only():
    with pytest.raises(ValueError, match="its own directory"):
        _link("constant/a", "../a.two", before=b"one\n")


def test_a_refused_commit_puts_a_re_pointed_link_back(tmp_path):
    constant = _variants(tmp_path)

    def refuse():
        raise RuntimeError("refused")

    with pytest.raises(RuntimeError, match="refused"):
        case_transaction.commit_case_write(
            _plan(tmp_path, [_link("constant/a", "a.two", before=b"one\n")]), driver_context=object(), verify=refuse,
        )
    assert os.readlink(constant / "a") == "a.one"
