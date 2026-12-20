"""``quant-app``: API server and administration from the command line.

    quant-app init-secret                        # ~/.config/minerva/app.env with a fresh secret (mode 600)
    quant-app user create --username admin --display-name 管理员 --role admin
    quant-app user reset-password --username admin
    quant-app tls init --ip 8.159.139.145 --ip 127.0.0.1   # private CA + server certificate
    quant-app tls show                                       # fingerprints and the app's SPKI pins
    quant-app serve [--host 127.0.0.1] [--port 8443]         # HTTPS when a server certificate exists
    quant-app openapi --out web/openapi.json     # schema for the frontend's generated client
    quant-app event add --level critical --category data --title "..."   # record an event (scripts)
    quant-app notify status | test | dispatch    # external notifications (app/notify.py)
    quant-app pm daily                           # position manager signals after the data update
    quant-app monitor big-money                  # 盘中大资金监测: poll during today's session (systemd timer)
    quant-app monitor auction                    # 09:25 全市场集合竞价快照 (systemd timer quant-auction)
    quant-app monitor first-board                # 实时首板提示 with 超跌首板 / 缩量首板 tags (quant-firstboard)
    quant-app monitor volatility-history         # 恐慌指数: daily history from the option bars (morning catch-up)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import select

from .db.base import open_database
from .db.models import RefreshToken, User, UserRole
from .rbac import ROLES, sync_roles
from .security import hash_password, temporary_password
from .settings import DEFAULT_ENV_FILE, SettingsError, init_env_file, load_settings


def _root() -> Path:
    return Path(__file__).resolve().parents[3]


def _settings(args: argparse.Namespace, require_secret: bool = True):
    try:
        return load_settings(Path(args.root).resolve(), Path(args.env_file) if args.env_file else None,
                             require_secret=require_secret)
    except SettingsError as exc:
        print(exc, file=sys.stderr)
        sys.exit(2)


def command_init_secret(args: argparse.Namespace) -> int:
    path = Path(args.env_file) if args.env_file else DEFAULT_ENV_FILE
    print(f"created {path}" if init_env_file(path) else f"{path} already exists; left unchanged")
    return 0


def command_user_create(args: argparse.Namespace) -> int:
    settings = _settings(args)
    _, sessions = open_database(settings.db_path)
    with sessions() as session:
        sync_roles(session)
        if session.scalar(select(User).where(User.username == args.username)):
            print(f"user {args.username} exists", file=sys.stderr)
            return 1
        password = temporary_password()
        user = User(username=args.username, display_name=args.display_name or args.username,
                    password_hash=hash_password(password), must_change_password=True)
        session.add(user)
        session.flush()
        for role in args.role:
            session.add(UserRole(user_id=user.id, role_code=role))
        session.commit()
    print(f"created {args.username} ({', '.join(args.role)}); temporary password (change at first login): "
          f"{password}")
    return 0


def command_user_reset(args: argparse.Namespace) -> int:
    settings = _settings(args)
    _, sessions = open_database(settings.db_path)
    with sessions() as session:
        user = session.scalar(select(User).where(User.username == args.username))
        if user is None:
            print(f"no user {args.username}", file=sys.stderr)
            return 1
        password = temporary_password()
        user.password_hash, user.must_change_password = hash_password(password), True
        user.failed_logins, user.locked_until = 0, None
        user.totp_secret = None  # a lost authenticator is the usual reason for a reset
        for token in session.scalars(select(RefreshToken).where(RefreshToken.user_id == user.id,
                                                                RefreshToken.revoked_at.is_(None))):
            from .db.base import utc_now

            token.revoked_at = utc_now()
        session.commit()
    print(f"temporary password for {args.username}: {password}")
    return 0


def command_serve(args: argparse.Namespace) -> int:
    import ssl

    import uvicorn

    from .main import create_app
    from .tls import DEFAULT_TLS_DIR

    tls_dir = Path(args.tls_dir) if args.tls_dir else DEFAULT_TLS_DIR
    cert, key = tls_dir / "server.crt", tls_dir / "server.key"
    use_tls = not args.no_tls and cert.is_file() and key.is_file()
    options = {"ssl_certfile": str(cert), "ssl_keyfile": str(key), "ssl_version": ssl.PROTOCOL_TLS_SERVER,
               "ssl_ciphers": "ECDHE+AESGCM:ECDHE+CHACHA20"} if use_tls else {}
    print(f"serving {'https' if use_tls else 'http'}://{args.host}:{args.port}", flush=True)
    # No proxy headers: frp forwards TCP, so X-Forwarded-For would come from the client itself.
    uvicorn.run(create_app(_settings(args)), host=args.host, port=args.port, proxy_headers=False,
                log_level="info", **options)
    return 0


def command_tls_init(args: argparse.Namespace) -> int:
    from .tls import DEFAULT_TLS_DIR, describe, init_ca, issue_server_certificate

    directory = Path(args.tls_dir) if args.tls_dir else DEFAULT_TLS_DIR
    init_ca(directory)
    issue_server_certificate(directory, args.ip or [], args.dns or [])
    print(json.dumps(describe(directory), ensure_ascii=False, indent=2))
    return 0


def command_tls_show(args: argparse.Namespace) -> int:
    from .tls import DEFAULT_TLS_DIR, describe

    print(json.dumps(describe(Path(args.tls_dir) if args.tls_dir else DEFAULT_TLS_DIR), ensure_ascii=False,
                     indent=2))
    return 0


def command_openapi(args: argparse.Namespace) -> int:
    from .main import create_app
    from .settings import AppSettings

    root = Path(args.root).resolve()
    settings = AppSettings(root=root, db_path=Path(args.scratch_db).resolve(), secret_key="x" * 32)
    schema = create_app(settings).openapi()
    Path(args.out).write_text(json.dumps(schema, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


def command_event_add(args: argparse.Namespace) -> int:
    import secrets
    from datetime import date

    from .db.base import utc_now
    from .db.models import Event

    settings = _settings(args, require_secret=False)
    _, sessions = open_database(settings.db_path)
    now = utc_now()
    event_id = args.id or f"{args.category}-{now:%Y%m%dT%H%M%S}-{secrets.token_hex(3)}"
    with sessions() as session:
        if session.get(Event, event_id) is None:
            session.add(Event(event_id=event_id, at=now, level=args.level, category=args.category, title=args.title,
                              body=args.body, trade_date=date.fromisoformat(args.trade_date) if args.trade_date
                              else None, account_id=args.account, action_hint=args.hint))
            session.commit()
    print(event_id)
    return 0


def command_event_resolve(args: argparse.Namespace) -> int:
    """Mark the open critical events whose id starts with --prefix as recovered and, when there were any, record
    one info event --id saying so (app/recovery.py).  Prints how many were resolved."""
    from .recovery import open_critical, recover

    settings = _settings(args, require_secret=False)
    _, sessions = open_database(settings.db_path)
    with sessions() as session:
        resolved = recover(session, open_critical(category=args.category, prefix=args.prefix), args.id, args.title,
                           args.resolution, category=args.category)
        session.commit()
    print(len(resolved))
    return 0


def command_notify_status(args: argparse.Namespace) -> int:
    print(json.dumps(_settings(args, require_secret=False).notify.describe(), ensure_ascii=False, indent=2))
    return 0


def command_notify_test(args: argparse.Namespace) -> int:
    from .notify import send_test

    settings = _settings(args, require_secret=False)
    return _report(settings, send_test(settings.notify, settings.environment_label))


def command_notify_dispatch(args: argparse.Namespace) -> int:
    from .notify import dispatch

    settings = _settings(args, require_secret=False)
    _, sessions = open_database(settings.db_path)
    with sessions() as session:
        return _report(settings, dispatch(session, settings.notify, settings.environment_label))


def command_pm_daily(args: argparse.Namespace) -> int:
    """After the data update: every user's position manager signals (and the daily push events)."""
    from .market import MarketQueries
    from .position import run_daily

    settings = _settings(args, require_secret=False)
    market = MarketQueries(settings.market_db, settings.root / "configs" / "market_rules" / "cn_a_share.json")
    if not market.available():
        print(f"no market database at {settings.market_db}", file=sys.stderr)
        return 1
    _, sessions = open_database(settings.db_path)
    with sessions() as session:
        rows = run_daily(session, market)
    for row in rows:
        if row["error"]:
            print(f"user {row['user_id']}: failed ({row['error']})")
        else:
            print(f"user {row['user_id']}: {row['items']} items, {row['new_signals']} new signals through "
                  f"{row['latest']}" + (f", event {row['event']}" if row["event"] else ""))
    return 1 if any(row["error"] for row in rows) else 0


