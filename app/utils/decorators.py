"""Role-based access control."""
from functools import wraps

from flask import abort, redirect, request, url_for
from flask_login import current_user

from .errors import ApiError


def _require(role_check, json: bool):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not current_user.is_authenticated:
                if json:
                    raise ApiError("Sign in to continue.", 401)
                return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
            if not role_check(current_user):
                if json:
                    raise ApiError("You don't have permission to do that.", 403)
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    return decorator


customer_required = _require(lambda u: not u.is_admin, json=False)
admin_required = _require(lambda u: u.is_admin, json=False)
api_login_required = _require(lambda u: True, json=True)
api_customer_required = _require(lambda u: not u.is_admin, json=True)
api_admin_required = _require(lambda u: u.is_admin, json=True)
