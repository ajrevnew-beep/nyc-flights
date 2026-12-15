"""Check CLE -> NYC round-trip fares and push a phone alert when one is cheap.

Needs two environment variables:
  SERPAPI_KEY  - free API key from serpapi.com
  NTFY_TOPIC   - a long, hard-to-guess topic name you subscribe to in the ntfy app
"""
import datetime
import json
import os
import pathlib
import urllib.parse
import urllib.request

# ---- Settings you can change -------------------------------------------------
ORIGIN = "CLE"
DESTINATIONS = "JFK,LGA,EWR"
OUTBOUND = "2026-12-21"
RETURN = "2026-12-23"
MAX_PRICE = 330          # alert when the round trip costs this much or less (USD)
# ------------------------------------------------------------------------------

STATE_FILE = pathlib.Path("state.json")


def search():
    params = {
        "engine": "google_flights",
        "departure_id": ORIGIN,
        "arrival_id": DESTINATIONS,
        "outbound_date": OUTBOUND,
        "return_date": RETURN,
        "type": "1",                 # round trip
        "currency": "USD",
        "hl": "en",
        "gl": "us",
        "deep_search": "true",       # match what the Google Flights website shows
        "api_key": os.environ["SERPAPI_KEY"],
    }
    url = "https://serpapi.com/search.json?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=120) as response:
        return json.load(response)


def notify(title, message, link):
    headers = {"Title": title, "Priority": "high"}
    if link:
        headers["Click"] = link
    request = urllib.request.Request(
        "https://ntfy.sh/" + os.environ["NTFY_TOPIC"],
        data=message.encode("utf-8"),
        headers=headers,
    )
    urllib.request.urlopen(request, timeout=30).close()


def describe(option):
    legs = option["flights"]
    first, last = legs[0], legs[-1]
    stops = len(legs) - 1
    return (
        f"{first.get('airline', 'Unknown airline')}, "
        f"{first['departure_airport']['id']} to {last['arrival_airport']['id']}, "
        f"leaves {first['departure_airport']['time']}, "
        f"{'nonstop' if stops == 0 else f'{stops} stop(s)'}"
    )


def main():
    if datetime.date.today().isoformat() > OUTBOUND:
        print("Travel date has passed. Nothing to do.")
        return

    data = search()
    if "error" in data:
        raise SystemExit("SerpApi error: " + data["error"])

    options = data.get("best_flights", []) + data.get("other_flights", [])
    options = [o for o in options if o.get("price")]
    if not options:
        raise SystemExit("No priced flights came back. Check the dates and airports.")

    cheapest = min(options, key=lambda o: o["price"])
    price = cheapest["price"]
    link = data.get("search_metadata", {}).get("google_flights_url", "")
    print(f"Cheapest round trip: ${price} - {describe(cheapest)}")

    first_run = not STATE_FILE.exists()
    state = {} if first_run else json.loads(STATE_FILE.read_text())
    last_alert = state.get("last_alert")

    # Alert on a cheap fare, but only again if it gets cheaper still.
    if price <= MAX_PRICE and (last_alert is None or price < last_alert):
        notify(f"Cheap NYC flight: ${price}", describe(cheapest) + ". Tap to view.", link)
        last_alert = price
    elif first_run:
        notify(
            f"Flight bot is running: ${price} now",
            f"I'll alert you at ${MAX_PRICE} or less. " + describe(cheapest),
            link,
        )

    if price > MAX_PRICE:
        last_alert = None    # if it goes up and drops again, tell me again

    STATE_FILE.write_text(json.dumps({"last_alert": last_alert, "last_price": price}))


if __name__ == "__main__":
    main()