def command_monitor_big_money(args: argparse.Namespace) -> int:
    """During today's session: broad-index ETF flows every minute (monitor/big_money.py), alerts as events."""
    import logging
    import time

    import requests

    from ..data_platform.sessions import shanghai_now
    from .db.base import utc_now
    from .db.models import Event
    from ..monitor.big_money import BigMoneyMonitor, MonitorConfig, NotATradingDay, alert_text, prepare

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = _settings(args, require_secret=False)
    config = MonitorConfig.load(settings.root / "configs" / "monitor" / "big_money.json")
    clock = lambda: shanghai_now().replace(tzinfo=None)  # noqa: E731 (local exchange time, naive)
    day = clock().date()
    for attempt in range(10):  # the 09:05 catch-up may be rebuilding the catalog
        try:
            groups, profile = prepare(settings.root, config, day)
            break
        except NotATradingDay as exc:
            print(exc)
            return 0
        except Exception as exc:  # noqa: BLE001
            if attempt == 9:
                print(f"cannot prepare the monitor: {exc}", file=sys.stderr)
                return 1
            time.sleep(60)
    http = requests.Session()
    http.headers["User-Agent"] = "Mozilla/5.0"

    def get(url: str, params: dict | None) -> str:
        time.sleep(0.05)  # a restart mid-session re-reads the day's trades: about 1,400 pages
        response = http.get(url, params=params, timeout=8)
        response.raise_for_status()
        return response.content.decode("gbk", errors="replace")

    _, sessions = open_database(settings.db_path)

    def on_alert(direction, group, row) -> None:  # type: ignore[no-untyped-def]
        title, body = alert_text(direction, group, row)
        event_id = f"bigmoney-{day:%Y%m%d}-{group.id}-{direction}"
        with sessions() as session:
            if session.get(Event, event_id) is None:
                session.add(Event(event_id=event_id, at=utc_now(), level="info", category="market", title=title,
                                  body=body, trade_date=day, action_hint="看盘与仓位 → 盘中大资金"))
                session.commit()
        print(title, flush=True)

    funds = sum(len(g.funds) for g in groups)
    print(f"{day}: {len(groups)} groups, {funds} funds; polling every {config.poll_seconds}s", flush=True)
    volatility = _volatility_monitor(settings, day, clock, sessions)
    also = (volatility.poll,) if volatility else ()
    finish = ((lambda: volatility.write(final=True)),) if volatility else ()
    BigMoneyMonitor(settings.root, config, groups, profile, day, get, on_alert, clock).run(also=also, finish=finish)
    print("session over", flush=True)
    return 0


