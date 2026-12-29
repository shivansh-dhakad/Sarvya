"""Maintenance ticket endpoints for authority and administrator users."""
from __future__ import annotations

from flask import Blueprint, current_app, g, request

from app.middleware.auth import authenticate
from app.middleware.rbac import require_roles, require_roles_or_permission
from app.services import repair_service, scoring_service, ticket_service
from app.utils.http import json_body
from app.utils.responses import created_response, paginated_response, success_response
from app.utils.validators import parse_pagination

bp = Blueprint("tickets", __name__)


@bp.get("")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def list_tickets():
    page, per_page = parse_pagination(
        request.args, current_app.config["DEFAULT_PAGE_SIZE"], current_app.config["MAX_PAGE_SIZE"]
    )
    items, total = ticket_service.list_tickets(
        g.current_user,
        status=request.args.get("status") or None,
        priority=request.args.get("priority") or None,
        damage_type=request.args.get("damage_type") or None,
        jurisdiction_id=request.args.get("jurisdiction_id") or request.args.get("ward") or None,
        date_from=request.args.get("date_from") or None,
        date_to=request.args.get("date_to") or None,
        sort=request.args.get("sort") or None,
        order=request.args.get("order") or None,
        search=request.args.get("search") or None,
        page=page,
        per_page=per_page,
    )
    return paginated_response(
        [ticket.to_summary() for ticket in items], page=page, per_page=per_page, total=total
    )


@bp.post("")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def create_ticket():
    ticket = ticket_service.create_ticket(g.current_user, json_body())
    return created_response(ticket_service.serialize_ticket(ticket), message="Ticket created.")


@bp.get("/<uuid:ticket_id>")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def get_ticket(ticket_id):
    ticket = ticket_service.get_ticket(g.current_user, ticket_id)
    return success_response(ticket_service.serialize_ticket(ticket))


@bp.patch("/<uuid:ticket_id>")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def update_ticket(ticket_id):
    ticket = ticket_service.update_ticket(g.current_user, ticket_id, json_body())
    return success_response(ticket_service.serialize_ticket(ticket), message="Ticket updated.")


@bp.get("/<uuid:ticket_id>/explanation")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def get_ticket_explanation(ticket_id):
    ticket = ticket_service.get_ticket(g.current_user, ticket_id)
    return success_response(scoring_service.ticket_explanation(ticket))


@bp.get("/<uuid:ticket_id>/investigation")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def get_investigation(ticket_id):
    return success_response(ticket_service.get_investigation(g.current_user, ticket_id))


@bp.post("/<uuid:ticket_id>/investigation/notes")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def add_investigation_note(ticket_id):
    note = ticket_service.add_investigation_note(g.current_user, ticket_id, json_body())
    return created_response(note, message="Investigation note recorded.")


@bp.post("/<uuid:ticket_id>/reports/<uuid:report_id>/review")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def review_ticket_report(ticket_id, report_id):
    data = ticket_service.review_ticket_report(g.current_user, ticket_id, report_id, json_body())
    return success_response(data, message="Report review recorded.")


@bp.post("/<uuid:ticket_id>/escalate")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def escalate_ticket(ticket_id):
    ticket = ticket_service.escalate_ticket(g.current_user, ticket_id, json_body())
    return success_response(ticket_service.serialize_ticket(ticket), message="Ticket escalated.")


@bp.post("/<uuid:ticket_id>/status")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def change_status(ticket_id):
    ticket = ticket_service.change_status(g.current_user, ticket_id, json_body())
    return success_response(ticket_service.serialize_ticket(ticket), message="Ticket status updated.")


@bp.post("/<uuid:ticket_id>/assignments")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def assign_ticket(ticket_id):
    ticket = ticket_service.assign_ticket(g.current_user, ticket_id, json_body())
    return created_response(ticket_service.serialize_ticket(ticket), message="Ticket assigned.")


@bp.patch("/<uuid:ticket_id>/assignments/<uuid:assignment_id>")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def update_assignment(ticket_id, assignment_id):
    ticket = ticket_service.update_assignment(g.current_user, ticket_id, assignment_id, json_body())
    return success_response(ticket_service.serialize_ticket(ticket), message="Assignment updated.")


def _evidence_payload() -> dict:
    if (request.mimetype or "").startswith("multipart/form-data"):
        return request.form.to_dict(flat=True)
    return request.get_json(silent=True) or {}


@bp.post("/<uuid:ticket_id>/evidence")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def add_evidence(ticket_id):
    file_storage = request.files.get("file")
    payload = _evidence_payload()
    evidence = ticket_service.add_evidence(
        g.current_user,
        ticket_id,
        file_storage,
        evidence_type=payload.get("evidence_type") or request.form.get("evidence_type"),
        note=payload.get("note") or request.form.get("note"),
        payload=payload,
    )
    return created_response(evidence, message="Repair evidence added.")


