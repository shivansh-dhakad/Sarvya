"""Blueprint registration."""
from __future__ import annotations


def register_blueprints(app) -> None:
    api = app.config["API_PREFIX"]

    from app.routes import (
        analytics,
        audit_logs,
        auth,
        dashboard,
        events,
        files,
        health,
        hotspots,
        jurisdictions,
        notifications,
        reports,
        road_segments,
        scoring,
        teams,
        tickets,
        users,
    )

    app.register_blueprint(health.bp, url_prefix=api)
    app.register_blueprint(files.bp, url_prefix=api)
    app.register_blueprint(auth.bp, url_prefix=f"{api}/auth")
    app.register_blueprint(users.bp, url_prefix=f"{api}/users")
    app.register_blueprint(jurisdictions.bp, url_prefix=f"{api}/jurisdictions")
    app.register_blueprint(road_segments.bp, url_prefix=f"{api}/road-segments")
    app.register_blueprint(reports.bp, url_prefix=f"{api}/reports")
    app.register_blueprint(tickets.bp, url_prefix=f"{api}/tickets")
    app.register_blueprint(hotspots.bp, url_prefix=f"{api}/hotspots")
    app.register_blueprint(scoring.bp, url_prefix=f"{api}/scoring")
    app.register_blueprint(notifications.bp, url_prefix=f"{api}/notifications")
    app.register_blueprint(audit_logs.bp, url_prefix=f"{api}/audit-logs")
    app.register_blueprint(dashboard.bp, url_prefix=f"{api}/dashboard")
    app.register_blueprint(teams.bp, url_prefix=f"{api}/teams")
    app.register_blueprint(events.bp, url_prefix=f"{api}/events")
    app.register_blueprint(analytics.bp, url_prefix=f"{api}/analytics")