def command_monitor_auction(args: argparse.Namespace) -> int:
    """09:25 全市场集合竞价快照 (monitor/auction.py): one snapshot on a trading day, then exit."""
    import logging

    import requests

    from ..data_platform.sessions import shanghai_now
    from ..monitor.auction import collect
    from ..monitor.quotes import is_trading_day

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = _settings(args, require_secret=False)
    clock = lambda: shanghai_now().replace(tzinfo=None)  # noqa: E731 (exchange time, naive)
    day = clock().date()
    if not is_trading_day(settings.root, day):
        print(f"{day} 不是交易日")
        return 0
    http = requests.Session()
    http.headers["User-Agent"] = "Mozilla/5.0"

    def get(url: str) -> str:
        response = http.get(url, timeout=10)
        response.raise_for_status()
        return response.content.decode("gbk", errors="replace")

    written, message = collect(settings.root, day, get, clock)
    print(message, flush=True)
    return 0 if written else 1


def command_monitor_first_board(args: argparse.Namespace) -> int:
    """During today's session: the real-time first-board list and its 超跌首板 / 缩量首板 tags (monitor/first_board.py)."""
    import logging
    import time

    import requests

    from ..data_platform.sessions import shanghai_now
    from ..monitor.first_board import FirstBoardMonitor, alert_text, prepare
    from ..monitor.quotes import is_trading_day
    from .db.base import utc_now
    from .db.models import Event

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = _settings(args, require_secret=False)
    clock = lambda: shanghai_now().replace(tzinfo=None)  # noqa: E731 (exchange time, naive)
    day = clock().date()
    if not is_trading_day(settings.root, day):
        print(f"{day} 不是交易日")
        return 0
    for attempt in range(10):  # the morning catch-up may be rebuilding the catalog
        try:
            history, profile, kind = prepare(settings.root, day)
            break
        except Exception as exc:  # noqa: BLE001
            if attempt == 9:
                print(f"cannot prepare the first-board monitor: {exc}", file=sys.stderr)
                return 1
            time.sleep(60)
    http = requests.Session()
    http.headers["User-Agent"] = "Mozilla/5.0"

    def get(url: str) -> str:
        response = http.get(url, timeout=10)
        response.raise_for_status()
        return response.content.decode("gbk", errors="replace")

    _, sessions = open_database(settings.db_path)

    def on_alert(rec) -> None:  # type: ignore[no-untyped-def]
        title, body = alert_text(rec)
        event_id = f"firstboard-{day:%Y%m%d}-{rec['symbol']}"
        with sessions() as session:
            if session.get(Event, event_id) is None:
                session.add(Event(event_id=event_id, at=utc_now(), level="info", category="market", title=title,
                                  body=body, trade_date=day, symbol=rec["symbol"],
                                  action_hint="看盘与仓位 → 实时首板"))
                session.commit()
        print(title, flush=True)

    monitor = FirstBoardMonitor(settings.root, day, history, profile, kind, get, clock, on_alert=on_alert)
    print(f"{day}: {len(monitor.symbols)} stocks, volume profile {kind}, polling every {monitor.poll_seconds}s",
          flush=True)
    monitor.run()
    print("session over", flush=True)
    return 0


