"""HTTP dispatcher for the GENESIS production API.

``app.py`` forwards every ``/api/cosmos/*`` request to ``cosmos_api``, which
delegates the ``genesis`` subtree here — the same pure
``(method, path, query, body) → (status, payload)`` contract the other COSMOS
dispatchers use, so it is directly unit-testable without the server.
"""

from __future__ import annotations

import json

from . import cosmos_common as common
from . import genesis
from . import genesis_publish as publish_service
from . import genesis_render as render_service
from . import genesis_store as store
from . import genesis_style_clone as style_clone
from . import genesis_webgl_render as webgl_service
from . import studio_workspaces
from . import studio_media
from . import youtube_common as youtube_common
from . import youtube_production
from . import youtube_script_projects

PREFIX = "/api/cosmos/genesis"


def _fail(exc):
    if isinstance(exc, (common.CosmosError,)):
        payload = {"error": exc.message, "code": exc.code}
        for attr in ("execution_id", "recommendation_id", "project_id"):
            value = getattr(exc, attr, None)
            if value:
                payload[attr] = value
        return exc.status if 400 <= exc.status <= 599 else 400, payload
    if isinstance(exc, render_service.RenderError):
        return exc.status if 400 <= exc.status <= 599 else 400, {"error": exc.message, "code": exc.code}
    if isinstance(exc, publish_service.PublishError):
        return exc.status if 400 <= exc.status <= 599 else 400, {"error": exc.message, "code": exc.code}
    if isinstance(exc, studio_workspaces.WorkspaceError):
        return exc.status if 400 <= exc.status <= 599 else 400, {"error": exc.message, "code": exc.code}
    if isinstance(exc, youtube_common.YoutubeError):
        return exc.status if 400 <= exc.status <= 599 else 400, {"error": exc.message, "code": exc.code}
    if isinstance(exc, youtube_production.ProductionError):
        return exc.status if 400 <= exc.status <= 599 else 400, {"error": exc.message, "code": exc.code}
    return 500, {"error": common.clean_text(str(exc), "Error", 500) or "genesis_error", "code": "genesis_error"}


def handle(method, path, query=None, body=None):
    if not path.startswith(PREFIX):
        return 404, {"error": "Not found.", "code": "not_found"}
    subpath = path[len(PREFIX):].strip("/")
    parts = [part for part in subpath.split("/") if part]
    query = query or {}
    try:
        if method == "GET":
            return _get(parts, query)
        if method == "POST":
            return _post(parts, body or {}, query)
        if method == "PATCH":
            return _patch(parts, body or {})
        if method == "DELETE":
            return _delete(parts)
        return 405, {"error": "Method not allowed.", "code": "method_not_allowed"}
    except Exception as exc:
        return _fail(exc)


def _query(query, name, default=None):
    try:
        values = query.get(name, [default])
        return values[0] if values else default
    except AttributeError:
        return default


