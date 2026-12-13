# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""What the org chart and a project's template say about creating, checked in Plane's own create views.
Rebuilt from test-plane's org/templates.py (refuse_if_role_may_not_create, refuse_if_missing,
assignee_problem), which checked Plane's requests in its proxy.

- "Create tickets: No" for a person's role (or its level) on the org chart: Plane's work item create views
  (the web app's, a draft's move to a project, the public API's) refuse them with 403.
- "Create projects: No": Plane's project create views (the web app's and the public API's) refuse them.
- A template's rules for a new work item (work_items.check_create): its required fields must have a value, and
  its assignee rule must be met: someone assigned when an assignee is required, and, for a role rule, only
  whoever holds the role (its acting holder while it is vacant). Refused with 400 and the reason.

An admin of the workspace may always create (rolemap.py gives them every permission).
"""

from rest_framework import status
from rest_framework.response import Response

MAY_NOT_CREATE = "MAY_NOT_CREATE"
RULES = "TEMPLATE_RULES"


def access_of(user, workspace):
    from .permissions import Access  # here: Plane's views import this module while Django loads

    return Access.of(user, workspace.slug)


def refusal_for(access, permission, what):
    """None, or 403 "<what> not created: you may not …" when the org chart does not allow it."""
    reason = access.refusal(permission) if access else None
    if not reason:
        return None
    return Response(
        {"error": f"{what} not created: y{reason[1:]}", "error_code": MAY_NOT_CREATE}, status=status.HTTP_403_FORBIDDEN
    )


def refuse_work_item(access):
    return refusal_for(access, "can_create_tickets", "Work item")


def refuse_project(user, workspace):
    """Called by Plane's project create views (marked lines) before they save."""
    return refusal_for(access_of(user, workspace), "can_create_projects", "Project")


# ---- a template's rules -----------------------------------------------------------------------------
def and_list(items, quote=True):
    items = [f'"{item}"' if quote else item for item in items]
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def given_assignees(data, api):
    """The ids the request assigns: assignee_ids from the web app, assignees from the public API."""
    raw = data.get("assignees" if api else "assignee_ids") if hasattr(data, "get") else None
    out = []
    for value in raw if isinstance(raw, list) else []:
        value = str(value.get("id") if isinstance(value, dict) else value)
        if value not in out:
            out.append(value)
    return out


def effective_assignees(project, data, api):
    """Whom Plane will assign: those the request names that can be assigned in the project; with none, the
    project's default assignee when it can be (Plane's create serializers do the same)."""
    from .work_item_templates import assignable

    members = {str(m.member_id) for m in assignable(project)}
    kept = [a for a in given_assignees(data, api) if a in members]
    if kept:
        return kept
    default = str(project.default_assignee_id) if project.default_assignee_id else None
    return [default] if default and default in members else []


def assignee_problem(access, project, template, assignees):
    """None, or what the new work item must still be under the template's assignee rule."""
    from .plane import User
    from .work_item_templates import roles_with_holders

    role_ids = [str(r) for r in template.assignee_roles.values_list("id", flat=True)]
    required = template.assignee_required
    if not role_ids:
        return "be assigned to somebody" if required and not assignees else None
    if not required and not assignees:
        return None
    roles = roles_with_holders(access, project, role_ids)
    if not roles:
        return (
            "be assigned to the holder of a role that is no longer in the org chart, so the template's assignee "
            "rule cannot be met: change it under Templates in the project's settings"
        )
    allowed = {str(h["user_id"]) for r in roles for h in r["holders"] if h["in_project"]}

    def holders(role):
        if not role["holders"]:
            return f"the {role['name']} (nobody holds this role in the org chart today)"
        names = [
            h["name"] + ("" if h["in_project"] else f", who is not a member of the {project.name} project")
            for h in role["holders"]
        ]
        return f"the {role['name']} ({' or '.join(names)})"

    who = " or ".join(holders(role) for role in roles)
    if not assignees:
        if not allowed:
            return f"be assigned to {who}; fill the role on the org chart, or add its holder to the project, first"
        return f"be assigned to {who}"
    wrong = [a for a in assignees if a not in allowed]
    if not wrong:
        return None
    users = {str(u.id): u for u in User.objects.filter(id__in=wrong)}
    names = [
        " ".join(x for x in (users[w].first_name, users[w].last_name) if x) or users[w].display_name
        for w in wrong
        if w in users
    ] or ["someone else"]
    holds = "that role" if len(roles) == 1 else "those roles"
    verb = "does" if len(names) == 1 else "do"
    return f"be assigned to {who} only, and {and_list(names, quote=False)} {verb} not hold {holds}"


def fill_in_the_form(missing):
    return f"Fill {'it' if len(missing) == 1 else 'them'} in the create form."


def template_refusal(access, project, template, missing, assignees, fill=fill_in_the_form):
    """None, or 400 with what the template requires that the new work item does not have. fill says, for the
    missing fields, where to give them: the create form, unless the caller knows better (an inbound webhook)."""
    problem = assignee_problem(access, project, template, assignees) if access else None
    if not missing and not problem:
        return None
    text = f'Work item not created: the {project.name} template "{template.name}"'
    if missing:
        text += f" requires {and_list(missing)}. {fill(missing)}"
    if problem:
        text += (" It must also " if missing else " says a new work item must ") + problem + "."
    return Response(
        {"error": text, "error_code": RULES, "template": template.name, "missing": missing},
        status=status.HTTP_400_BAD_REQUEST,
    )