def _volatility_monitor(settings, day, clock, sessions):  # type: ignore[no-untyped-def]
    """The A-share volatility indices (monitor/volatility.py), polled in the same loop; None when they cannot start
    (the big-money monitor runs anyway)."""
    import requests

    from .db.base import utc_now
    from .db.models import Event
    from ..monitor.volatility import SinaChains, VolatilityMonitor, VolConfig, prepare as prepare_volatility

    path = settings.root / "configs" / "monitor" / "volatility.json"
    if not path.is_file():
        return None
    try:
        config = VolConfig.load(path)
        states = prepare_volatility(settings.root, config, day)
    except Exception as exc:  # noqa: BLE001
        print(f"volatility indices not started: {exc}", file=sys.stderr, flush=True)
        return None
    http = requests.Session()
    http.headers.update({"User-Agent": "Mozilla/5.0", "Referer": "https://finance.sina.com.cn/"})

    def get(url: str) -> str:
        response = http.get(url, timeout=8)
        response.raise_for_status()
        return response.content.decode("gbk", errors="replace")

    def on_alert(index, row, text) -> None:  # type: ignore[no-untyped-def]
        title, body = text
        event_id = f"vol-{day:%Y%m%d}-{index.id}"
        with sessions() as session:
            if session.get(Event, event_id) is None:
                session.add(Event(event_id=event_id, at=utc_now(), level="warning", category="market", title=title,
                                  body=body, trade_date=day, action_hint="看盘与仓位 → 恐慌指数"))
                session.commit()
        print(title, flush=True)

    print("volatility indices: " + ", ".join(f"{s.index.name} ({len(s.months)} months)" for s in states), flush=True)
    return VolatilityMonitor(settings.root, config, day, states, SinaChains(get), clock, on_alert)


