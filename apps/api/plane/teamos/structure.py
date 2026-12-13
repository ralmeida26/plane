# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Structure: the company's levels, departments and roles, and what each level and role may do.

Every member of the workspace reads it (GET .../structure/); only the instance admin changes it
(permissions.py, Access.require_chart_editor), whatever their role in the workspace. Each change is checked against the
role map first (rolemap.py, the check_* methods), so a refusal says why; it is saved with its audit row
in one transaction, and the answer is the whole structure as it now is, so a page redraws from it.

Rebuilt from test-plane's org/orgchart.py (the levels, departments and roles endpoints). Nothing is
deleted: a level, department or role is retired, and the names stay free for new ones.
"""

import uuid

from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from . import workspace_settings
from .errors import TeamosError
from .models import Department, Level, Person, Role
from .permissions import workspace_today
from .rolemap import LEVEL_NAME_LIMIT, PERMISSIONS, RoleMap, RuleError, parse_ladder
from .views import WorkspaceEndpoint

DEPARTMENT_NAME_LIMIT = ROLE_NAME_LIMIT = 160
ROLE_DESCRIPTION_LIMIT = 1000
LADDER_LIMIT = 4000
ASSIGN_SCOPES = ("own", "named", "any")
VISIBILITY_SCOPES = ("self", "own", "below", "all")
# What the Structure page calls each setting, for the audit trail.
LABELS = {
    "can_create_tickets": "Create tickets",
    "can_create_projects": "Create projects",
    "can_assign": "Assign work",
    "can_reassign": "Reassign work",
    "can_edit_chart": "Manage the company set-up",
    "assign_scope": "Assigns to",
    "assign_departments": "Named departments",
    "visibility_scope": "Sees",
}
OWN_FIELDS = PERMISSIONS + ("assign_scope", "visibility_scope")


# ---- reading the request ----------------------------------------------------------------------
def invalid(field, message, code="invalid", status_code=400):
    """A refused input, with the reason for its field (errors.py: "fields")."""
    if field is None:
        return TeamosError(message, code=code, status=status_code)
    return TeamosError(message, code=code, status=status_code, fields={field: message})


def body_of(request):
    if not isinstance(request.data, dict):
        raise invalid(None, "Send the change as a JSON object.")
    return request.data


def name_in(body, field, limit, what):
    """A name: text, spaces trimmed, not empty, at most `limit` characters."""
    value = body.get(field)
    if not isinstance(value, str) or not value.strip():
        raise invalid(field, f"Type a name for the {what}.")
    value = " ".join(value.split())
    if len(value) > limit:
        raise invalid(field, f"The name of a {what} is at most {limit} characters long.")
    return value


def id_in(body, field, required=False):
    """An id of one of our rows, or None."""
    value = body.get(field)
    if value in (None, ""):
        if required:
            raise invalid(field, f"{field} is required.")
        return None
    try:
        return uuid.UUID(str(value))
    except ValueError:
        raise invalid(field, f"{field} must be an id, not {value!r}.") from None


def ids_in(body, field):
    value = body.get(field)
    if not isinstance(value, list):
        raise invalid(field, f"{field} must be a list of ids.")
    return [id_in({field: item}, field, required=True) for item in value]


def permission_fields(body, rolemap):
    """The settings of a level or a role present in the body, checked. None clears one: back to the
    level's setting, or to what the role map implies. assign_departments is a list of department ids
    (the departments, besides its own, a holder may assign to when assign_scope is "named")."""
    out = {}
    for key in PERMISSIONS:
        if key in body:
            if body[key] is not None and not isinstance(body[key], bool):
                raise invalid(key, f"{LABELS[key]} must be true, false or null (automatic).")
            out[key] = body[key]
    for key, allowed in (("assign_scope", ASSIGN_SCOPES), ("visibility_scope", VISIBILITY_SCOPES)):
        if key in body:
            if body[key] is not None and body[key] not in allowed:
                raise invalid(key, f"{LABELS[key]} must be one of {', '.join(allowed)}, or null (automatic).")
            out[key] = body[key]
    if "assign_departments" in body:
        if body["assign_departments"] is None:
            out["assign_departments"] = []
        else:
            departments = ids_in(body, "assign_departments")
            if any(d not in rolemap.departments for d in departments):
                raise invalid("assign_departments", "A named department does not exist, or it has been retired.")
            out["assign_departments"] = departments
    return out


def save_permissions(row, fields):
    """Sets the settings on a Level or Role and saves it; assign_departments goes to its join table."""
    departments = fields.pop("assign_departments", None)
    for key, value in fields.items():
        setattr(row, key, value)
    row.save()
    if departments is not None:
        row.assign_departments.set(departments)


def rule(check, *args):
    """Runs a role map check, and answers what it returns; a broken rule is refused with its reason."""
    try:
        return check(*args)
    except RuleError as exc:
        raise TeamosError(str(exc), code="breaks_the_chart", status=status.HTTP_409_CONFLICT) from None


def taken(model, name, except_id=None, **scope):
    return model.objects.filter(retired_at__isnull=True, name__iexact=name, **scope).exclude(id=except_id).exists()


def description_in(body):
    """A role's short description: optional, trimmed, and at most ROLE_DESCRIPTION_LIMIT characters."""
    value = body.get("description")
    if value is None:
        return ""
    if not isinstance(value, str):
        raise invalid("description", "description must be text.")
    value = value.strip()
    if len(value) > ROLE_DESCRIPTION_LIMIT:
        raise invalid("description", f"Keep the description to {ROLE_DESCRIPTION_LIMIT} characters.")
    return value