@bp.post("/<uuid:ticket_id>/repair-evidence")
@bp.post("/<uuid:ticket_id>/evidence/after")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def upload_after_repair_evidence(ticket_id):
    """Upload after-repair evidence with GPS metadata and run automatic verification checks."""
    file_storage = request.files.get("file") or request.files.get("image") or request.files.get("photo")
    evidence = repair_service.upload_after_repair_evidence(
        g.current_user, ticket_id, file_storage, _evidence_payload()
    )
    return created_response(evidence, message="After-repair evidence submitted for verification.")


@bp.get("/<uuid:ticket_id>/verification")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def get_verification(ticket_id):
    ticket = ticket_service.get_ticket(g.current_user, ticket_id)
    latest = repair_service.latest_after_evidence(ticket)
    settings = scoring_service.get_active_settings()
    deadline = repair_service.reporter_feedback_deadline(ticket, settings)
    return success_response(
        {
            "ticket_id": str(ticket.id),
            "ticket_number": ticket.ticket_number,
            "status": ticket.status.value,
            "repair_submitted_at": ticket.repair_submitted_at.isoformat() if ticket.repair_submitted_at else None,
            "verification_started_at": ticket.verification_started_at.isoformat() if ticket.verification_started_at else None,
            "approved_at": ticket.approved_at.isoformat() if ticket.approved_at else None,
            "closed_at": ticket.closed_at.isoformat() if ticket.closed_at else None,
            "reopened_at": ticket.reopened_at.isoformat() if ticket.reopened_at else None,
            "reopen_count": ticket.reopen_count or 0,
            "feedback_deadline": deadline.isoformat() if deadline else None,
            "feedback_window_hours": settings["reporter_feedback_window_hours"],
            "feedback": [item.to_dict() for item in (ticket.feedback or [])],
            "evidence": [repair_service.serialize_evidence_with_url(item) for item in ticket.evidence if not item.is_deleted],
            "latest_evidence_id": str(latest.id) if latest else None,
            "latest_evidence_status": latest.verification_status if latest else None,
            "can_approve": bool(latest and not repair_service._validate_evidence_for_approval(latest)),
            "blocking_issues": repair_service._validate_evidence_for_approval(latest) if latest else ["No after-repair evidence submitted."],
        }
    )


@bp.post("/<uuid:ticket_id>/verification/start")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def start_verification(ticket_id):
    ticket = repair_service.start_verification(g.current_user, ticket_id, json_body())
    return success_response(ticket_service.serialize_ticket(ticket), message="Verification started.")


@bp.post("/<uuid:ticket_id>/verification/decision")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def verification_decision(ticket_id):
    ticket = repair_service.decide_verification(g.current_user, ticket_id, json_body())
    return success_response(ticket_service.serialize_ticket(ticket), message="Verification decision recorded.")


@bp.post("/<uuid:ticket_id>/verification/timeout-decision")
@bp.post("/<uuid:ticket_id>/reviewer-decision")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def reviewer_timeout_decision(ticket_id):
    ticket = repair_service.reviewer_timeout_decision(g.current_user, ticket_id, json_body())
    return success_response(ticket_service.serialize_ticket(ticket), message="Reviewer decision recorded.")


@bp.post("/<uuid:ticket_id>/close")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def close_ticket(ticket_id):
    ticket = repair_service.close_ticket(g.current_user, ticket_id, json_body())
    return success_response(ticket_service.serialize_ticket(ticket), message="Ticket closed.")


@bp.post("/<uuid:ticket_id>/reopen")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def reopen_ticket(ticket_id):
    ticket = repair_service.reopen_ticket(g.current_user, ticket_id, json_body())
    return success_response(ticket_service.serialize_ticket(ticket), message="Ticket reopened.")


@bp.post("/<uuid:ticket_id>/reports")
@authenticate
@require_roles_or_permission("tickets.manage", "authority")
def link_reports(ticket_id):
    ticket = ticket_service.link_reports_to_ticket(g.current_user, ticket_id, json_body())
    return success_response(ticket_service.serialize_ticket(ticket), message="Reports merged into ticket.")


@bp.get("/<uuid:ticket_id>/track")
@authenticate
@require_roles_or_permission("tickets.manage", "citizen", "authority")
def track_ticket(ticket_id):
    return success_response(ticket_service.get_ticket_tracking(g.current_user, ticket_id))


@bp.post("/<uuid:ticket_id>/feedback")
@authenticate
@require_roles("citizen")
def submit_feedback(ticket_id):
    result = ticket_service.submit_citizen_feedback(g.current_user, ticket_id, json_body())
    return created_response(result, message=result["message"])
