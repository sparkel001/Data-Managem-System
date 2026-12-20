"""Read-only preflight and single-process loopback server."""

import argparse
import os
import socket
import sys
import threading
import time
import webbrowser


def check():
    # Do not let an inherited administrator password override the app passfile.
    for k in ("PGPASSWORD", "PGSERVICE", "PGPASSFILE", "PGOPTIONS"):
        os.environ.pop(k, None)
    try:
        from sqlalchemy import text
        from app.main import app
        from app.db import engine

        with engine.connect() as conn:
            conn.exec_driver_sql("SET TRANSACTION READ ONLY")
            db, user, unsafe, count = conn.execute(text("""
                SELECT current_database(),current_user,
                    (rolsuper OR rolcreatedb OR rolcreaterole OR rolbypassrls
                     OR has_schema_privilege('public','CREATE')
                     OR has_database_privilege(current_database(),'CREATE')
                     OR has_table_privilege('public.movies','INSERT,UPDATE,DELETE')),
                    (SELECT count(*) FROM public.movies)
                FROM pg_roles WHERE rolname=current_user""")).one()
            if unsafe or db != engine.url.database or user != engine.url.username:
                sys.exit(
                    "Unexpected or overprivileged app role. Check local configuration."
                )
            if not conn.exec_driver_sql("SELECT to_regclass('public.login_sessions') IS NOT NULL").scalar():
                sys.exit("Missing session table. Back up this installation and apply migration 011 with the application role.")
            if not conn.exec_driver_sql("""SELECT bool_and(has_table_privilege('login_sessions',p))
                    FROM unnest(ARRAY['SELECT','INSERT','DELETE']) p""").scalar():
                sys.exit("Application role needs SELECT, INSERT and DELETE on login_sessions.")
            for view in [
                "v_movie_rating_stats",
                "v_review_like_counts",
                "v_following_activity",
            ]:
                conn.exec_driver_sql(f"SELECT * FROM public.{view} LIMIT 0")
        print("FilmNote ready:", db, user, "movies", count, flush=True)
        return app
    except ImportError:
        sys.exit("Missing dependencies. Install requirements-runtime.txt in .venv.")
    except Exception as exc:
        original = getattr(exc, "orig", exc)
        if "password" in str(original).lower() or "authentication" in str(original).lower():
            sys.exit("Application login failed. Check .filmnote/app.conf and the configured PostgreSQL role.")
        if getattr(original, "sqlstate", None) == "42501":
            sys.exit("Permission denied. Check grants for the application role.")
        sys.exit(
            "Database check failed. Check PostgreSQL, app passfile, schema and local config."
        )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--check", action="store_true")
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--port", type=int, default=8000)
    args = p.parse_args()
    if not 1 <= args.port <= 65535:
        p.error("Invalid port")
    app = check()
    if args.check:
        return
    import uvicorn

    host = "127.0.0.1"
    with socket.socket() as sock:
        try:
            sock.bind((host, args.port))
        except OSError:
            sys.exit(f"Port {args.port} busy or unavailable. Choose another --port.")
        server = uvicorn.Server(
            uvicorn.Config(app, host=host, port=args.port, workers=1, access_log=False)
        )
        url = f"http://{host}:{args.port}/"

        def open_ready():
            while not server.started and not server.should_exit:
                time.sleep(0.1)
            if server.started and not server.should_exit:
                webbrowser.open(url)

        if not args.no_browser:
            threading.Thread(target=open_ready, daemon=True).start()
        print(url, "Ctrl+C to stop", flush=True)
        try:
            server.run(sockets=[sock])
        except KeyboardInterrupt:
            pass
        if not server.started:
            sys.exit("Uvicorn failed to start.")


if __name__ == "__main__":
    main()