# ---------------------------------------------------------------------------
# GET
# ---------------------------------------------------------------------------
def _get(parts, query):
    if not parts or parts[0] == "overview":
        return 200, overview()

    if parts[0] == "queue":
        return 200, genesis.queue(
            division=_query(query, "division"),
            query=_query(query, "q"),
        )

    if parts[0] == "drafts":
        try:
            from . import script_auto

            script_auto.recover_stale()  # heal entries left by an old process
        except Exception:
            pass
        if len(parts) == 1:
            return 200, genesis.drafts(
                division=_query(query, "division"),
                query=_query(query, "q"),
            )
        return 404, {"error": "Not found.", "code": "not_found"}

    if parts[0] == "script-providers":
        if len(parts) == 1:
            return 200, {"providers": youtube_script_projects.providers()}
        return 404, {"error": "Not found.", "code": "not_found"}

    if parts[0] == "projects":
        if len(parts) == 1:
            return 200, {
                "projects": genesis.list_projects(
                    division=_query(query, "division"),
                    status=_query(query, "status"),
                    query=_query(query, "q"),
                    include_archived=_query(query, "include_archived") in ("1", "true"),
                    limit=int(_query(query, "limit") or 100),
                ),
            }
        if len(parts) == 2:
            project = store.get_project(parts[1], include_deleted=True)
            return 200, {
                "project": project,
                "renders": store.list_renders(project_id=project["id"], limit=100),
                "publications": store.list_publications(project_id=project["id"], limit=100),
                "media": genesis.project_media(project),
            }
        return 404, {"error": "Not found.", "code": "not_found"}

    if parts[0] == "media":
        ids = [part.strip() for part in str(_query(query, "ids") or "").split(",") if part.strip()]
        if not ids:
            return 400, {"error": "Provide one or more media ids.", "code": "invalid_field"}
        return 200, genesis.resolve_media(ids[:100])

    if parts[0] == "renders":
        if len(parts) == 1:
            return 200, {
                "renders": store.list_renders(
                    project_id=_query(query, "project_id"),
                    status=_query(query, "status"),
                    limit=int(_query(query, "limit") or 100),
                ),
            }
        return 200, {"render": store.get_render(parts[1])}

    if parts[0] == "render-engine":
        return 200, {"engine": render_service.availability()}

    if parts[0] == "production-readiness":
        return 200, webgl_service.readiness()

    if parts[0] == "youtube-production":
        sub = parts[1] if len(parts) > 1 else "status"
        if sub == "status":
            return 200, youtube_production.tool_status()
        if sub == "skills":
            return 200, youtube_production.list_production_skills()
        if sub == "profiles":
            return 200, youtube_production.list_profiles()
        if sub == "readiness":
            return 200, webgl_service.readiness()
        if sub == "clone-style":
            return 201, style_clone.clone_style(body)
        return 404, {"error": "Not found.", "code": "not_found"}

    if parts[0] == "publications":
        if len(parts) == 1:
            return 200, {
                "publications": store.list_publications(
                    project_id=_query(query, "project_id"),
                    status=_query(query, "status"),
                    limit=int(_query(query, "limit") or 100),
                ),
            }
        return 200, {"publication": store.get_publication(parts[1])}

    if parts[0] == "publishing" and len(parts) >= 2 and parts[1] == "destinations":
        return 200, publish_service.destinations()

    # Live YouTube channel identity used by the COSMOS YouTube division. It
    # comes from Direct Google OAuth tokens, never from Composio.
    if parts[0] == "publishing" and len(parts) >= 3 and parts[1] == "youtube" and parts[2] == "channel":
        refresh = _query(query, "refresh") in ("1", "true")
        return 200, publish_service.connected_channel(refresh=refresh)

    # Unified Switch Channel directory: every channel connected through
    # Composio, Direct Google OAuth or YouTube login, plus the active one.
    if parts[0] == "publishing" and len(parts) >= 3 and parts[1] == "youtube" and parts[2] == "saved-channels":
        from .integrations import youtube_connections

        return 200, {
            "channels": youtube_connections.list_saved(),
            "active": youtube_connections.active_channel(),
        }

    if parts[0] == "publishing" and len(parts) >= 3 and parts[1] == "youtube" and parts[2] == "callback":
        port = int(_query(query, "port") or 0) or None
        result = publish_service.complete_youtube_authorization(query, port)
        html = (
            "<!doctype html><html><head><meta charset='utf-8'><title>GENESIS</title></head>"
            "<body style='background:#05070c;color:#d7e2ef;font-family:sans-serif;"
            "display:grid;place-items:center;height:100vh;margin:0'>"
            "<div style='text-align:center'><h1>YouTube channel connected</h1>"
            "<p>Authorization complete. You can close this tab and return to DENNIS.</p></div>"
            "</body></html>"
        )
        return 200, {"__html__": html, "result": result}

    return 404, {"error": "Not found.", "code": "not_found"}


