import json
import time
from pathlib import Path

from config import COOLDOWN_SECONDS, POLL_SECONDS
from notifier import send_telegram_alert
from prices import get_all_prices

ALERTS_PATH = Path("alerts.json")
STATE_PATH = Path(".alert_state.json")


def load_alerts(path: Path = ALERTS_PATH) -> list[dict]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    return [item for item in data if item.get("enabled", True)]


def load_state(path: Path = STATE_PATH) -> dict[str, float]:
    if not path.exists():
        return {}
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (json.JSONDecodeError, OSError):
        return {}


def save_state(state: dict[str, float], path: Path = STATE_PATH) -> None:
    with path.open("w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=2)


def is_triggered(price: float, direction: str, target: float) -> bool:
    if direction == "above":
        return price >= target
    if direction == "below":
        return price <= target
    return False


def format_alert(alert: dict, price: float) -> str:
    symbol = alert["symbol"]
    direction = alert["direction"].upper()
    target = alert["target"]
    return (
        f"<b>Price Alert Triggered</b>\n"
        f"Pair: <b>{symbol}</b>\n"
        f"Condition: {direction} {target:,.4f}\n"
        f"Current Price: <b>{price:,.4f}</b>"
    )


def run_once() -> None:
    alerts = load_alerts()
    if not alerts:
        print("[Bot] No enabled alerts in alerts.json.")
        return

    prices = get_all_prices()
    state = load_state()
    now = time.time()
    state_changed = False

    for alert in alerts:
        alert_id = alert["id"]
        symbol = alert["symbol"]
        price = prices.get(symbol)
        if price is None:
            print(f"[Bot] Skipping {alert_id}: no price for {symbol}")
            continue

        if not is_triggered(price, alert["direction"], float(alert["target"])):
            continue

        last_sent = state.get(alert_id, 0.0)
        if now - last_sent < COOLDOWN_SECONDS:
            continue

        message = format_alert(alert, price)
        if send_telegram_alert(message):
            state[alert_id] = now
            state_changed = True
            print(f"[Bot] Sent alert for {alert_id} ({symbol} @ {price:,.4f})")

    if state_changed:
        save_state(state)


def main() -> None:
    print(f"[Bot] Starting alert loop (poll={POLL_SECONDS}s, cooldown={COOLDOWN_SECONDS}s)")
    while True:
        try:
            run_once()
        except Exception as exc:
            print(f"[Bot Error] Cycle failed: {exc}")
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    run_once()