def _news_feed(settings):  # type: ignore[no-untyped-def]
    from ..news.sources import build_sources, load_config
    from ..news.store import NewsStore

    config = load_config(settings.root / "configs" / "news" / "sources.json")
    return build_sources(config), NewsStore(settings.root / config.get("database", "data/news/news.sqlite"))


def command_news_collect(args: argparse.Namespace) -> int:
    """消息面: the long-running collector (systemd user service quant-news); logs to logs/news/collector.log."""
    import logging
    import signal
    from logging.handlers import TimedRotatingFileHandler

    from ..news.collector import Collector

    settings = _settings(args, require_secret=False)
    sources, store = _news_feed(settings)
    log_dir = settings.root / "logs" / "news"
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = TimedRotatingFileHandler(log_dir / "collector.log", when="midnight", backupCount=30, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=[handler])
    collector = Collector(store, sources)
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: collector.stop.set())
    print(f"news collector: {len(collector.sources)} sources, log {log_dir / 'collector.log'}", flush=True)
    collector.run_forever()
    return 0


def command_news_fetch(args: argparse.Namespace) -> int:
    from ..news.collector import Collector

    settings = _settings(args, require_secret=False)
    sources, store = _news_feed(settings)
    unknown = set(args.sources) - {s.id for s in sources}
    if unknown:
        print(f"unknown sources: {sorted(unknown)}", file=sys.stderr)
        return 2
    chosen = [s for s in sources if s.id in args.sources] if args.sources else [s for s in sources if s.enabled]
    collector = Collector(store, chosen)
    failed = 0
    for source in collector.sources:
        outcome = collector.run_source(source)
        if outcome.ok:
            r = outcome.result
            print(f"{source.id:15s} ok    {r.items:5d} items {r.new:5d} new {r.updated:4d} updated  {outcome.seconds:5.1f}s")
        else:
            failed += 1
            print(f"{source.id:15s} FAIL  {outcome.error}")
    return 1 if failed else 0


def command_news_status(args: argparse.Namespace) -> int:
    from .news import NewsMissing, NewsQueries

    settings = _settings(args, require_secret=False)
    try:
        status = NewsQueries(settings.root).status()
    except NewsMissing as exc:
        print(exc)
        return 1
    print(f"{status['now']}  total {status['total']}  today {status['today']}")
    for s in status["sources"]:
        f = s["last_fetch"] or {}
        last = f"{f.get('at', '-')} {'ok' if f.get('ok') else 'FAIL ' + str(f.get('error'))[:60]}" if f else "never"
        print(f"{s['id']:15s} {s['name'][:10]:10s} items {s['items']:6d} today {s['today']:5d} 24h {s['last_24h']:5d}"
              f"  latest {s['latest'] or '-':19s}  last fetch {last}  failures 24h {s['failures_24h']}")
    return 0


def _news_analyzer(settings):  # type: ignore[no-untyped-def]
    from ..news.analysis import CONFIG, Analyzer, Taxonomy
    from ..news.events import AnalysisStore
    from ..news.sources import load_config

    taxonomy = Taxonomy.load(settings.root / CONFIG)
    feed = load_config(settings.root / "configs" / "news" / "sources.json")
    store = AnalysisStore(settings.root / taxonomy.config.get("database", "data/news/analysis.sqlite"))
    return Analyzer(settings.root, taxonomy, store, settings.root / feed.get("database", "data/news/news.sqlite"))


def command_news_analyze(args: argparse.Namespace) -> int:
    """消息面宏观多空: the long-running analyzer (systemd user service quant-news-analyze): merges new flashes into
    events and has the local model judge them; logs to logs/news/analyzer.log."""
    import logging
    import signal
    from logging.handlers import TimedRotatingFileHandler

    settings = _settings(args, require_secret=False)
    analyzer = _news_analyzer(settings)
    log_dir = settings.root / "logs" / "news"
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = TimedRotatingFileHandler(log_dir / "analyzer.log", when="midnight", backupCount=30, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=[handler])
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: analyzer.stop.set())
    print(f"news analyzer: {analyzer.taxonomy.analyzer}, log {log_dir / 'analyzer.log'}", flush=True)
    analyzer.run_forever()
    return 0