def active_in(body):
    value = body.get("is_active")
    if not isinstance(value, bool):
        raise invalid("is_active", "is_active must be true or false.")
    return value


def role_name_taken(name, workspace, except_id=None):
    """The refusal when another role of the company already has this name, in any department."""
    other = (
        Role.objects.filter(workspace=workspace, retired_at__isnull=True, name__iexact=name)
        .exclude(id=except_id)
        .select_related("department")
        .first()
    )
    if other:
        raise invalid(
            "name",
            f'The company already has a role called "{other.name}", in "{other.department.name}".',
            "conflict",
            409,
        )


def quoted(names):
    return " > ".join(names)


# ---- the answer -------------------------------------------------------------------------------
def own_settings(row):
    out = {key: row[key] for key in OWN_FIELDS}
    out["assign_departments"] = list(row.get("assign_departments") or [])
    return out


def structure_of(access):
    """The whole structure of the workspace, as the Structure page draws it."""
    rolemap = RoleMap.load(access.workspace.id, workspace_today(access.workspace))
    levels = sorted(rolemap.levels.values(), key=lambda level: level["rank"])
    departments = sorted(rolemap.departments.values(), key=lambda d: d["name"].lower())
    lead_roles = {d["lead_role_id"] for d in departments if d["lead_role_id"]}
    rank = {level["id"]: level["rank"] for level in levels}
    roles = sorted(
        rolemap.roles.values(),
        key=lambda r: (rolemap.departments[r["department_id"]]["name"].lower(), rank[r["level_id"]], r["name"].lower()),
    )

    def person(p):
        return {"id": p["id"], "full_name": p["full_name"]} if p else None

    def role(r):
        values, sources = rolemap.role_permissions(r["id"])
        return {
            "id": r["id"],
            "name": r["name"],
            "description": r.get("description") or "",
            "is_active": not r.get("deactivated_at"),
            "department_id": r["department_id"],
            "level_id": r["level_id"],
            "reports_to_role_id": r["reports_to_role_id"] if r["reports_to_role_id"] in rolemap.roles else None,
            "acting_person": person(rolemap.active.get(r["acting_person_id"])),
            "holders": [person(p) for p in rolemap.holders(r["id"])],
            "member_count": len(rolemap.holders(r["id"])),
            "is_lead": r["id"] in lead_roles,
            "leads_others": rolemap.leads_others(r["id"]),
            "settings": own_settings(r),
            "permissions": values,
            "sources": sources,
        }

    return {
        "can_edit": access.edits_chart,
        "edit_refusal": access.chart_refusal(),
        "can_assign": access.assigns_designations,
        "terms": workspace_settings.terms(access.workspace),
        "levels": [
            {
                "id": level["id"],
                "name": level["name"],
                "rank": level["rank"],
                "role_count": sum(1 for r in roles if r["level_id"] == level["id"]),
                "settings": own_settings(level),
            }
            for level in levels
        ],
        "departments": [
            {
                "id": d["id"],
                "name": d["name"],
                "lead_role_id": d["lead_role_id"],
                "lead_person": person(rolemap.department_lead(d["id"])),
                "parent_id": rolemap.department_parent_id(d["id"]),
                "path": rolemap.department_path(d["id"]),
                "role_count": sum(1 for r in roles if r["department_id"] == d["id"]),
                "member_count": len(rolemap.department_members(d["id"])),
            }
            for d in departments
        ],
        "roles": [role(r) for r in roles],
        # Who is in the chart today, to choose an acting holder from.
        "people": [
            {"id": p["id"], "full_name": p["full_name"], "role_id": p["role_id"]}
            for p in sorted(rolemap.active.values(), key=lambda p: p["full_name"].lower())
        ],
    }


