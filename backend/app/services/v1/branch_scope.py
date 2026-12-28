"""Per-request branch isolation for school admins.

Routes that take a ``BranchContext`` filter by branch themselves. Many school-admin
routes never did, so an admin limited to one branch could read and change another
branch's records, and creates in a multi-branch school failed for lack of a branch.

``bind_branch_scope`` stores the signed-in admin's branch rights on the request's
session. While bound:

* an admin limited to some branches only loads, updates or deletes rows of those
  branches (rows with no branch are school-wide and stay visible);
* a new row takes the branch of the record it belongs to (its student, class section,
  exam, trip...), and otherwise the branch the request is working in;
* writing a row into a branch the admin may not use is refused.

Sessions without a bound scope (apps, background jobs, super admin) are not filtered.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

from sqlalchemy import event, or_
from sqlalchemy.orm import ORMExecuteState, Session, with_loader_criteria

from app.core.database import Base

_KEY = "branch_scope"
# Uniqueness checks and code generators must see the whole school.
ALL_BRANCHES = {"all_branches": True}


@dataclass
class BranchScope:
    school_id: int
    # None: every branch of the school (full School Admin).
    allowed: tuple[int, ...] | None
    resolve_active: Callable[[], int]
    _active: int | None = None

    def active_branch_id(self) -> int:
        if self._active is None:
            self._active = int(self.resolve_active())
        return self._active

    def permits(self, branch_id: int) -> bool:
        return self.allowed is None or int(branch_id) in self.allowed


def current_scope(db: Session) -> BranchScope | None:
    scope = getattr(db, "info", {}).get(_KEY)
    return scope if isinstance(scope, BranchScope) else None


def bind_branch_scope(db: Session, user, header_branch_id: int | None) -> None:
    """Attach the admin's branch rights to this request's session."""
    from app.services.v1 import rbac
    from app.services.v1.school_branches import allowed_branch_ids_for_user, resolve_branch_context

    if user.school_id is None:
        return
    allowed: tuple[int, ...] | None = None
    if rbac.ADMIN_ROLE_SCHOOL not in rbac.effective_roles(db, user):
        allowed = tuple(allowed_branch_ids_for_user(db, user)[0])
    db.info[_KEY] = BranchScope(
        school_id=int(user.school_id),
        allowed=allowed,
        resolve_active=lambda: resolve_branch_context(
            db, user, header_branch_id=header_branch_id
        ).branch_id,
    )


@lru_cache(maxsize=256)
def _branch_criteria(allowed: tuple[int, ...]) -> tuple:
    return tuple(
        with_loader_criteria(
            mapper.class_,
            or_(mapper.class_.branch_id.in_(allowed), mapper.class_.branch_id.is_(None)),
            include_aliases=True,
        )
        for mapper in Base.registry.mappers
        if "branch_id" in mapper.columns
    )


@event.listens_for(Session, "do_orm_execute")
def _limit_to_allowed_branches(state: ORMExecuteState) -> None:
    scope = current_scope(state.session)
    if scope is None or scope.allowed is None:
        return
    # Refreshing a loaded row or following a relationship stays within rows already allowed.
    if state.is_column_load or state.is_relationship_load:
        return
    if not (state.is_select or state.is_update or state.is_delete):
        return
    if state.execution_options.get("all_branches"):
        return
    state.statement = state.statement.options(*_branch_criteria(scope.allowed))


@lru_cache(maxsize=1)
def _models_by_table() -> dict[str, type]:
    return {
        mapper.local_table.name: mapper.class_
        for mapper in Base.registry.mappers
        if "branch_id" in mapper.columns
    }


# Tables that hold these ids without a database foreign key.
_PARENT_BY_COLUMN = {
    "student_id": "students",
    "class_section_id": "class_sections",
    "staff_id": "staffs",
}


def _parent_links(table) -> list[tuple[str, str]]:
    """(column, parent table) pairs for one table; the student or class section comes first."""
    links = [
        (name, parent)
        for name, parent in _PARENT_BY_COLUMN.items()
        if name in table.columns and table.name != parent
    ]
    known = {name for name, _ in links}
    for column in table.columns:
        for fk in column.foreign_keys:
            parent = fk.target_fullname.split(".")[0]
            if column.name not in known and parent != table.name and parent in _models_by_table():
                links.append((column.name, parent))
                known.add(column.name)
    return links


def inherited_branch_id(session: Session, obj) -> int | None:
    """Branch of the record a new row belongs to, or None when it has no such record."""
    for column, parent in _parent_links(obj.__table__):
        parent_id = getattr(obj, column, None)
        if parent_id is None:
            continue
        row = session.get(_models_by_table()[parent], parent_id, execution_options=ALL_BRANCHES)
        branch_id = getattr(row, "branch_id", None)
        if branch_id is not None and getattr(row, "school_id", None) == getattr(
            obj, "school_id", None
        ):
            return int(branch_id)
    return None