def command_news_analyze_once(args: argparse.Namespace) -> int:
    """One pass: merge new flashes into events, then judge up to --limit settled events (newest first)."""
    import logging

    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    settings = _settings(args, require_secret=False)
    analyzer = _news_analyzer(settings)
    assigned, created = analyzer.cluster_new()
    print(f"items {assigned} -> {created} new events", flush=True)
    done = failed = 0
    from ..news.analysis import LLMUnavailable

    while done + failed < args.limit:
        try:
            ok, bad = analyzer.analyze_pending(limit=min(40, args.limit - done - failed), since=args.since)
        except LLMUnavailable as exc:
            print(f"model server unavailable, stopping: {exc}", file=sys.stderr)
            return 1
        done, failed = done + ok, failed + bad
        if ok + bad == 0:
            break
        print(f"analysed {done}, failed {failed}", flush=True)
    return 0


def command_macro_us_liquidity(args: argparse.Namespace) -> int:
    """美国流动性面板: fetch the FRED series and the daily TGA into data/macro/us_liquidity (about two minutes)."""
    import logging

    from ..macro.us_liquidity import update

    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    settings = _settings(args, require_secret=False)
    result = update(settings.root)
    print(f"us liquidity: {len(result.ok)} series updated, {result.rows} rows"
          + (f"; failed (previous data kept): {', '.join(result.failed)}" if result.failed else ""), flush=True)
    return 1 if result.failed and not result.ok else 0


def command_macro_global_markets(args: argparse.Namespace) -> int:
    """海外市场日线: the US indices, gold, crude and the dollar index from Sina into data/macro/global_markets."""
    import logging

    from ..macro.global_markets import update

    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    settings = _settings(args, require_secret=False)
    result = update(settings.root)
    latest = ", ".join(f"{sid} {day}" for sid, day in result.latest.items())
    print(f"global markets: {len(result.ok)} series updated, {result.rows} rows; latest {latest}"
          + (f"; stale: {', '.join(result.stale)}" if result.stale else "")
          + (f"; failed (previous data kept): {', '.join(result.failed)}" if result.failed else ""), flush=True)
    return 1 if result.failed and not result.ok else 0


def command_monitor_volatility_backfill(args: argparse.Namespace) -> int:
    """The SSE volatility indices of past sessions from the stored option minute bars, for the days the live
    monitor did not record (monitor/volatility.py replay_minutes)."""
    from datetime import date

    import pandas as pd

    from ..data_platform.storage import read_canonical
    from ..monitor.volatility import VolConfig, prepare as prepare_volatility, replay_minutes

    settings = _settings(args, require_secret=False)
    config = VolConfig.load(settings.root / "configs" / "monitor" / "volatility.json")
    contracts = read_canonical(settings.root, "option_contracts")
    base = settings.root / "data" / "canonical" / "option_minute_bars"
    out_base = settings.root / "data" / "monitor" / "volatility"
    done = 0
    for part in sorted(base.glob("trade_date=*")) if base.is_dir() else []:
        day = date.fromisoformat(part.name.split("=", 1)[1])
        folder = out_base / day.isoformat()
        if (folder / "status.json").is_file():
            continue
        minutes = read_canonical(settings.root, "option_minute_bars", part.name)
        frame = replay_minutes(minutes, contracts, config, day)
        if frame.empty:
            continue
        states = {s.index.id: s for s in prepare_volatility(settings.root, config, day)}
        folder.mkdir(parents=True, exist_ok=True)
        frame.to_parquet(folder / "minutes.parquet", index=False)
        status = {"day": day.isoformat(), "updated": f"{day}T15:00:00", "final": True, "errors": 0, "alerts": [],
                  "source": "option_minute_bars", "indices": [
                      {"id": i.id, "name": i.name, "exchange": i.exchange, "underlying": i.underlying,
                       "previous_close": None if pd.isna(states[i.id].previous_close) else
                       round(states[i.id].previous_close, 4)} for i in config.indices if i.exchange == "SSE"]}
        (folder / "status.json").write_text(json.dumps(status, ensure_ascii=False, indent=1), encoding="utf-8")
        done += 1
        print(f"{day}: {len(frame)} minutes ({', '.join(sorted(frame['id'].unique()))})")
    print(f"{done} sessions backfilled")
    return 0