def tree_of(rolemap):
    """The roles as a tree: each role with who holds it and the roles that report to it, tops first.
    The roles at each step are top level first, then by name."""

    def person(p):
        return {"id": p["id"], "full_name": p["full_name"]} if p else None

    def node(role, seen):
        seen = seen | {role["id"]}
        department = rolemap.departments[role["department_id"]]
        level = rolemap.levels[role["level_id"]]
        return {
            "id": role["id"],
            "name": role["name"],
            "department": {"id": department["id"], "name": department["name"]},
            "level": {"id": level["id"], "name": level["name"], "rank": level["rank"]},
            "holders": [person(p) for p in rolemap.holders(role["id"])],
            "acting_person": person(rolemap.active.get(role["acting_person_id"])),
            "children": [
                node(child, seen) for child in rolemap.ordered(rolemap.children(role["id"])) if child["id"] not in seen
            ],
        }

    return [node(role, frozenset()) for role in rolemap.ordered(rolemap.tops())]


# ---- the views --------------------------------------------------------------------------------
class StructureEndpoint(WorkspaceEndpoint):
    """A view of the structure. A change needs the instance admin and answers with the structure."""

    def editing(self):
        """The workspace and its role map as it is now, once the user may change it."""
        self.access.require_chart_editor()
        workspace = self.access.workspace
        return workspace, RoleMap.load(workspace.id, workspace_today(workspace))

    def answer(self, status_code=status.HTTP_200_OK, **extra):
        return Response({**extra, "structure": structure_of(self.access)}, status=status_code)

    def record(self, action, entity_type, entity_id, summary, before=None, after=None):
        self.access.record("chart", action, entity_type, entity_id, summary, before, after)


class StructureRead(StructureEndpoint):
    """GET /api/teamos/workspaces/<slug>/structure/: levels top first, departments and roles by name."""

    def get(self, request, slug):
        return Response(structure_of(self.access), status=status.HTTP_200_OK)


class StructureTree(StructureEndpoint):
    """GET /api/teamos/workspaces/<slug>/structure/tree/: the reporting lines of the workspace's roles as
    a tree, for the visual tree. Each node: the role, its department and level, who holds it, its acting
    holder, and the roles that report to it (children). Every member reads it."""

    def get(self, request, slug):
        workspace = self.access.workspace
        rolemap = RoleMap.load(workspace.id, workspace_today(workspace))
        return Response({"tree": tree_of(rolemap)}, status=status.HTTP_200_OK)


