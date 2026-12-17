"""Flutter Teachers screen contract for GET /api/teachers."""

from __future__ import annotations

from types import SimpleNamespace

from app.services.mobile_portal import list_teachers_for_child


class _ScalarList:
    def __init__(self, rows):
        self._rows = rows

    def __iter__(self):
        return iter(self._rows)


class _FakeDB:
    def __init__(self, *, link, assignments, timetable, subjects, users, class_subjects=None):
        self.link = link
        self.assignments = assignments
        self.timetable = timetable
        self.subjects = subjects
        self.users = users
        self.class_subjects = class_subjects or []
        self._n = 0

    def get(self, model, pk):
        name = getattr(model, "__name__", str(model))
        if name == "ClassSection":
            return self.link
        if name == "Subject":
            return self.subjects.get(pk)
        if name == "User":
            return self.users.get(pk)
        return None

    def scalars(self, _stmt):
        self._n += 1
        # 1: ClassSubject map, 2: TeacherAssignment, 3: ClassTimetableEntry
        if self._n == 1:
            return _ScalarList(self.class_subjects)
        if self._n == 2:
            return _ScalarList(self.assignments)
        return _ScalarList(self.timetable)


def _student(**kwargs):
    base = dict(id=12, user_id=54, class_section_id=2, session_year_id=2, school_id=1)
    base.update(kwargs)
    return SimpleNamespace(**base)


def test_teachers_empty_list_when_no_assignments_for_section():
    """Vishal / Class 5-A: assignments exist for other sections only → [] not error shape."""
    db = _FakeDB(
        link=SimpleNamespace(id=2, class_id=2, deleted_at=None),
        assignments=[],
        timetable=[],
        subjects={},
        users={},
        class_subjects=[],
    )
    school = SimpleNamespace(id=1)
    out = list_teachers_for_child(db, school, _student())
    assert out["error"] is False
    assert out["data"] == []


def test_teachers_subject_teacher_shape_from_assignments():
    teacher = SimpleNamespace(
        id=4,
        first_name="Anita",
        last_name="Sharma",
        country_code="+91",
        mobile="9999999999",
        email="anita@example.com",
        gender="female",
        image="",
        dob=None,
        current_address=None,
        permanent_address=None,
        status=1,
        reset_request=0,
        school_id=1,
        created_at=None,
        updated_at=None,
        deleted_at=None,
    )
    subject = SimpleNamespace(
        id=1,
        name="English",
        code="ENG",
        bg_color="#fff",
        image="",
        medium_id=1,
        type="Theory",
        school_id=1,
        deleted_at=None,
    )
    assignment = SimpleNamespace(
        id=10,
        teacher_user_id=4,
        subject_id=1,
        class_section_id=2,
        session_year_id=2,
        school_id=1,
        deleted_at=None,
    )
    class_subject = SimpleNamespace(id=99, subject_id=1, class_id=2, school_id=1, deleted_at=None)
    db = _FakeDB(
        link=SimpleNamespace(id=2, class_id=2, deleted_at=None),
        assignments=[assignment],
        timetable=[],
        subjects={1: subject},
        users={4: teacher},
        class_subjects=[class_subject],
    )
    out = list_teachers_for_child(db, SimpleNamespace(id=1), _student())
    assert out["error"] is False
    assert isinstance(out["data"], list)
    assert len(out["data"]) == 1
    row = out["data"][0]
    assert row["teacher_id"] == 4
    assert row["subject_id"] == 1
    assert row["class_section_id"] == 2
    assert row["class_subject_id"] == 99
    assert row["teacher"]["full_name"] == "Anita Sharma"
    assert row["subject"]["name_with_type"] == "English - Theory"


def test_teachers_include_timetable_pair_when_no_assignment_row():
    teacher = SimpleNamespace(
        id=7,
        first_name="Ravi",
        last_name="Kumar",
        country_code=None,
        mobile=None,
        email=None,
        gender=None,
        image="",
        dob=None,
        current_address=None,
        permanent_address=None,
        status=1,
        reset_request=0,
        school_id=1,
        created_at=None,
        updated_at=None,
        deleted_at=None,
    )
    subject = SimpleNamespace(
        id=3,
        name="Science",
        code="SCI",
        bg_color="#0f0",
        image="",
        medium_id=1,
        type="Theory",
        school_id=1,
        deleted_at=None,
    )
    tt = SimpleNamespace(
        id=55,
        teacher_user_id=7,
        subject_id=3,
        class_section_id=2,
        session_year_id=2,
        school_id=1,
        deleted_at=None,
    )
    db = _FakeDB(
        link=SimpleNamespace(id=2, class_id=2, deleted_at=None),
        assignments=[],
        timetable=[tt],
        subjects={3: subject},
        users={7: teacher},
        class_subjects=[],
    )
    out = list_teachers_for_child(db, SimpleNamespace(id=1), _student())
    assert out["error"] is False
    assert len(out["data"]) == 1
    assert out["data"][0]["teacher"]["full_name"] == "Ravi Kumar"
    assert out["data"][0]["subject"]["name"] == "Science"


def test_teachers_route_accepts_student_id_query_param():
    from app.main import app
    from tests_offline.route_index import iter_api_routes

    matches = [
        route
        for path, route in iter_api_routes(app)
        if path == "/api/teachers" and "GET" in (route.methods or set())
    ]
    assert matches, "GET /api/teachers is not registered"
    names = set()
    for route in matches:
        names.update(p.name for p in route.dependant.query_params)
    assert "student_id" in names
    assert "child_id" in names
