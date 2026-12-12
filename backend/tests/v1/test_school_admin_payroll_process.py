"""POST /payroll/process: zero-success guard, eligibility, idempotency, run date."""

from __future__ import annotations

from datetime import date, datetime, timezone

from app.models.tables import PayrollRun, Staff, User
from tests.v1.test_school_admin_teachers_staff import (
    STAFF,
    _school,
    _school_admin,
    _staff_payload,
    _super,
)

MGMT = "/api/v1/school-admin"
PREVIEW = f"{MGMT}/payroll/preview"
PROCESS = f"{MGMT}/payroll/process"


def _staff(client, admin, email: str, employee_id: str, **extra) -> int:
    res = client.post(STAFF, headers=admin, json=_staff_payload(email, employee_id=employee_id, **extra))
    assert res.status_code == 201, res.text
    return res.json()["staff_id"]


def _structure(client, admin) -> int:
    res = client.post(f"{MGMT}/salary-structures", headers=admin, json={"name": "Std", "basic": 1000})
    assert res.status_code == 201, res.text
    return res.json()["id"]


def _assign(client, admin, structure_id: int, staff_ids: list[int]) -> None:
    res = client.post(
        f"{MGMT}/salary-assignments",
        headers=admin,
        json={"structure_id": structure_id, "staff_ids": staff_ids, "effective_from": "2026-01-01"},
    )
    assert res.status_code == 201, res.text


def _runs(v1_db, school_id: int) -> list[PayrollRun]:
    v1_db.expire_all()
    return v1_db.query(PayrollRun).filter(PayrollRun.school_id == school_id).all()