def changed(before, after):
    return [key for key in after if before.get(key) != after[key]]


def settings_of(row):
    """The settings of a level or role row as the role map has them, for the audit trail."""
    out = {key: row.get(key) for key in OWN_FIELDS}
    out["assign_departments"] = sorted(str(d) for d in row.get("assign_departments") or [])
    return out


def what_changed(keys):
    """The changed fields in words: a setting by its label, else the field ("reports to role")."""
    return ", ".join(LABELS.get(key) or key.removesuffix("_id").replace("_", " ") for key in keys)


# ---- levels -----------------------------------------------------------------------------------
class LevelList(StructureEndpoint):
    """POST .../structure/levels/: add a level. Body: name, position (1 is the top; the bottom when
    left out), and any settings."""

    @transaction.atomic
    def post(self, request, slug):
        workspace, rolemap = self.editing()
        body = body_of(request)
        name = name_in(body, "name", LEVEL_NAME_LIMIT, "level")
        if taken(Level, name, workspace=workspace):
            raise invalid("name", f'There is already a level called "{name}".', "conflict", 409)
        position = body.get("position")
        count = len(rolemap.levels)
        if position is None:
            position = count + 1
        elif not isinstance(position, int) or isinstance(position, bool) or position < 1:
            raise invalid("position", "position must be a whole number from 1 (the top).")
        position = min(position, count + 1)
        fields = permission_fields(body, rolemap)
        Level.objects.filter(workspace=workspace, retired_at__isnull=True, rank__gte=position).update(
            rank=F("rank") + 1
        )
        level = Level(workspace=workspace, name=name, rank=position)
        save_permissions(level, fields)
        self.record("level_added", "level", level.id, f'Added the level "{name}" at position {position}')
        return self.answer(status.HTTP_201_CREATED, id=level.id)


class LevelOrder(StructureEndpoint):
    """POST .../structure/levels/order/: put the levels in a new order. Body: order, every level's id,
    top first."""

    @transaction.atomic
    def post(self, request, slug):
        workspace, rolemap = self.editing()
        order = ids_in(body_of(request), "order")
        rule(rolemap.check_level_order, order)
        before = [level["name"] for level in sorted(rolemap.levels.values(), key=lambda level: level["rank"])]
        for rank, level_id in enumerate(order, start=1):
            Level.objects.filter(id=level_id).update(rank=rank, updated_at=timezone.now())
        after = [rolemap.levels[level_id]["name"] for level_id in order]
        if after != before:
            self.record(
                "levels_reordered",
                "level",
                None,
                f"Put the levels in a new order: {quoted(after)}",
                {"order": before},
                {"order": after},
            )
        return self.answer()


class LevelLadder(StructureEndpoint):
    """POST .../structure/levels/ladder/: type the ladder in one line, top first ("Director > Manager >
    Staff"). Levels that do not exist yet are added; when the line names every level, the ladder also
    takes its order. Body: line."""

    @transaction.atomic
    def post(self, request, slug):
        workspace, rolemap = self.editing()
        line = body_of(request).get("line")
        if not isinstance(line, str) or len(line) > LADDER_LIMIT:
            raise invalid(
                "line", f"Type the levels from the top down, separated by >, in at most {LADDER_LIMIT} characters."
            )
        names = parse_ladder(line)
        if not names:
            raise invalid("line", "Type the levels from the top down, separated by >.")
        existing = {level["name"].lower(): level["id"] for level in rolemap.levels.values()}
        added, rank = [], len(existing)
        for name in names:
            if name.lower() not in existing:
                rank += 1
                existing[name.lower()] = Level.objects.create(workspace=workspace, name=name, rank=rank).id
                added.append(name)
        if added:
            self.record("levels_added", "level", None, f"Added the levels {quoted(added)}", None, {"levels": added})
        if len(names) == len(existing):
            # The line names every level: it is also the order.
            order = [existing[name.lower()] for name in names]
            rolemap = RoleMap.load(workspace.id, workspace_today(workspace))
            rule(rolemap.check_level_order, order)
            for i, level_id in enumerate(order, start=1):
                Level.objects.filter(id=level_id).update(rank=i, updated_at=timezone.now())
        return self.answer(added=added)


