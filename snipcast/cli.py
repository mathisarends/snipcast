import argparse
import asyncio
import sqlite3
import sys
from pathlib import Path
from xml.etree.ElementTree import ParseError

import httpx
import uvicorn
from mcp import McpError
from rich import box
from rich.console import Console
from rich.table import Table
from rich.text import Text
from sonosify import SonosController, SonosifyError

from .auth import session
from .catalog import Catalog, Folder
from .config import Config
from .playback import play_episode
from .snipd import Snipd
from .sync import rss_snapshot, snipd_snapshot


def arguments() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="snipcast", description="Your Snipd podcasts on Sonos."
    )
    parser.add_argument(
        "--config",
        type=Path,
        help="TOML settings (default: ./snipcast.toml, if present)",
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    commands.add_parser("login", help="Connect your Snipd account in a browser")
    sync = commands.add_parser("sync", help="Refresh your local library")
    sync.add_argument(
        "--rss-only",
        action="store_true",
        help="Import configured feeds without a Snipd account",
    )
    browse = commands.add_parser("browse", help="Browse collections and episode IDs")
    browse.add_argument(
        "id", nargs="?", default="root", help="Collection ID, such as queue"
    )
    browse.add_argument("--offset", type=int, default=0)
    browse.add_argument("--limit", type=int, default=30)
    commands.add_parser("speakers", help="Discover Sonos rooms on the local network")
    play = commands.add_parser("play", help="Play an episode on a Sonos speaker")
    play.add_argument("id", help="Episode ID from browse")
    target = play.add_mutually_exclusive_group(required=True)
    target.add_argument("--room", help="Sonos room name")
    target.add_argument(
        "--ip", help="IP address of a standalone speaker or group coordinator"
    )
    play.add_argument(
        "--from-start", action="store_true", help="Start at the beginning"
    )
    serve = commands.add_parser("serve", help="Run the native Sonos music service")
    serve.add_argument("--host", default="127.0.0.1", help="Address to listen on")
    serve.add_argument("--port", type=int, default=8765)
    return parser


def list_items(catalog: Catalog, folder: str, offset: int, limit: int) -> None:
    if offset < 0 or limit < 1:
        raise ValueError("Use a nonnegative offset and a positive limit.")
    parent = catalog.get(folder)
    if not isinstance(parent, Folder):
        raise ValueError(
            "Browse a collection, or use 'snipcast play' with an episode ID."
        )
    total, items = catalog.browse(folder, offset, limit)
    if not sys.stdout.isatty():
        for item in items:
            print(
                f"{item.id if isinstance(item, Folder) else f'ep:{item.id}'}\t{item.title}"
            )
        return
    table = Table(
        title=Text(parent.title, style="bold"),
        title_justify="left",
        box=box.SIMPLE,
        padding=(0, 1),
    )
    table.add_column("Title")
    table.add_column("ID", style="cyan")
    table.add_column("Playback", style="dim")
    for item in items:
        if isinstance(item, Folder):
            key, status = item.id, "Collection"
        else:
            key = f"ep:{item.id}"
            minutes, seconds = divmod((item.position_ms or 0) // 1000, 60)
            status = f"Resume {minutes}:{seconds:02}" if item.position_ms else "Ready"
            if not item.audio:
                status = "RSS needed"
        table.add_row(Text(item.title), Text(key), status)
    console = Console()
    console.print(table)
    if total:
        console.print(
            f"{min(offset + 1, total)}–{min(offset + len(items), total)} of {total}",
            style="dim",
        )
    else:
        console.print(
            "Empty collection. Run snipcast sync to refresh your library.", style="dim"
        )


async def run(args: argparse.Namespace, config: Config) -> None:
    if args.command == "login":
        async with session(config.data_dir, interactive=True) as client:
            await Snipd.connect(client)
        print("Connected to Snipd. Run 'snipcast sync' to import your library.")
        return
    if args.command == "speakers":
        async with SonosController() as controller:
            system = await controller.discover()
            for room in system.speakers:
                if not room.invisible:
                    print(f"{room.room_name}\t{room.ip}")
        return
    catalog = Catalog(config.data_dir)
    if args.command == "sync":
        async with httpx.AsyncClient(
            timeout=30, headers={"User-Agent": "Snipcast/0.1 (podcast RSS reader)"}
        ) as http:
            if args.rss_only:
                snapshot = await rss_snapshot(http, config)
            else:
                async with session(config.data_dir) as client:
                    snapshot = await snipd_snapshot(
                        await Snipd.connect(client), http, config
                    )
        catalog.replace("rss" if args.rss_only else "snipd", snapshot)
        count = len(snapshot.episodes)
        ready = sum(ep.audio is not None for ep in snapshot.episodes.values())
        print(f"Imported {count} episodes. {ready} ready to play.")
        missing = {
            ep.show_id: ep.show_title
            for ep in snapshot.episodes.values()
            if not ep.audio
        }
        for show_id, name in missing.items():
            print(
                f"Unmatched episodes: {name} ({show_id}). Check the RSS mapping under [feeds]."
            )
    elif args.command == "browse":
        list_items(catalog, args.id, args.offset, args.limit)
    elif args.command == "play":
        episode = catalog.get(args.id)
        if isinstance(episode, Folder):
            raise ValueError("Choose an episode ID from 'snipcast browse'.")
        async with SonosController() as controller:
            speaker = await controller.speaker(args.room, ip=args.ip)
            await play_episode(
                speaker, episode, 0 if args.from_start else episode.resume_ms
            )
        print(f"Playing {episode.title} on {args.room or args.ip}.")


def _error_message(exc: Exception) -> str:
    if isinstance(exc, ExceptionGroup):
        return "; ".join(dict.fromkeys(_error_message(e) for e in exc.exceptions))
    if isinstance(exc, httpx.HTTPStatusError):
        return f"{exc.request.url.host} returned HTTP {exc.response.status_code}."
    if isinstance(exc, KeyError):
        return f"Unknown library ID {exc}. Use 'snipcast browse' to list collections."
    return str(exc) or type(exc).__name__


def main() -> None:
    args = arguments().parse_args()
    try:
        config = Config.load(args.config)
        if args.command == "serve":
            from .server import create_app

            uvicorn.run(create_app(config), host=args.host, port=args.port)
        else:
            asyncio.run(run(args, config))
    except (
        ValueError,
        KeyError,
        OSError,
        sqlite3.Error,
        ParseError,
        httpx.HTTPError,
        SonosifyError,
        McpError,
        ExceptionGroup,
    ) as exc:
        print(f"Snipcast: {_error_message(exc)}", file=sys.stderr)
        raise SystemExit(1) from None
    except KeyboardInterrupt:
        raise SystemExit(130) from None
