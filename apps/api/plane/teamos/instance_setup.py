# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Who may set up God mode on a new installation: the address in TEAMOS_ADMIN_EMAIL (plane.env), when it is set.

Plane makes whoever first sends God mode's setup form (/god-mode/) the instance admin. On a server others can reach,
anyone who opens it before the owner does takes the installation. With TEAMOS_ADMIN_EMAIL set, a marked line in
Plane's setup view (InstanceAdminSignUpEndpoint) sends any other address back to the form, which says "Invalid
address. Please contact your admin." (apps/admin/teamos/setup-refusal.ts). Left empty, Plane's own way stays. Once
an instance admin exists, Plane refuses the form anyway, so the setting no longer matters, and changing it changes
nothing.

The redirect carries only a code (teamos_refusal); the form has the words, so a link cannot put text of its own on
God mode's page. Neither the setting's name nor its address is shown there. A setting that is not an address lets
nobody set it up, and says so in the api's log, for whoever runs the installation.
"""

import logging
import os
from urllib.parse import urlencode, urljoin

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.http import HttpResponseRedirect

from .plane import AUTHENTICATION_ERROR_CODES, AuthenticationException, auth_base_host

VARIABLE = "TEAMOS_ADMIN_EMAIL"
NOT_THIS_ADDRESS = "not_admin_email"
BAD_SETTING = "bad_admin_email"

log = logging.getLogger("plane.teamos")


def admin_email():
    """The address in TEAMOS_ADMIN_EMAIL, in lower case, or None when it is not set."""
    return os.environ.get(VARIABLE, "").strip().lower() or None


def refusal_code(email):
    """Why this address may not set up God mode (NOT_THIS_ADDRESS or BAD_SETTING), or None when it may."""
    wanted = admin_email()
    if wanted is None:
        return None
    try:
        validate_email(wanted)
    except ValidationError:
        log.warning("%s is not an email address: nobody can set up God mode until it is corrected.", VARIABLE)
        return BAD_SETTING
    return None if (email or "").strip().lower() == wanted else NOT_THIS_ADDRESS


def refuse(request, email):
    """For Plane's setup view: back to the form with what was typed (but the password) and the reason, or None."""
    code = refusal_code(email)
    if code is None:
        return None
    exc = AuthenticationException(
        error_code=AUTHENTICATION_ERROR_CODES["INVALID_ADMIN_EMAIL"],
        error_message="INVALID_ADMIN_EMAIL",
        payload={
            "email": email,
            "first_name": request.POST.get("first_name", ""),
            "last_name": request.POST.get("last_name", ""),
            "company_name": request.POST.get("company_name", ""),
            "is_telemetry_enabled": request.POST.get("is_telemetry_enabled", True),
            "teamos_refusal": code,
        },
    )
    return HttpResponseRedirect(
        urljoin(auth_base_host(request=request, is_admin=True), "?" + urlencode(exc.get_error_dict()))
    )