class LevelDetail(StructureEndpoint):
    """PATCH .../structure/levels/<id>/: rename a level or change its settings.
    DELETE: retire it, once no role is on it."""

    def level(self, workspace, rolemap, level_id):
        if level_id not in rolemap.levels:
            raise TeamosError("This level does not exist, or it has been retired.", code="not_found", status=404)
        return Level.objects.get(id=level_id, workspace=workspace)

    @transaction.atomic
    def patch(self, request, slug, level_id):
        workspace, rolemap = self.editing()
        level = self.level(workspace, rolemap, level_id)
        body = body_of(request)
        fields = permission_fields(body, rolemap)
        before = {"name": level.name, **settings_of(rolemap.levels[level_id])}
        if "name" in body:
            name = name_in(body, "name", LEVEL_NAME_LIMIT, "level")
            if taken(Level, name, level.id, workspace=workspace):
                raise invalid("name", f'There is already a level called "{name}".', "conflict", 409)
            level.name = name
        save_permissions(level, dict(fields))
        after = {"name": level.name, **{k: v for k, v in fields.items() if k != "assign_departments"}}
        if "assign_departments" in fields:
            after["assign_departments"] = sorted(str(d) for d in fields["assign_departments"])
        keys = changed(before, after)
        if keys:
            self.record(
                "level_changed",
                "level",
                level.id,
                f'Changed the level "{before["name"]}": {what_changed(keys)}',
                {k: before[k] for k in keys},
                {k: after[k] for k in keys},
            )
        return self.answer()

    @transaction.atomic
    def delete(self, request, slug, level_id):
        workspace, rolemap = self.editing()
        level = self.level(workspace, rolemap, level_id)
        rule(rolemap.check_retire_level, level_id)
        level.retired_at = timezone.now()
        level.save()
        Level.objects.filter(workspace=workspace, retired_at__isnull=True, rank__gt=level.rank).update(
            rank=F("rank") - 1
        )
        self.record("level_retired", "level", level.id, f'Retired the level "{level.name}"')
        return self.answer()


# ---- departments ------------------------------------------------------------------------------
def lead_role_in(body, rolemap, department_id):
    """The lead role of a department: one of its own roles, or None."""
    role_id = id_in(body, "lead_role_id")
    if role_id is None:
        return None
    role = rolemap.roles.get(role_id)
    if not role:
        raise invalid("lead_role_id", "The lead role does not exist, or it has been retired.")
    if role["department_id"] != department_id:
        raise invalid("lead_role_id", "A department's lead role must be one of its own roles.")
    return role_id


class DepartmentList(StructureEndpoint):
    """POST .../structure/departments/: add a department. Body: name."""

    @transaction.atomic
    def post(self, request, slug):
        workspace, _ = self.editing()
        name = name_in(body_of(request), "name", DEPARTMENT_NAME_LIMIT, "department")
        if taken(Department, name, workspace=workspace):
            raise invalid("name", f'There is already a department called "{name}".', "conflict", 409)
        department = Department.objects.create(workspace=workspace, name=name)
        self.record("department_added", "department", department.id, f'Added the department "{name}"')
        return self.answer(status.HTTP_201_CREATED, id=department.id)


class DepartmentEndpoint(StructureEndpoint):
    def department(self, workspace, rolemap, department_id):
        if department_id not in rolemap.departments:
            raise TeamosError("This department does not exist, or it has been retired.", code="not_found", status=404)
        return Department.objects.get(id=department_id, workspace=workspace)


