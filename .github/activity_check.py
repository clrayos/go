"""Daily quiet-app check for am.go (run by .github/workflows/keep-counter.yml).

Reads the daily counters the app keeps (visits-YYYY-MM-DD, prints-YYYY-MM-DD, UTC days) and works out how many
days it has been since anyone opened the app or printed. After QUIET_DAYS with nothing, it opens one GitHub issue
that mentions @clrayos; once there's activity again it closes that issue. Only numbers are involved.

If the counter service (Abacus) is down, it keeps retrying for about 12 minutes, then gives up quietly for the day.
The days in a row are kept in .github/outage.txt; only after OUTAGE_DAYS in a row does it open an issue, which
closes by itself when the service answers again.
"""
import datetime as dt, json, os, subprocess, sys, time, urllib.request, urllib.error

NS = "archivedmoments-go"
START = dt.date(2026, 11, 28)      # daily counters exist from this day on
QUIET_DAYS = 14
LOOKBACK = 60
TITLE = "am.go has been quiet"
OUTAGE_DAYS = 3                    # alert after this many days in a row without an answer
OUTAGE_TITLE = "am.go's counter service has been down"
OUTAGE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "outage.txt")   # "count last-date"
WAITS = [5, 30, 60, 120, 240, 300]  # seconds between tries, shared by the whole run (about 12 minutes)

class Outage(Exception):
    pass

waits = list(WAITS)

def get(key):
    url = f"https://abacus.jasoncameron.dev/get/{NS}/{key}"
    while True:
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "am.go-keepalive"}), timeout=30) as r:
                return int(json.load(r)["value"])
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return 0
            why = f"HTTP {e.code}"
        except Exception as e:
            why = f"{type(e).__name__}: {e}"
        if not waits:
            raise Outage(f"could not read {key} ({why})")
        w = waits.pop(0)
        print(f"{key}: {why}; trying again in {w}s", flush=True)
        time.sleep(w)

def gh(*args):
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout

def open_issues(title):
    found = json.loads(gh("issue", "list", "--state", "open", "--search", f'"{title}" in:title', "--json", "number,title"))
    return [i for i in found if i["title"].startswith(title)]

def read_outage():
    try:
        n, last = open(OUTAGE_FILE).read().split()
        return int(n), dt.date.fromisoformat(last)
    except (OSError, ValueError):
        return 0, None

def service_down(err):
    n, last = read_outage()
    if last != today:              # a second run on the same day doesn't count twice
        n = n + 1 if last and (today - last).days <= 2 else 1   # GitHub can start a daily job hours late
        with open(OUTAGE_FILE, "w") as f:
            f.write(f"{n} {today}\n")
    print(f"::warning::Counter service not answering, day {n} in a row: {err}")
    if n >= OUTAGE_DAYS and not open_issues(OUTAGE_TITLE):
        gh("issue", "create", "--title", f"{OUTAGE_TITLE} for {n} days", "--body",
           f"@clrayos Abacus, the free service that keeps am.go's counters, hasn't answered for **{n} days in a row**.\n\n"
           "Photos, printing and saving still work; only the counters are affected. If this goes on, ask Claude "
           "about moving the counters somewhere else.\n\nThis issue closes by itself when the service is back.")
        print("opened an outage issue")

def service_back():
    if read_outage()[0]:
        os.remove(OUTAGE_FILE)
        print("counter service is answering again")
    for i in open_issues(OUTAGE_TITLE):
        gh("issue", "close", str(i["number"]), "--comment", "The counter service is answering again. Closing this.")

today = dt.datetime.now(dt.timezone.utc).date()
def quiet_days():
    for i in range(LOOKBACK):
        d = today - dt.timedelta(days=i)
        if d < START:
            break
        k = d.isoformat()
        v, p = get("visits-" + k), get("prints-" + k)
        time.sleep(0.5)
        if i == 0:
            print(f"today ({k}): {v} visits, {p} prints")
        if v or p:
            print(f"last activity: {k} ({v} visits, {p} prints) -> {i} quiet day(s)")
            return i
    q = min((today - START).days, LOOKBACK)
    print(f"no activity found since {START} -> {q} quiet day(s)")
    return q

try:
    quiet = quiet_days()
except Outage as e:
    service_down(e)
    sys.exit(0)
service_back()

mine = open_issues(TITLE)

if quiet >= QUIET_DAYS and not mine:
    body = (f"@clrayos nobody has opened or printed with am.go for **{quiet} days**.\n\n"
            "Nothing is broken and nothing has been switched off: the counters are kept alive every day by this job. "
            "This is just a heads-up in case you'd like to share the link again: https://amphotobooth.com/go\n\n"
            "This issue closes by itself as soon as someone uses the app.")
    gh("issue", "create", "--title", f"{TITLE} for {quiet} days", "--body", body)
    print("opened a quiet-app issue")
elif quiet < QUIET_DAYS and mine:
    for i in mine:
        gh("issue", "close", str(i["number"]), "--comment", f"Someone used am.go again ({quiet} day(s) ago), so it's active again. Closing this.")
    print("activity is back: closed the quiet-app issue")
else:
    print("nothing to do")
