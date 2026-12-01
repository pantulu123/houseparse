"""Command line: flats crawl | enrich | serve | run | status."""
from __future__ import annotations

import sys

import typer

from .config import load_config
from .db import connect

app = typer.Typer(add_completion=False, help="Personal London flat finder (local only).")


def _conn(cfg):
    return connect(cfg.path(cfg.db_path))


@app.command()
def crawl(
    portal: str = typer.Option("rightmove", help="Portal adapter to run."),
    from_cache: bool = typer.Option(False, "--from-cache", help="Re-parse cached raw pages; no network."),
    max_details: int = typer.Option(None, help="Cap detail-page fetches this run."),
    clear_block: str = typer.Option(None, "--clear-block", help="Clear a blocked adapter after you reviewed the evidence."),
) -> None:
    """Fetch search results inside your criteria, then detail pages for new or changed listings."""
    from .crawl.base import CrawlError
    from .crawl.runner import crawl as run_crawl

    cfg = load_config()
    conn = _conn(cfg)
    if clear_block:
        conn.execute("UPDATE adapter_state SET blocked=0 WHERE portal=?", (clear_block,))
        conn.commit()
        typer.echo(f"Cleared block on {clear_block}.")
        return
    try:
        counts = run_crawl(cfg, conn, portal=portal, from_cache=from_cache, max_details=max_details,
                           log=typer.echo)
    except CrawlError as e:
        typer.secho(f"STOPPED: {e}", fg="red", err=True)
        sys.exit(2)
    typer.echo(f"Done: {counts}")


@app.command()
def enrich(no_commute: bool = typer.Option(False, "--no-commute", help="Skip TfL calls (use cache only).")) -> None:
    """Derive flat specifics, commute times and station access for every active listing."""
    from .enrich.pipeline import enrich as run_enrich

    cfg = load_config()
    stats = run_enrich(cfg, _conn(cfg), with_commute=not no_commute, log=typer.echo)
    typer.echo(f"Done: {stats}")


@app.command()
def serve(port: int = typer.Option(None)) -> None:
    """Serve the API and UI on 127.0.0.1 only."""
    import uvicorn

    from .api.app import ReloadableApp
    from .config import ROOT

    cfg_path = ROOT / "config.yaml"
    if not cfg_path.exists() and (ROOT / "config.example.yaml").exists():
        cfg_path.write_text((ROOT / "config.example.yaml").read_text())
        typer.echo("Created config.yaml from config.example.yaml; set your criteria in the app's Settings panel.")
    cfg = load_config(cfg_path)
    if cfg.server.host not in ("127.0.0.1", "localhost", "::1"):
        typer.secho("Refusing to bind outside localhost; using 127.0.0.1.", fg="yellow")
    uvicorn.run(ReloadableApp(cfg_path), host="127.0.0.1", port=port or cfg.server.port, log_level="info")


@app.command()
def run(max_details: int = typer.Option(None)) -> None:
    """crawl + enrich."""
    crawl(portal="rightmove", from_cache=False, max_details=max_details, clear_block=None)
    enrich(no_commute=False)


@app.command()
def status() -> None:
    """Show recent crawl runs and listing counts."""
    cfg = load_config()
    conn = _conn(cfg)
    for r in conn.execute("SELECT * FROM crawl_runs ORDER BY id DESC LIMIT 5"):
        typer.echo(dict(r))
    for r in conn.execute("SELECT * FROM adapter_state"):
        typer.echo(dict(r))
    a, t = conn.execute("SELECT (SELECT count(*) FROM listings WHERE delisted_at IS NULL),(SELECT count(*) FROM listings)").fetchone()
    typer.echo(f"Listings: {a} active / {t} total")


if __name__ == "__main__":
    app()