def move_roles(rolemap, role_ids, target):
    """Moves roles into another department, where a role's name may be used only once."""
    names = {r["name"].lower() for r in rolemap.roles.values() if r["department_id"] == target.id}
    for role_id in role_ids:
        name = rolemap.roles[role_id]["name"]
        if name.lower() in names:
            raise TeamosError(
                f'"{target.name}" already has a role called "{name}": rename one of them first.',
                code="conflict",
                status=409,
            )
        names.add(name.lower())
    Role.objects.filter(id__in=role_ids).update(department=target, updated_at=timezone.now())


class DepartmentDetail(DepartmentEndpoint):
    """PATCH .../structure/departments/<id>/: rename it or choose its lead role (lead_role_id).
    DELETE: retire it, once no role belongs to it."""

    @transaction.atomic
    def patch(self, request, slug, department_id):
        workspace, rolemap = self.editing()
        department = self.department(workspace, rolemap, department_id)
        body = body_of(request)
        said = []
        before, after = {}, {}
        if "name" in body:
            name = name_in(body, "name", DEPARTMENT_NAME_LIMIT, "department")
            if taken(Department, name, department.id, workspace=workspace):
                raise invalid("name", f'There is already a department called "{name}".', "conflict", 409)
            if name != department.name:
                said.append(f'renamed it "{name}"')
                before["name"], after["name"] = department.name, name
                department.name = name
        if "lead_role_id" in body:
            lead = lead_role_in(body, rolemap, department_id)
            if lead != department.lead_role_id:
                said.append(
                    f'made "{rolemap.roles[lead]["name"]}" its lead role' if lead else "took its lead role away"
                )
                before["lead_role_id"], after["lead_role_id"] = department.lead_role_id, lead
                department.lead_role_id = lead
        department.save()
        if said:
            self.record(
                "department_changed",
                "department",
                department.id,
                f'Changed the department "{before.get("name", department.name)}": {"; ".join(said)}',
                before,
                after,
            )
        return self.answer()

    @transaction.atomic
    def delete(self, request, slug, department_id):
        workspace, rolemap = self.editing()
        department = self.department(workspace, rolemap, department_id)
        rule(rolemap.check_retire_department, department_id)
        department.retired_at, department.lead_role = timezone.now(), None
        department.save()
        self.record("department_retired", "department", department.id, f'Retired the department "{department.name}"')
        return self.answer()


class DepartmentMerge(DepartmentEndpoint):
    """POST .../structure/departments/<id>/merge/: move its roles, and the people in them, into another
    department (into_department_id), and retire it. It remembers where it went."""

    @transaction.atomic
    def post(self, request, slug, department_id):
        workspace, rolemap = self.editing()
        department = self.department(workspace, rolemap, department_id)
        into_id = id_in(body_of(request), "into_department_id", required=True)
        if into_id == department_id:
            raise invalid("into_department_id", "A department cannot be merged into itself.")
        if into_id not in rolemap.departments:
            raise invalid("into_department_id", "The department to merge into does not exist, or it has been retired.")
        target = Department.objects.get(id=into_id)
        role_ids = [r["id"] for r in rolemap.roles.values() if r["department_id"] == department_id]
        move_roles(rolemap, role_ids, target)
        department.retired_at, department.merged_into, department.lead_role = timezone.now(), target, None
        department.save()
        self.record(
            "department_merged",
            "department",
            department.id,
            f'Merged the department "{department.name}" into "{target.name}" '
            f"({len(role_ids)} {'role' if len(role_ids) == 1 else 'roles'} moved)",
            {"role_ids": role_ids},
            {"merged_into": target.id},
        )
        return self.answer(moved=len(role_ids))