def test_zero_success_returns_422_and_does_not_lock_month(v1_client, v1_db):
    sa = _super(v1_client, v1_db, "pr-zero-sa@eschool.com")
    school_id = _school(v1_client, sa, "PRZ1")
    admin = _school_admin(v1_client, sa, school_id, "pr-zero-admin@eschool.com")

    # No staff at all.
    empty = v1_client.post(PROCESS, headers=admin, json={"month": "2026-12"})
    assert empty.status_code == 422
    assert "no eligible employees" in empty.json()["detail"]
    assert _runs(v1_db, school_id) == []

    # Staff without salary structure -> clear reason, still no run saved.
    _staff(v1_client, admin, "pr-zero-1@eschool.com", "STF0001", first_name="Asha", last_name="Rao")
    res = v1_client.post(PROCESS, headers=admin, json={"month": "2026-12"})
    assert res.status_code == 422
    assert "Asha Rao: No salary structure assigned" in res.json()["detail"]
    assert _runs(v1_db, school_id) == []

    # Month is not locked: once a structure is assigned, processing succeeds.
    staff_id = v1_db.query(Staff).filter(Staff.school_id == school_id).one().id
    _assign(v1_client, admin, _structure(v1_client, admin), [staff_id])
    ok = v1_client.post(PROCESS, headers=admin, json={"month": "2026-12"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["processed"] == 1 and ok.json()["failed"] == 0


def test_partial_success_still_processes_and_records_failures(v1_client, v1_db):
    sa = _super(v1_client, v1_db, "pr-part-sa@eschool.com")
    school_id = _school(v1_client, sa, "PRP1")
    admin = _school_admin(v1_client, sa, school_id, "pr-part-admin@eschool.com")
    paid = _staff(v1_client, admin, "pr-part-1@eschool.com", "STF0001")
    _staff(v1_client, admin, "pr-part-2@eschool.com", "STF0002")
    _assign(v1_client, admin, _structure(v1_client, admin), [paid])

    res = v1_client.post(PROCESS, headers=admin, json={"month": "2026-12"})
    assert res.status_code == 200, res.text
    assert res.json()["processed"] == 1
    assert res.json()["failed"] == 1
    again = v1_client.post(PROCESS, headers=admin, json={"month": "2026-12"})
    assert again.status_code == 409


def test_preview_and_process_share_eligibility(v1_client, v1_db):
    sa = _super(v1_client, v1_db, "pr-elig-sa@eschool.com")
    school_id = _school(v1_client, sa, "PRE1")
    admin = _school_admin(v1_client, sa, school_id, "pr-elig-admin@eschool.com")

    ids = {
        "active": _staff(v1_client, admin, "pr-e-active@eschool.com", "E1"),
        "deleted": _staff(v1_client, admin, "pr-e-deleted@eschool.com", "E2"),
        "inactive": _staff(v1_client, admin, "pr-e-inactive@eschool.com", "E3"),
        "resigned": _staff(v1_client, admin, "pr-e-resigned@eschool.com", "E4", employment_status="resigned"),
        "terminated": _staff(v1_client, admin, "pr-e-term@eschool.com", "E5", employment_status="terminated"),
        "future": _staff(v1_client, admin, "pr-e-future@eschool.com", "E6", joining_date="2027-01-01"),
        "month_end_join": _staff(v1_client, admin, "pr-e-dec31@eschool.com", "E7", joining_date="2026-12-31"),
    }
    _assign(v1_client, admin, _structure(v1_client, admin), list(ids.values()))

    def user_of(key):
        return v1_db.get(User, v1_db.get(Staff, ids[key]).user_id)

    user_of("deleted").deleted_at = datetime.now(timezone.utc).replace(tzinfo=None)
    user_of("inactive").status = 0
    v1_db.commit()

    preview = v1_client.get(PREVIEW, headers=admin, params={"month": "2026-12"})
    assert preview.status_code == 200, preview.text
    previewed = {row["staff_id"] for row in preview.json()["items"]}
    assert previewed == {ids["active"], ids["month_end_join"]}

    res = v1_client.post(PROCESS, headers=admin, json={"month": "2026-12"})
    assert res.status_code == 200, res.text
    assert res.json()["processed"] == 2 and res.json()["failed"] == 0
    assert res.json()["total_net"] == preview.json()["total_net"]


def test_idempotency_same_month_replays_different_month_conflicts(v1_client, v1_db):
    sa = _super(v1_client, v1_db, "pr-idem-sa@eschool.com")
    school_id = _school(v1_client, sa, "PRI1")
    admin = _school_admin(v1_client, sa, school_id, "pr-idem-admin@eschool.com")
    staff_id = _staff(v1_client, admin, "pr-idem-1@eschool.com", "STF0001")
    _assign(v1_client, admin, _structure(v1_client, admin), [staff_id])
    key = {**admin, "Idempotency-Key": "640060e9-0025-4dc7-bbc1-3b365c7e3db9"}

    first = v1_client.post(PROCESS, headers=key, json={"month": "2026-12"})
    assert first.status_code == 200, first.text
    replay = v1_client.post(PROCESS, headers=key, json={"month": "2026-12"})
    assert replay.status_code == 200, replay.text
    assert replay.json()["run_id"] == first.json()["run_id"]
    assert len(_runs(v1_db, school_id)) == 1

    other = v1_client.post(PROCESS, headers=key, json={"month": "2026-11"})
    assert other.status_code == 409
    assert "already used for payroll 2026-12" in other.json()["detail"]
    assert len(_runs(v1_db, school_id)) == 1

    run = _runs(v1_db, school_id)[0]
    assert run.run_date == datetime.now(timezone.utc).date() or run.run_date == date.today()


def _race(school_id: int, keys: list[str | None]):
    """Run process_payroll for the same month from parallel sessions."""
    import threading

    from app.core.database import session_factory
    from app.services.v1 import school_erp_payroll as pr
    from app.services.v1.school_academics import AcademicError

    barrier = threading.Barrier(len(keys))
    results: list = [None] * len(keys)

    def worker(i, key):
        db = session_factory()()
        try:
            barrier.wait()
            results[i] = pr.process_payroll(db, school_id, {"month": "2026-12"}, idempotency_key=key)
        except AcademicError as exc:
            results[i] = exc.status_code
        except Exception as exc:  # surfaced as a test failure below
            results[i] = exc
        finally:
            db.close()

    threads = [threading.Thread(target=worker, args=(i, k)) for i, k in enumerate(keys)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=120)
    return results


def _setup_payroll_school(v1_client, v1_db, code: str) -> int:
    sa = _super(v1_client, v1_db, f"pr-race-{code.lower()}@eschool.com")
    school_id = _school(v1_client, sa, code)
    admin = _school_admin(v1_client, sa, school_id, f"pr-race-admin-{code.lower()}@eschool.com")
    staff_ids = [_staff(v1_client, admin, f"pr-race-{code.lower()}-{i}@eschool.com", f"STF000{i}") for i in (1, 2)]
    _assign(v1_client, admin, _structure(v1_client, admin), staff_ids)
    return school_id


def _items(v1_db, school_id: int) -> int:
    from app.models.tables import PayrollItem

    v1_db.expire_all()
    return v1_db.query(PayrollItem).filter(PayrollItem.school_id == school_id).count()


def test_concurrent_same_month_different_keys_one_run_one_409(v1_client, v1_db):
    school_id = _setup_payroll_school(v1_client, v1_db, "PRR1")
    results = _race(school_id, ["key-a", "key-b", None])
    assert not any(isinstance(r, Exception) for r in results), results
    successes = [r for r in results if isinstance(r, dict)]
    assert len(successes) == 1 and sorted(r for r in results if isinstance(r, int)) == [409, 409]
    assert len(_runs(v1_db, school_id)) == 1
    assert _items(v1_db, school_id) == 2  # no duplicate payroll entries


def test_concurrent_same_key_same_month_all_get_same_run(v1_client, v1_db):
    school_id = _setup_payroll_school(v1_client, v1_db, "PRR2")
    results = _race(school_id, ["same-key"] * 3)
    assert all(isinstance(r, dict) for r in results), results
    assert len({r["run_id"] for r in results}) == 1
    assert len(_runs(v1_db, school_id)) == 1
    assert _items(v1_db, school_id) == 2


def test_rejected_attempt_leaves_month_and_session_usable(v1_client, v1_db):
    """After a 409 the run/items are unchanged and later reads still work."""
    school_id = _setup_payroll_school(v1_client, v1_db, "PRR3")
    first = _race(school_id, ["k1"])[0]
    assert isinstance(first, dict)
    again = _race(school_id, ["k2"])[0]
    assert again == 409
    assert len(_runs(v1_db, school_id)) == 1 and _items(v1_db, school_id) == 2
