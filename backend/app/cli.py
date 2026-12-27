"""Flask CLI commands: seed defaults and bootstrap the first administrator."""
from __future__ import annotations

import click
from flask.cli import with_appcontext

from app.extensions import db
from app.models import User, UserRole
from app.services import scoring_service
from app.services.auth_service import AuthService, find_user_by_email
from app.utils.validators import Validator


def register_cli(app) -> None:
    app.cli.add_command(seed)
    app.cli.add_command(seed_demo)
    app.cli.add_command(create_admin)
    app.cli.add_command(inference_dispatch)
    app.cli.add_command(inference_recover)
    app.cli.add_command(inference_process_pending)
    app.cli.add_command(inference_worker)
    app.cli.add_command(inference_health_cmd)


@click.command("seed")
@with_appcontext
def seed():
    """Seed the default scoring configuration."""
    config = scoring_service.ensure_default_configuration()
    click.echo(f"Active scoring configuration: {config.name} v{config.version} ({len(config.factors)} factors)")


@click.command("seed-demo")
@with_appcontext
def seed_demo():
    """Create 3 demo accounts (citizen, authority, admin) and a demo jurisdiction."""
    from app.services import demo_service

    result = demo_service.seed_demo_accounts()
    click.echo(f"Demo jurisdiction: {result['jurisdiction']} ({result['jurisdiction_code']})")
    for account in result["accounts"]:
        state = "created" if account["email"] in result["created"] else "already exists"
        click.echo(f"  {account['label']:<13} {account['email']} / {result['password']}  [{state}]")


@click.command("create-admin")
@click.option("--email", envvar="ADMIN_EMAIL", prompt=True, help="Administrator email.")
@click.option("--password", envvar="ADMIN_PASSWORD", prompt=True, hide_input=True, confirmation_prompt=True)
@click.option("--full-name", envvar="ADMIN_FULL_NAME", default="Platform Administrator", show_default=True)
@with_appcontext
def create_admin(email, password, full_name):
    """Create the first administrator account (administrators cannot self-register)."""
    validator = Validator({"email": email, "password": password, "full_name": full_name})
    clean_email = validator.email()
    clean_password = validator.password()
    clean_name = validator.string("full_name", required=True, min_len=2, max_len=120)
    validator.validate()

    if find_user_by_email(clean_email) is not None:
        raise click.ClickException("A user with this email already exists.")

    user = AuthService().create_staff_user(
        email=clean_email, password=clean_password, full_name=clean_name, role=UserRole.ADMIN
    )
    click.echo(f"Administrator created: {user.email} ({user.id})")


# --------------------------------------------------------------------------- Phase 2 inference


@click.command("inference-dispatch")
@with_appcontext
def inference_dispatch():
    """Hand due PENDING inference jobs (the transactional outbox) to the queue backend."""
    from app.services.inference import jobs

    result = jobs.dispatch_pending_jobs()
    click.echo(
        f"Dispatched {result['dispatched']} of {result['candidates']} pending job(s); "
        f"enqueue failures: {result['enqueue_failures']}"
    )


@click.command("inference-recover")
@with_appcontext
def inference_recover():
    """Recover stale or lost inference jobs and dispatch due pending jobs."""
    from app.services.inference import jobs

    result = jobs.recover_stale_jobs()
    click.echo("Recovery: " + ", ".join(f"{key}={value}" for key, value in result.items()))


@click.command("inference-process-pending")
@click.option("--limit", default=50, show_default=True, type=int)
@with_appcontext
def inference_process_pending(limit):
    """Process due inference jobs synchronously (development helper; no worker needed)."""
    from app.services.inference import jobs

    result = jobs.process_pending_jobs(limit=limit)
    click.echo("Processed: " + ", ".join(f"{key}={value}" for key, value in result.items()))


@click.command("inference-worker")
@click.option("--burst", is_flag=True, help="Process queued jobs, then exit.")
@click.option("--worker-id", default=None, help="Stable worker id (default: hostname + pid).")
def inference_worker(burst, worker_id):
    """Run the dedicated Redis + RQ inference worker (loads both models once)."""
    from app.services.inference.worker import main as worker_main

    args: list[str] = []
    if burst:
        args.append("--burst")
    if worker_id:
        args += ["--worker-id", worker_id]
    raise SystemExit(worker_main(args))


@click.command("inference-health")
@with_appcontext
def inference_health_cmd():
    """Print queue, worker and job health as JSON."""
    import json

    from app.services.inference.health import inference_health_detail

    click.echo(json.dumps(inference_health_detail(), indent=2))