class DepartmentSplit(DepartmentEndpoint):
    """POST .../structure/departments/<id>/split/: move some of its roles (role_ids) into a new
    department (name), whose lead role (lead_role_id) is one of them or none."""

    @transaction.atomic
    def post(self, request, slug, department_id):
        workspace, rolemap = self.editing()
        department = self.department(workspace, rolemap, department_id)
        body = body_of(request)
        name = name_in(body, "name", DEPARTMENT_NAME_LIMIT, "department")
        if taken(Department, name, workspace=workspace):
            raise invalid("name", f'There is already a department called "{name}".', "conflict", 409)
        role_ids = ids_in(body, "role_ids")
        if not role_ids:
            raise invalid("role_ids", "Choose at least one role to move into the new department.")
        if any(rolemap.roles.get(r, {}).get("department_id") != department_id for r in role_ids):
            raise invalid("role_ids", f'Every role to move must belong to "{department.name}".')
        lead = id_in(body, "lead_role_id")
        if lead is not None and lead not in role_ids:
            raise invalid("lead_role_id", "The new department's lead role must be one of the roles that move.")
        new = Department.objects.create(workspace=workspace, name=name, lead_role_id=lead)
        Role.objects.filter(id__in=role_ids).update(department=new, updated_at=timezone.now())
        if department.lead_role_id in role_ids:
            department.lead_role = None
            department.save()
        self.record(
            "department_split",
            "department",
            department.id,
            f'Split the department "{name}" out of "{department.name}" '
            f"({len(role_ids)} {'role' if len(role_ids) == 1 else 'roles'} moved)",
            {"role_ids": role_ids},
            {"department_id": new.id},
        )
        return self.answer(status.HTTP_201_CREATED, id=new.id, moved=len(role_ids))


# ---- roles ------------------------------------------------------------------------------------
def acting_in(body, rolemap):
    acting = id_in(body, "acting_person_id")
    if acting is not None and acting not in rolemap.active:
        raise invalid("acting_person_id", "The acting holder must be someone who is in the org chart today.")
    return acting


class RoleList(StructureEndpoint):
    """POST .../structure/roles/: add a role. Body: name, department_id, level_id, reports_to_role_id,
    acting_person_id, make_lead, and any settings. A department's first role becomes its lead role."""

    @transaction.atomic
    def post(self, request, slug):
        workspace, rolemap = self.editing()
        body = body_of(request)
        name = name_in(body, "name", ROLE_NAME_LIMIT, "role")
        department_id = id_in(body, "department_id", required=True)
        if department_id not in rolemap.departments:
            raise invalid("department_id", "The department does not exist, or it has been retired.")
        department = rolemap.departments[department_id]
        level_id = id_in(body, "level_id", required=True)
        reports_to = id_in(body, "reports_to_role_id")
        role_name_taken(name, workspace)
        description = description_in(body)
        rule(rolemap.check_reports_to, None, level_id, reports_to)
        acting = acting_in(body, rolemap)
        fields = permission_fields(body, rolemap)
        role = Role(
            workspace=workspace,
            name=name,
            description=description,
            department_id=department_id,
            level_id=level_id,
            reports_to_role_id=reports_to,
            acting_person_id=acting,
        )
        save_permissions(role, fields)
        first = not any(r["department_id"] == department_id for r in rolemap.roles.values())
        lead = body.get("make_lead") is True or (first and department["lead_role_id"] is None)
        if lead:
            Department.objects.filter(id=department_id).update(lead_role=role, updated_at=timezone.now())
        above = rolemap.roles.get(reports_to)
        reporting = f'"{above["name"]}"' if above else "no one"
        self.record(
            "role_added",
            "role",
            role.id,
            f'Added the role "{name}" in "{department["name"]}" on the level "{rolemap.level_name(level_id)}", '
            f"reporting to {reporting}" + (" (its lead role)" if lead else ""),
        )
        return self.answer(status.HTTP_201_CREATED, id=role.id)