def command_monitor_volatility_history(args: argparse.Namespace) -> int:
    """Recompute the volatility indices' daily history from the stored option bars (after the morning catch-up)."""
    import duckdb

    from ..monitor.volatility import VolConfig, daily_history
    from .db.base import utc_now

    settings = _settings(args, require_secret=False)
    config = VolConfig.load(settings.root / "configs" / "monitor" / "volatility.json")
    with duckdb.connect(str(settings.root / "data" / "market.duckdb"), read_only=True) as con:
        history = daily_history(con, config)
    out = settings.root / "data" / "monitor" / "volatility"
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / "daily.parquet.tmp"
    history.to_parquet(tmp, index=False)
    tmp.replace(out / "daily.parquet")
    for index_id, rows in history.groupby("id"):
        last = rows.sort_values("trade_date").iloc[-1]
        print(f"{index_id}: {len(rows)} sessions, latest {last['trade_date']} {last['value']:.2f}")
    print(f"written {out / 'daily.parquet'} at {utc_now():%Y-%m-%d %H:%M} UTC")
    return 0


def _report(settings, results) -> int:  # type: ignore[no-untyped-def]
    for problem in settings.notify.problems:
        print(f"config: {problem}", file=sys.stderr)
    if not results:
        print("no notification channel configured (MINERVA_NOTIFY_WECOM / MINERVA_NOTIFY_SERVERCHAN)")
    for result in results:
        print(f"{result.channel}: {result.status}" + (f", {result.events} events" if result.events else "")
              + (f" ({result.error})" if result.error else ""))
    return 1 if any(r.status == "failed" for r in results) else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Minerva decision-support API")
    parser.add_argument("--root", default=str(_root()))
    parser.add_argument("--env-file", help=f"settings file (default {DEFAULT_ENV_FILE})")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init-secret").set_defaults(handler=command_init_secret)
    user = sub.add_parser("user").add_subparsers(dest="user_command", required=True)
    create = user.add_parser("create")
    create.add_argument("--username", required=True)
    create.add_argument("--display-name")
    create.add_argument("--role", action="append", choices=sorted(ROLES), required=True)
    create.set_defaults(handler=command_user_create)
    reset = user.add_parser("reset-password")
    reset.add_argument("--username", required=True)
    reset.set_defaults(handler=command_user_reset)
    parser.add_argument("--tls-dir", help="certificate directory (default ~/.config/minerva/tls)")
    tls = sub.add_parser("tls").add_subparsers(dest="tls_command", required=True)
    tls_init = tls.add_parser("init", help="create the CA (once) and (re)issue the server certificate")
    tls_init.add_argument("--ip", action="append")
    tls_init.add_argument("--dns", action="append")
    tls_init.set_defaults(handler=command_tls_init)
    tls.add_parser("show").set_defaults(handler=command_tls_show)
    serve = sub.add_parser("serve")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8443)
    serve.add_argument("--no-tls", action="store_true", help="plain HTTP even if a certificate exists")
    serve.set_defaults(handler=command_serve)
    openapi = sub.add_parser("openapi")
    openapi.add_argument("--out", required=True)
    openapi.add_argument("--scratch-db", default="openapi-scratch.sqlite")
    openapi.set_defaults(handler=command_openapi)
    event = sub.add_parser("event").add_subparsers(dest="event_command", required=True)
    event_add = event.add_parser("add", help="record an event in the notification centre")
    event_add.add_argument("--level", choices=["info", "warning", "critical"], required=True)
    event_add.add_argument("--category", choices=["data", "decision", "risk", "account", "system"], required=True)
    event_add.add_argument("--title", required=True)
    event_add.add_argument("--body")
    event_add.add_argument("--hint")
    event_add.add_argument("--account")
    event_add.add_argument("--trade-date")
    event_add.add_argument("--id", help="event id; an existing id is left unchanged")
    event_add.set_defaults(handler=command_event_add)
    event_resolve = event.add_parser("resolve", help="mark open critical events as recovered (a later run succeeded)")
    event_resolve.add_argument("--category", choices=["data", "decision", "risk", "account", "system"], required=True)
    event_resolve.add_argument("--prefix", required=True, help="event-id prefix, e.g. ingest-")
    event_resolve.add_argument("--id", required=True, help="id of the info event recording the recovery")
    event_resolve.add_argument("--title", required=True)
    event_resolve.add_argument("--resolution", required=True, help="what fixed it, kept on the resolved events")
    event_resolve.set_defaults(handler=command_event_resolve)
    notify = sub.add_parser("notify").add_subparsers(dest="notify_command", required=True)
    notify.add_parser("status", help="configured channels (secrets masked)").set_defaults(
        handler=command_notify_status)
    notify.add_parser("test", help="send a test message to every channel").set_defaults(handler=command_notify_test)
    notify.add_parser("dispatch", help="push a digest of new events").set_defaults(handler=command_notify_dispatch)
    pm = sub.add_parser("pm").add_subparsers(dest="pm_command", required=True)
    pm.add_parser("daily", help="position manager: evaluate every user's library, store new signals").set_defaults(
        handler=command_pm_daily)
    monitor = sub.add_parser("monitor").add_subparsers(dest="monitor_command", required=True)
    monitor.add_parser("volatility-history", help="恐慌指数: recompute the daily history from the option bars").set_defaults(
        handler=command_monitor_volatility_history)
    monitor.add_parser("volatility-backfill", help="恐慌指数: past sessions from the stored option minute bars").set_defaults(
        handler=command_monitor_volatility_backfill)
    monitor.add_parser("big-money", help="盘中大资金监测 for today's session (exits after the close)").set_defaults(
        handler=command_monitor_big_money)
    monitor.add_parser("auction", help="09:25 全市场集合竞价快照: one snapshot on a trading day").set_defaults(
        handler=command_monitor_auction)
    monitor.add_parser("first-board", help="实时首板: first boards with 超跌首板 / 缩量首板 tags (exits after the close)"
                       ).set_defaults(handler=command_monitor_first_board)
    macro = sub.add_parser("macro").add_subparsers(dest="macro_command", required=True)
    macro.add_parser("us-liquidity", help="美国流动性面板: fetch FRED series and the daily TGA").set_defaults(
        handler=command_macro_us_liquidity)
    macro.add_parser("global-markets", help="海外市场日线: US indices, gold, crude, the dollar index").set_defaults(
        handler=command_macro_global_markets)
    news = sub.add_parser("news").add_subparsers(dest="news_command", required=True)
    news.add_parser("collect", help="消息面: poll every source at its interval (long-running, quant-news)").set_defaults(
        handler=command_news_collect)
    news_fetch = news.add_parser("fetch", help="fetch some sources once and store the items")
    news_fetch.add_argument("sources", nargs="*", help="source ids (default: every enabled source)")
    news_fetch.set_defaults(handler=command_news_fetch)
    news.add_parser("status", help="items and last fetch of every source").set_defaults(handler=command_news_status)
    news.add_parser("analyze", help="消息面宏观多空: merge flashes into events and judge them (long-running)").set_defaults(
        handler=command_news_analyze)
    once = news.add_parser("analyze-once", help="one pass of the analyzer (merge, then judge up to --limit events)")
    once.add_argument("--limit", type=int, default=200)
    once.add_argument("--since", help="only events from this Beijing time on, e.g. 2026-11-28")
    once.set_defaults(handler=command_news_analyze_once)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    sys.exit(args.handler(args))


if __name__ == "__main__":
    main()
