# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The role map as plain data, and what follows from it: who manages whom, who leads a team, and
what a person may do.

RoleMap works on plain dicts, with no database, so it is tested on its own; RoleMap.load reads one
workspace's rows. Nothing here looks at a name: every rule reads positions in the tree and the order
of the levels, so it holds for any company's chart (ADR 0006). Ported from test-plane's
org/rolemap.py; its checks of a change to the chart come with the org chart pages.
"""

PERMISSIONS = ("can_create_tickets", "can_create_projects", "can_assign", "can_reassign", "can_edit_chart")
SCOPES = ("assign_scope", "assign_departments", "visibility_scope")
# What a refusal says the person may not do.
PERMISSION_ACTIONS = {
    "can_create_tickets": "create tickets",
    "can_create_projects": "create projects",
    "can_assign": "assign work",
    "can_reassign": "reassign work",
    "can_edit_chart": "edit the org chart",
}
# A workspace admin may do everything.
ALL_PERMISSIONS = {
    "can_create_tickets": True,
    "can_create_projects": True,
    "can_assign": True,
    "can_reassign": True,
    "can_edit_chart": True,
    "assign_scope": "any",
    "assign_departments": [],
    "visibility_scope": "all",
}
# Someone who is not in the chart today: what any Plane member may do, and no more.
NO_PERMISSIONS = {
    "can_create_tickets": True,
    "can_create_projects": True,
    "can_assign": False,
    "can_reassign": False,
    "can_edit_chart": False,
    "assign_scope": "own",
    "assign_departments": [],
    "visibility_scope": "self",
}


class RoleMap:
    def __init__(self, levels, departments, roles, people, today):
        """levels, departments and roles: rows that are not retired, as dicts of their columns (ids in
        *_id keys, and assign_departments as a list). people: every row; who is in the chart today is
        decided here from start_date and end_date."""
        self.today = today
        self.levels = {row["id"]: row for row in levels}
        self.departments = {row["id"]: row for row in departments}
        self.roles = {row["id"]: row for row in roles}
        self.people = {row["id"]: row for row in people}
        self.active = {pid: p for pid, p in self.people.items() if self.is_active(p) and p["role_id"] in self.roles}
        self._holders = {}
        for p in sorted(self.active.values(), key=lambda p: (p["start_date"], (p["full_name"] or "").lower())):
            self._holders.setdefault(p["role_id"], []).append(p)
        self._children = {}
        for role in self.roles.values():
            if role.get("reports_to_role_id") in self.roles:
                self._children.setdefault(role["reports_to_role_id"], []).append(role)
        self._managers = None

    @classmethod
    def load(cls, workspace_id, today):
        """The role map of one workspace, read with the ORM."""
        from .models import Department, Level, Person, Role

        fields = ("id", "name") + PERMISSIONS + ("assign_scope", "visibility_scope")
        levels = list(Level.objects.filter(workspace_id=workspace_id, retired_at__isnull=True).values(*fields, "rank"))
        roles = list(
            Role.objects.filter(workspace_id=workspace_id, retired_at__isnull=True).values(
                *fields, "department_id", "level_id", "reports_to_role_id", "acting_person_id"
            )
        )
        departments = list(
            Department.objects.filter(workspace_id=workspace_id, retired_at__isnull=True).values(
                "id", "name", "lead_role_id"
            )
        )
        people = list(
            Person.objects.filter(workspace_id=workspace_id).values(
                "id", "user_id", "full_name", "role_id", "reports_to_role_id", "start_date", "end_date"
            )
        )
        # The named departments of a level or a role. None, not [], when it names none: the level's
        # list (or what the role map implies) then applies.
        for rows, through, key in (
            (levels, Level.assign_departments.through, "level_id"),
            (roles, Role.assign_departments.through, "role_id"),
        ):
            named = {}
            for owner, dept in through.objects.filter(department__workspace_id=workspace_id).values_list(
                key, "department_id"
            ):
                named.setdefault(owner, []).append(dept)
            for row in rows:
                row["assign_departments"] = named.get(row["id"])
        return cls(levels, departments, roles, people, today)

    # ---- people in the chart ----------------------------------------------------------------
    def is_active(self, person):
        return person["start_date"] <= self.today and (
            person.get("end_date") is None or person["end_date"] > self.today
        )

    def person_of_user(self, user_id):
        """The person a Plane login is linked to, while they are in the chart."""
        return next((p for p in self.active.values() if p.get("user_id") == user_id), None)

    def holders(self, role_id):
        return list(self._holders.get(role_id, []))

    def effective_holders(self, role_id):
        """The people who hold a role, or its acting holder while it is vacant."""
        held = self.holders(role_id)
        if held:
            return held
        role = self.roles.get(role_id)
        acting = self.active.get(role.get("acting_person_id")) if role else None
        return [acting] if acting else []

    # ---- the tree of roles ------------------------------------------------------------------
    def children(self, role_id):
        return list(self._children.get(role_id, []))

    def roles_below(self, role_id):
        out, stack, seen = [], [role_id], {role_id}
        while stack:
            for child in self.children(stack.pop()):
                if child["id"] not in seen:
                    seen.add(child["id"])
                    out.append(child)
                    stack.append(child["id"])
        return out

    # ---- reporting lines --------------------------------------------------------------------
    def reporting_role_id(self, person):
        """The role a person reports to: their own override, else what the role map says."""
        if person.get("reports_to_role_id") in self.roles:
            return person["reports_to_role_id"]
        role = self.roles.get(person["role_id"])
        return role.get("reports_to_role_id") if role else None

    def resolve_holder(self, role_id, exclude_id=None):
        """Who answers for a role today: a holder, else the acting holder, else whoever answers for the
        role above. This keeps everyone under a vacant role reachable."""
        seen = set()
        while role_id in self.roles and role_id not in seen:
            seen.add(role_id)
            for p in self.effective_holders(role_id):
                if p["id"] != exclude_id:
                    return p
            role_id = self.roles[role_id].get("reports_to_role_id")
        return None

    def manager_of(self, person):
        if person["id"] not in self.active:
            return None
        return self.resolve_holder(self.reporting_role_id(person), exclude_id=person["id"])

    def managers(self):
        if self._managers is None:
            self._managers = {}
            for p in self.active.values():
                manager = self.manager_of(p)
                self._managers[p["id"]] = manager["id"] if manager else None
        return self._managers

    def reports_of(self, person_id):
        return [self.active[pid] for pid, mid in self.managers().items() if mid == person_id]

    # ---- departments ------------------------------------------------------------------------
    def department_of(self, person):
        role = self.roles.get(person["role_id"])
        return self.departments.get(role["department_id"]) if role else None

    def department_parent_id(self, department_id):
        """The department above: the department of the role this department's lead role reports to."""
        dept = self.departments.get(department_id)
        lead = self.roles.get(dept.get("lead_role_id")) if dept else None
        seen = set()
        while lead and lead["id"] not in seen:
            seen.add(lead["id"])
            above = self.roles.get(lead.get("reports_to_role_id"))
            if not above:
                return None
            if above["department_id"] != department_id:
                return above["department_id"] if above["department_id"] in self.departments else None
            lead = above
        return None

    def departments_below(self, department_id):
        out, stack, seen = [], [department_id], {department_id}
        parents = {d: self.department_parent_id(d) for d in self.departments}
        while stack:
            current = stack.pop()
            for dept, parent in parents.items():
                if parent == current and dept not in seen:
                    seen.add(dept)
                    out.append(dept)
                    stack.append(dept)
        return out

    def department_lead(self, department_id):
        dept = self.departments.get(department_id)
        return self.resolve_holder(dept.get("lead_role_id")) if dept and dept.get("lead_role_id") else None

    # ---- permissions ------------------------------------------------------------------------
    def leads_others(self, role_id):
        """True when other roles report to this role, or it is a department's lead role."""
        return bool(self.children(role_id)) or any(d.get("lead_role_id") == role_id for d in self.departments.values())

    def auto_permissions(self, role_id):
        """What the role map alone implies, wherever neither the level nor the role sets a value.
        Whoever leads others may assign and reassign in their own department, and sees it and every
        department below; the top of the chart sees and assigns everywhere; everybody may create
        tickets and projects, as any Plane member may; editing the chart is never automatic."""
        role = self.roles[role_id]
        leads = self.leads_others(role_id)
        top = leads and role.get("reports_to_role_id") not in self.roles
        return {
            "can_create_tickets": True,
            "can_create_projects": True,
            "can_assign": leads,
            "can_reassign": leads,
            "can_edit_chart": False,
            "assign_scope": "any" if top else "own",
            "assign_departments": [],
            "visibility_scope": "all" if top else ("below" if leads else "self"),
        }

    def role_permissions(self, role_id):
        """What a role may do, and where each value comes from: the role's own setting ("role"), else
        its level's ("level"), else what the role map implies ("auto")."""
        role = self.roles.get(role_id)
        level = self.levels.get(role["level_id"]) if role else None
        if not level:
            return dict(NO_PERMISSIONS), dict.fromkeys(NO_PERMISSIONS, "not_in_chart")
        auto, values, sources = self.auto_permissions(role_id), {}, {}
        for key in PERMISSIONS + SCOPES:
            if role.get(key) is not None:
                values[key], sources[key] = role[key], "role"
            elif level.get(key) is not None:
                values[key], sources[key] = level[key], "level"
            else:
                values[key], sources[key] = auto[key], "auto"
        values["assign_departments"] = list(values["assign_departments"] or [])
        return values, sources

    def permissions(self, person, is_admin=False):
        """(values, sources) for a person, or for a workspace admin."""
        if is_admin:
            return dict(ALL_PERMISSIONS), dict.fromkeys(ALL_PERMISSIONS, "admin")
        if not person or person["id"] not in self.active:
            return dict(NO_PERMISSIONS), dict.fromkeys(NO_PERMISSIONS, "not_in_chart")
        return self.role_permissions(person["role_id"])

    def visible_department_ids(self, person, is_admin=False):
        """The departments whose work and people this person may see. None means all."""
        scope = self.permissions(person, is_admin)[0]["visibility_scope"]
        if scope == "all":
            return None
        if not person or scope == "self":
            return []
        own = self.roles[person["role_id"]]["department_id"]
        return [own] + (self.departments_below(own) if scope == "below" else [])

    def assignable_department_ids(self, person, is_admin=False):
        """The departments whose members this person may assign work to. None means any."""
        values = self.permissions(person, is_admin)[0]
        if not (values["can_assign"] or values["can_reassign"]):
            return []
        if values["assign_scope"] == "any":
            return None
        own = [self.roles[person["role_id"]]["department_id"]] if person else []
        if values["assign_scope"] == "named":
            return own + [d for d in values["assign_departments"] if d in self.departments and d not in own]
        return own