def overview():
    counts = genesis.overview_counts()
    projects = genesis.list_projects(limit=100)
    # A project can outlive its media file after manual cleanup or an
    # interrupted data restore. Never advertise such a stale media_id as a
    # playable, completed render in the dashboard.
    for project in projects:
        media_id = project.get("media_id")
        if not media_id:
            continue
        try:
            studio_media.open_path(media_id)
        except studio_media.MediaError:
            project["media_available"] = False
        else:
            project["media_available"] = True
    renders = store.list_renders(limit=100)
    publications = store.list_publications(limit=100)
    draft_data = genesis.drafts()
    return {
        "counts": counts,
        "projects": projects,
        "renders": renders,
        "publications": publications,
        "drafts": draft_data["drafts"],
        "script_providers": youtube_script_projects.providers(),
        "engine": render_service.availability(),
        "destinations": publish_service.destinations().get("destinations"),
    }


# ---------------------------------------------------------------------------
# POST
# ---------------------------------------------------------------------------
def _post(parts, body, query):
    if parts[0] == "drafts" and len(parts) == 3 and parts[2] == "script":
        result = youtube_script_projects.generate_script_project(
            parts[1],
            body.get("provider"),
            channel_id=body.get("channel_id") or _query(query, "channel_id"),
            model=body.get("model"),
            target_duration_min=body.get("target_duration_min"),
        )
        return 201, {"ok": True, **result}

    if parts[0] == "projects":
        if len(parts) == 1:
            return 201, {"project": genesis.create_project(body)}
        if len(parts) == 3 and parts[2] == "render":
            project = store.get_project(parts[1])
            # "Render again" from a reviewed/approved card first returns the
            # project to production so stale approvals/reviews cannot attach
            # to the new media. Published work stays locked.
            if project.get("status") in ("quality_review", "awaiting_approval", "approved", "failed"):
                project = genesis.reopen_project(project["id"])
            else:
                _guard_render(project)
            return 201, {"render": render_service.create_render(project)}
        if len(parts) == 3 and parts[2] == "quality-review":
            return 200, genesis.run_quality_review(parts[1])
        if len(parts) == 3 and parts[2] == "approval":
            return 200, genesis.approve_project(parts[1], body)
        if len(parts) == 3 and parts[2] == "publish":
            return 201, {"publication": publish_service.publish(parts[1], body)}
        if len(parts) == 3 and parts[2] == "archive":
            return 200, {"project": genesis.archive_project(parts[1])}
        if len(parts) == 3 and parts[2] == "reopen":
            return 200, {"project": genesis.reopen_project(parts[1])}
        return 404, {"error": "Not found.", "code": "not_found"}

    if parts[0] == "renders" and len(parts) == 3 and parts[2] == "cancel":
        return 200, {"render": render_service.cancel_render(parts[1])}

    if parts[0] == "youtube-production" and len(parts) == 2:
        action = parts[1]
        if action == "camera-plan":
            return 200, {"camera_keys": youtube_production.build_camera_plan(
                moves=body.get("moves"), aspect_ratio=str(body.get("aspect_ratio") or "16:9"))}
        if action == "voiceover":
            return 200, youtube_production.generate_voiceover(
                text=str(body.get("text") or ""),
                voice=str(body.get("voice") or "en-US-AndrewMultilingualNeural"),
                rate=str(body.get("rate") or "+0%"),
                pitch=str(body.get("pitch") or "+0Hz"),
                words_per_cue=int(body.get("words_per_cue") or 6),
                out_dir=body.get("out_dir"),
            )
        if action == "reference-analyze":
            return 200, youtube_production.analyze_reference(
                source=str(body.get("source") or ""),
                project_id=body.get("project_id"),
                download=bool(body.get("download", False)),
                max_seconds=int(body.get("max_seconds") or 120),
                scene_threshold=float(body.get("scene_threshold") or 0.32),
            )
        if action == "webapp-test":
            return 200, youtube_production.run_webapp_test(
                web_dir=body.get("web_dir"),
                width=int(body.get("width") or 1920),
                height=int(body.get("height") or 1080),
                fps=int(body.get("fps") or 30),
                beats=str(body.get("beats") or "0,30,60"),
                screenshots_dir=body.get("screenshots_dir"),
                check_vite_dir=str(body.get("check_vite_dir") or ""),
            )
        if action == "render":
            return 200, youtube_production.render_scene(
                web_dir=body.get("web_dir"),
                out_dir=body.get("out_dir"),
                frames=str(body.get("frames") or "0-89"),
                width=int(body.get("width") or 1920),
                height=int(body.get("height") or 1080),
                fps=int(body.get("fps") or 30),
                quality=float(body.get("quality") or 0.90),
                resume=bool(body.get("resume", True)),
            )
        if action == "assemble":
            return 200, youtube_production.assemble_video(
                frames_dir=str(body.get("frames_dir") or ""),
                out_path=str(body.get("out_path") or ""),
                width=int(body.get("width") or 1920),
                height=int(body.get("height") or 1080),
                fps=int(body.get("fps") or 30),
                voiceover=str(body.get("voiceover") or ""),
                sfx=str(body.get("sfx") or ""),
                music=str(body.get("music") or ""),
                srt=str(body.get("srt") or ""),
                lufs=float(body.get("lufs") or -14.0),
                cleanup_frames=bool(body.get("cleanup_frames", False)),
            )
        if action == "qa":
            return 200, youtube_production.run_video_qa(
                video_path=str(body.get("video_path") or ""),
                out_dir=str(body.get("out_dir") or ""),
                expected_width=int(body.get("expected_width") or 0),
                expected_height=int(body.get("expected_height") or 0),
                expected_fps=float(body.get("expected_fps") or 0.0),
                srt=str(body.get("srt") or ""),
                target_lufs=float(body.get("target_lufs") or -14.0),
            )
        if action == "pipeline":
            return 201, youtube_production.run_pipeline(body)
        return 404, {"error": "Not found.", "code": "not_found"}

    if parts[0] == "publications" and len(parts) == 3:
        if parts[2] == "retry":
            return 200, {"publication": publish_service.retry_publication(parts[1])}
        if parts[2] == "cancel":
            return 200, {"publication": publish_service.cancel_publication(parts[1])}
        return 404, {"error": "Not found.", "code": "not_found"}

    if parts[0] == "publishing" and len(parts) >= 3 and parts[1] == "youtube":
        if parts[2] == "authorize":
            port = int(_query(query, "port") or 0) or None
            return 200, publish_service.start_youtube_authorization(port, kind="publish")
        if parts[2] == "login":
            port = int(_query(query, "port") or 0) or None
            return 200, publish_service.start_youtube_authorization(port, kind="login")
        if parts[2] == "saved-channels" and len(parts) >= 4 and parts[3] == "active":
            from .integrations import youtube_connections

            return 200, {"channel": youtube_connections.set_active(body.get("id"))}
        if parts[2] == "disconnect":
            return 200, publish_service.disconnect_youtube()
        return 404, {"error": "Not found.", "code": "not_found"}

    return 404, {"error": "Not found.", "code": "not_found"}


def _guard_render(project):
    if project.get("archived"):
        raise common.CosmosError("project_archived", "Archived projects cannot render.", 409)
    if project.get("status") not in ("in_production", "failed"):
        raise common.CosmosError(
            "project_locked",
            "Project is %s — rendering is available while the project is in production." % project.get("status"),
            409,
        )


# ---------------------------------------------------------------------------
# PATCH / DELETE
# ---------------------------------------------------------------------------
def _patch(parts, body):
    if parts[0] == "projects" and len(parts) == 2:
        return 200, {"project": genesis.update_project(parts[1], body)}
    return 404, {"error": "Not found.", "code": "not_found"}


def _delete(parts):
    if parts[0] == "projects" and len(parts) == 2:
        return 200, {"deleted": genesis.delete_project(parts[1])["id"]}
    return 404, {"error": "Not found.", "code": "not_found"}
