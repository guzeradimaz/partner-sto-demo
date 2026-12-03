import pytest

from partner_bot import ops

from .conftest import CLIENT, OTHER, at


def test_book_assigns_post_and_rejects_full_slot(repo):
    a, notes = ops.book(repo, "diag", at(19), user_id=CLIENT, name="A", car="VW")
    assert a.post_id == "p1" and a.code and notes[0].kind == "new_admin" and notes[0].to_admins
    b, _ = ops.book(repo, "diag", at(19), user_id=OTHER, name="B", car="Kia")
    assert b.post_id == "p2"
    with pytest.raises(ops.SlotBusy):
        ops.book(repo, "diag", at(19), user_id=OTHER, name="C", car="Opel")


def test_late_notifies_shifted_client(repo):
    a, _ = ops.book(repo, "diag", at(19), user_id=CLIENT, name="A", car="VW")
    b, _ = ops.book(repo, "diag", at(20), user_id=OTHER, name="B", car="Kia")  # тоже p1
    ops.book(repo, "chassis", at(19, 30), user_id=None, name="X", car="X")  # p2 занят
    notes = ops.late(repo, a.id, 15)
    kinds = [n.kind for n in notes]
    assert kinds == ["late_admin", "shifted"]
    assert notes[1].user_id == OTHER and notes[1].data["change"].shifted_min == 15
    assert repo.get(a.id).start == at(19, 15) and repo.get(b.id).start == at(20, 15)


def test_reschedule_same_day_offers_earlier_slot(repo):
    a, _ = ops.book(repo, "diag", at(18), user_id=CLIENT, name="A", car="VW")
    b, _ = ops.book(repo, "diag", at(19), user_id=OTHER, name="B", car="Kia")
    assert a.post_id == b.post_id == "p1"
    me, notes = ops.reschedule(repo, a.id, at(20))
    early = [n for n in notes if n.kind == "early"]
    assert early and early[0].user_id == OTHER
    nb = repo.get(b.id)
    assert nb.offer_start == at(18)
    moved = ops.accept_early(repo, b.id)
    assert moved.start == at(18) and moved.offer_start is None


def test_reschedule_to_another_day(repo):
    a, _ = ops.book(repo, "diag", at(18), user_id=CLIENT, name="A", car="VW")
    b, _ = ops.book(repo, "diag", at(19), user_id=OTHER, name="B", car="Kia")
    me, notes = ops.reschedule(repo, a.id, at(18, day=8))
    assert me.start == at(18, day=8)
    assert any(n.kind == "early" and n.booking.id == b.id for n in notes)
    assert repo.get(a.id).status == "booked"


def test_cancel_offers_slot(repo):
    a, _ = ops.book(repo, "diag", at(18), user_id=CLIENT, name="A", car="VW")
    ops.book(repo, "diag", at(19), user_id=OTHER, name="B", car="Kia")
    notes = ops.cancel(repo, a.id)
    assert [n.kind for n in notes] == ["cancel_admin", "early"]


def test_status_flow_with_approval(repo, cfg):
    a, _ = ops.book(repo, "diag", at(18), user_id=CLIENT, name="A", car="VW")
    stage = None
    seen = []
    for _ in cfg.statuses:
        stage = ops.next_stage(repo, stage)
        seen.append(stage)
        notes = ops.set_stage(repo, a.id, stage, now=at(18, 30))
        assert notes[0].kind == "stage" and notes[0].user_id == CLIENT
        if stage == "approval":
            b = repo.get(a.id)
            assert b.works and b.approval == "pending" and ops.works_total(b) == 165
            n = ops.decide_works(repo, a.id, "approved")
            assert n[0].to_admins and repo.get(a.id).approval == "approved"
    assert seen == ["accepted", "diag", "approval", "parts", "ready"]
    assert repo.get(a.id).status == "done"
    with pytest.raises(ValueError):
        ops.set_stage(repo, a.id, "bogus")


def test_ready_early_invites_next_client(repo):
    a, _ = ops.book(repo, "chassis", at(17, 30), user_id=CLIENT, name="A", car="VW")
    b, _ = ops.book(repo, "diag", at(19), user_id=OTHER, name="B", car="Kia")
    assert a.post_id == b.post_id
    ops.set_stage(repo, a.id, "accepted")
    notes = ops.set_stage(repo, a.id, "ready", now=at(18, 15))
    early = [n for n in notes if n.kind == "early"]
    assert early and early[0].user_id == OTHER and repo.get(b.id).offer_start == at(18, 30)
