import json
import os
import re
import time
from pathlib import Path
import requests

from config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID

DATA_DIR = Path(os.getenv("DATA_DIR", "."))
DATA_DIR.mkdir(parents=True, exist_ok=True)

ALERTS_PATH = DATA_DIR / "alerts.json"
OFFSET_PATH = DATA_DIR / ".tg_offset.json"
SEED_ALERTS_PATH = Path("alerts.json")

VALID_SYMBOLS = {"EURUSD", "GBPUSD", "GBPAUD", "XAUUSD", "BTC", "JPN225"}
VALID_DIRECTIONS = {"above", "below"}


def _load_alerts(path: Path = ALERTS_PATH) -> list[dict]:
    if not path.exists():
        if SEED_ALERTS_PATH.exists() and path.resolve() != SEED_ALERTS_PATH.resolve():
            path.write_text(SEED_ALERTS_PATH.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            return []
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (json.JSONDecodeError, OSError):
        return []


def _save_alerts(alerts: list[dict], path: Path = ALERTS_PATH) -> None:
    with path.open("w", encoding="utf-8") as handle:
        json.dump(alerts, handle, indent=2)


def _load_offset(path: Path = OFFSET_PATH) -> int | None:
    if not path.exists():
        return None
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data.get("offset")
    except (json.JSONDecodeError, OSError):
        return None


def _save_offset(offset: int, path: Path = OFFSET_PATH) -> None:
    with path.open("w", encoding="utf-8") as handle:
        json.dump({"offset": offset}, handle)


def _reply(text: str) -> bool:
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {"chat_id": TELEGRAM_CHAT_ID, "text": text, "parse_mode": "HTML"}
    try:
        resp = requests.post(url, json=payload, timeout=10)
        resp.raise_for_status()
        return True
    except requests.RequestException as exc:
        print(f"[Telegram Reply Error] {exc}")
        return False


def _slug_id(symbol: str, direction: str) -> str:
    suffix = "high" if direction == "above" else "low"
    return f"{symbol.lower()}-{suffix}"


def _parse_positive_price(raw_value: str) -> float | None:
    try:
        value = float(raw_value)
    except ValueError:
        return None
    if not (value > 0) or value == float("inf"):
        return None
    return value


def handle_command(text: str) -> str:
    parts = text.strip().split()
    if not parts:
        return ""

    cmd = parts[0].lower().split("@")[0]

    if cmd == "/list":
        alerts = _load_alerts()
        if not alerts:
            return "Watchlist is empty."
        lines = ["<b>Watchlist</b>"]
        for a in alerts:
            status = "ON" if a.get("enabled", True) else "PAUSED"
            lines.append(
                f"• <code>{a['id']}</code>: {a['symbol']} {a['direction']} {a['target']} [{status}]"
            )
        return "\n".join(lines)

    if cmd == "/add":
        if len(parts) != 4:
            return "Usage: <code>/add BTC above 95432.5</code>"
        symbol = parts[1].upper()
        direction = parts[2].lower()
        if symbol not in VALID_SYMBOLS:
            return f"Unsupported symbol: {symbol}"
        if direction not in VALID_DIRECTIONS:
            return "Direction must be <b>above</b> or <b>below</b>."
        target = _parse_positive_price(parts[3])
        if target is None:
            return "Target must be a positive finite number."

        alerts = _load_alerts()
        alert_id = _slug_id(symbol, direction)
        for alert in alerts:
            if alert["id"] == alert_id:
                alert["target"] = target
                alert["enabled"] = True
                _save_alerts(alerts)
                return f"Updated <code>{alert_id}</code> → {symbol} {direction} {target}"

        alerts.append({
            "id": alert_id,
            "symbol": symbol,
            "direction": direction,
            "target": target,
            "enabled": True,
        })
        _save_alerts(alerts)
        return f"Added <code>{alert_id}</code> → {symbol} {direction} {target}"

    if cmd == "/edit":
        if len(parts) not in (3, 4):
            return (
                "Usage:\n"
                "<code>/edit btc-high 98500</code>\n"
                "<code>/edit btc-high below 94000</code>"
            )

        target_id = re.sub(r"[^a-z0-9-]", "", parts[1].lower())
        if len(parts) == 3:
            new_direction = None
            raw_price = parts[2]
        else:
            new_direction = parts[2].lower()
            raw_price = parts[3]
            if new_direction not in VALID_DIRECTIONS:
                return "Direction must be <b>above</b> or <b>below</b>."

        new_target = _parse_positive_price(raw_price)
        if new_target is None:
            return "Target must be a positive finite number."

        alerts = _load_alerts()
        for alert in alerts:
            if alert["id"] == target_id:
                alert["target"] = new_target
                if new_direction is not None:
                    alert["direction"] = new_direction
                _save_alerts(alerts)
                return (
                    f"Updated <code>{target_id}</code> → "
                    f"{alert['symbol']} {alert['direction']} {new_target}"
                )

        return f"Alert not found: <code>{target_id}</code>"

    if cmd in {"/pause", "/resume", "/del"}:
        if len(parts) != 2:
            return f"Usage: <code>{cmd} btc-high</code>"
        target_id = re.sub(r"[^a-z0-9-]", "", parts[1].lower())
        alerts = _load_alerts()

        if cmd == "/del":
            new_alerts = [a for a in alerts if a["id"] != target_id]
            if len(new_alerts) == len(alerts):
                return f"Alert not found: <code>{target_id}</code>"
            _save_alerts(new_alerts)
            return f"Deleted <code>{target_id}</code>."

        enabled = cmd == "/resume"
        for alert in alerts:
            if alert["id"] == target_id:
                alert["enabled"] = enabled
                _save_alerts(alerts)
                state_word = "Resumed" if enabled else "Paused"
                return f"{state_word} <code>{target_id}</code>."
        return f"Alert not found: <code>{target_id}</code>"

    return (
        "Commands:\n"
        "/add SYMBOL above|below PRICE\n"
        "/edit ID [above|below] PRICE\n"
        "/list\n"
        "/pause ID\n"
        "/resume ID\n"
        "/del ID"
    )


def poll_commands(long_poll_timeout: int = 0) -> None:
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getUpdates"
    params = {"timeout": long_poll_timeout, "allowed_updates": ["message", "edited_message"]}
    offset = _load_offset()
    if offset is not None:
        params["offset"] = offset

    resp = requests.get(url, params=params, timeout=long_poll_timeout + 15)
    resp.raise_for_status()
    updates = resp.json().get("result", [])

    max_update_id = None
    for upd in updates:
        update_id = upd["update_id"]
        max_update_id = update_id if max_update_id is None else max(max_update_id, update_id)

        msg = upd.get("message") or upd.get("edited_message") or {}
        chat_id = str(msg.get("chat", {}).get("id", ""))
        text = (msg.get("text") or "").strip()

        if chat_id != str(TELEGRAM_CHAT_ID) or not text.startswith("/"):
            continue

        reply = handle_command(text)
        if reply:
            _reply(reply)

    if max_update_id is not None:
        _save_offset(max_update_id + 1)


def command_loop(stop_event=None) -> None:
    print("[CMD] Starting fast Telegram command loop (long-poll=25s)")
    while True:
        if stop_event is not None and stop_event.is_set():
            break
        try:
            poll_commands(long_poll_timeout=25)
        except Exception as exc:
            print(f"[CMD Loop] {exc}")
            time.sleep(2)


if __name__ == "__main__":
    command_loop()