class RoleDetail(StructureEndpoint):
    """PATCH .../structure/roles/<id>/: change its name, department, level, the role it reports to, its
    acting holder, its settings, or make it its department's lead role (make_lead).
    DELETE: retire it, once nobody holds it and no role reports to it."""

    def role(self, workspace, rolemap, role_id):
        if role_id not in rolemap.roles:
            raise TeamosError("This role does not exist, or it has been retired.", code="not_found", status=404)
        return Role.objects.get(id=role_id, workspace=workspace)

    @transaction.atomic
    def patch(self, request, slug, role_id):
        workspace, rolemap = self.editing()
        role = self.role(workspace, rolemap, role_id)
        body = body_of(request)
        current = rolemap.roles[role_id]
        before = {
            "name": role.name,
            "description": role.description,
            "is_active": role.deactivated_at is None,
            "department_id": role.department_id,
            "level_id": role.level_id,
            "reports_to_role_id": role.reports_to_role_id,
            "acting_person_id": role.acting_person_id,
            **settings_of(current),
        }
        fields = permission_fields(body, rolemap)
        if "department_id" in body:
            department_id = id_in(body, "department_id", required=True)
            if department_id not in rolemap.departments:
                raise invalid("department_id", "The department does not exist, or it has been retired.")
            role.department_id = department_id
        if "name" in body:
            role.name = name_in(body, "name", ROLE_NAME_LIMIT, "role")
        if "name" in body:
            role_name_taken(role.name, workspace, role.id)
        if "description" in body:
            role.description = description_in(body)
        if "is_active" in body:
            # Deactivated: those who hold it keep it, and nobody new is given it.
            active = active_in(body)
            if active != (role.deactivated_at is None):
                role.deactivated_at = None if active else timezone.now()
        if "level_id" in body:
            role.level_id = id_in(body, "level_id", required=True)
            rule(rolemap.check_level_of_role, role_id, role.level_id)
        if "reports_to_role_id" in body:
            role.reports_to_role_id = id_in(body, "reports_to_role_id")
        if "level_id" in body or "reports_to_role_id" in body:
            rule(rolemap.check_reports_to, role_id, role.level_id, role.reports_to_role_id)
        if "acting_person_id" in body:
            role.acting_person_id = acting_in(body, rolemap)
        save_permissions(role, dict(fields))
        if role.department_id != before["department_id"]:
            # A lead role that moves out of its department leads it no more.
            Department.objects.filter(lead_role=role).exclude(id=role.department_id).update(
                lead_role=None, updated_at=timezone.now()
            )
        made_lead = body.get("make_lead") is True
        if made_lead:
            Department.objects.filter(id=role.department_id).update(lead_role=role, updated_at=timezone.now())
        after = {
            "name": role.name,
            "description": role.description,
            "is_active": role.deactivated_at is None,
            "department_id": role.department_id,
            "level_id": role.level_id,
            "reports_to_role_id": role.reports_to_role_id,
            "acting_person_id": role.acting_person_id,
            **{k: v for k, v in fields.items() if k != "assign_departments"},
        }
        if "assign_departments" in fields:
            after["assign_departments"] = sorted(str(d) for d in fields["assign_departments"])
        keys = changed(before, after)
        if keys or made_lead:
            what = (
                what_changed(keys)
                + ("; " if keys and made_lead else "")
                + ("made it the lead role" if made_lead else "")
            )
            self.record(
                "role_changed",
                "role",
                role.id,
                f'Changed the role "{before["name"]}": {what}',
                {k: before[k] for k in keys},
                {**{k: after[k] for k in keys}, **({"make_lead": True} if made_lead else {})},
            )
        return self.answer()

    @transaction.atomic
    def delete(self, request, slug, role_id):
        workspace, rolemap = self.editing()
        role = self.role(workspace, rolemap, role_id)
        rule(rolemap.check_retire_role, role_id)
        Department.objects.filter(lead_role=role).update(lead_role=None, updated_at=timezone.now())
        # A person whose own reporting line named this role follows the role map again.
        Person.objects.filter(reports_to_role=role).update(reports_to_role=None, updated_at=timezone.now())
        role.retired_at, role.acting_person = timezone.now(), None
        role.save()
        self.record("role_retired", "role", role.id, f'Retired the role "{role.name}"')
        return self.answer()
