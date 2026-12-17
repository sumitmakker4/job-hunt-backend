"""Countries, cities and currencies: where a job is, and whether a remote job is open to you.

Everything is matched on plain text, because every job source writes locations differently
("Bengaluru, Karnataka, India", "Remote - US", "London, UK", "San Francisco, CA").
"""

import re

# ---------------------------------------------------------------- countries
# code: (name, currency, regions, extra aliases)
_C = {
    "US": ("United States", "USD", ["americas", "north america"], ["usa", "u.s.", "u.s.a.", "united states of america", "america"]),
    "CA": ("Canada", "CAD", ["americas", "north america"], []),
    "MX": ("Mexico", "MXN", ["americas", "latam", "north america"], ["méxico"]),
    "BR": ("Brazil", "BRL", ["americas", "latam", "south america"], ["brasil"]),
    "AR": ("Argentina", "ARS", ["americas", "latam", "south america"], []),
    "CO": ("Colombia", "COP", ["americas", "latam", "south america"], []),
    "CL": ("Chile", "CLP", ["americas", "latam", "south america"], []),
    "GB": ("United Kingdom", "GBP", ["europe", "emea"], ["uk", "u.k.", "england", "scotland", "wales", "great britain", "britain"]),
    "IE": ("Ireland", "EUR", ["europe", "eu", "emea"], []),
    "DE": ("Germany", "EUR", ["europe", "eu", "emea", "dach"], ["deutschland"]),
    "FR": ("France", "EUR", ["europe", "eu", "emea"], []),
    "NL": ("Netherlands", "EUR", ["europe", "eu", "emea", "benelux"], ["the netherlands", "holland"]),
    "BE": ("Belgium", "EUR", ["europe", "eu", "emea", "benelux"], []),
    "ES": ("Spain", "EUR", ["europe", "eu", "emea"], ["españa"]),
    "PT": ("Portugal", "EUR", ["europe", "eu", "emea"], []),
    "IT": ("Italy", "EUR", ["europe", "eu", "emea"], ["italia"]),
    "CH": ("Switzerland", "CHF", ["europe", "emea", "dach"], []),
    "AT": ("Austria", "EUR", ["europe", "eu", "emea", "dach"], []),
    "SE": ("Sweden", "SEK", ["europe", "eu", "emea", "nordics"], []),
    "NO": ("Norway", "NOK", ["europe", "emea", "nordics"], []),
    "DK": ("Denmark", "DKK", ["europe", "eu", "emea", "nordics"], []),
    "FI": ("Finland", "EUR", ["europe", "eu", "emea", "nordics"], []),
    "PL": ("Poland", "PLN", ["europe", "eu", "emea", "cee"], ["polska"]),
    "CZ": ("Czechia", "CZK", ["europe", "eu", "emea", "cee"], ["czech republic"]),
    "RO": ("Romania", "RON", ["europe", "eu", "emea", "cee"], []),
    "UA": ("Ukraine", "UAH", ["europe", "emea", "cee"], []),
    "TR": ("Turkey", "TRY", ["europe", "emea"], ["türkiye", "turkiye"]),
    "IL": ("Israel", "ILS", ["emea", "middle east"], []),
    "AE": ("United Arab Emirates", "AED", ["emea", "middle east", "gcc"], ["uae", "dubai", "abu dhabi"]),
    "SA": ("Saudi Arabia", "SAR", ["emea", "middle east", "gcc"], ["ksa"]),
    "EG": ("Egypt", "EGP", ["emea", "africa", "middle east"], []),
    "ZA": ("South Africa", "ZAR", ["emea", "africa"], []),
    "NG": ("Nigeria", "NGN", ["emea", "africa"], []),
    "KE": ("Kenya", "KES", ["emea", "africa"], []),
    "IN": ("India", "INR", ["apac", "asia", "south asia"], ["bharat"]),
    "PK": ("Pakistan", "PKR", ["apac", "asia", "south asia"], []),
    "BD": ("Bangladesh", "BDT", ["apac", "asia", "south asia"], []),
    "LK": ("Sri Lanka", "LKR", ["apac", "asia", "south asia"], []),
    "NP": ("Nepal", "NPR", ["apac", "asia", "south asia"], []),
    "SG": ("Singapore", "SGD", ["apac", "asia", "southeast asia"], []),
    "MY": ("Malaysia", "MYR", ["apac", "asia", "southeast asia"], []),
    "ID": ("Indonesia", "IDR", ["apac", "asia", "southeast asia"], []),
    "PH": ("Philippines", "PHP", ["apac", "asia", "southeast asia"], []),
    "VN": ("Vietnam", "VND", ["apac", "asia", "southeast asia"], ["viet nam"]),
    "TH": ("Thailand", "THB", ["apac", "asia", "southeast asia"], []),
    "JP": ("Japan", "JPY", ["apac", "asia"], []),
    "KR": ("South Korea", "KRW", ["apac", "asia"], ["korea"]),
    "CN": ("China", "CNY", ["apac", "asia"], []),
    "HK": ("Hong Kong", "HKD", ["apac", "asia"], []),
    "TW": ("Taiwan", "TWD", ["apac", "asia"], []),
    "AU": ("Australia", "AUD", ["apac", "oceania", "anz"], []),
    "NZ": ("New Zealand", "NZD", ["apac", "oceania", "anz"], []),
}

COUNTRIES = {code: {"code": code, "name": n, "currency": cur, "regions": regs, "aliases": [n.lower(), *al]}
             for code, (n, cur, regs, al) in _C.items()}

# ---------------------------------------------------------------- currencies
# Approximate USD value of one unit. Only used to compare and convert salaries, so rough is fine.
USD_PER = {
    "USD": 1, "EUR": 1.08, "GBP": 1.27, "CHF": 1.13, "CAD": 0.73, "AUD": 0.66, "NZD": 0.60, "SGD": 0.74,
    "HKD": 0.128, "INR": 0.0114, "PKR": 0.0036, "BDT": 0.0083, "LKR": 0.0033, "NPR": 0.0071, "AED": 0.272,
    "SAR": 0.267, "ILS": 0.27, "TRY": 0.029, "EGP": 0.02, "ZAR": 0.054, "NGN": 0.00065, "KES": 0.0077,
    "SEK": 0.095, "NOK": 0.093, "DKK": 0.145, "PLN": 0.25, "CZK": 0.043, "RON": 0.22, "UAH": 0.024,
    "JPY": 0.0067, "KRW": 0.00073, "CNY": 0.138, "TWD": 0.031, "MYR": 0.22, "IDR": 0.000062, "PHP": 0.017,
    "VND": 0.00004, "THB": 0.029, "BRL": 0.18, "MXN": 0.055, "ARS": 0.001, "COP": 0.00024, "CLP": 0.00105,
}
SYMBOL = {"USD": "$", "EUR": "€", "GBP": "£", "INR": "₹", "JPY": "¥", "CNY": "¥", "KRW": "₩", "AUD": "A$",
          "CAD": "C$", "NZD": "NZ$", "SGD": "S$", "HKD": "HK$", "BRL": "R$", "CHF": "CHF ", "AED": "AED ",
          "PHP": "₱", "TRY": "₺", "ILS": "₪", "UAH": "₴", "NGN": "₦", "VND": "₫", "THB": "฿", "PLN": "zł "}


def currency_info(code: str) -> dict:
    code = code if code in USD_PER else "USD"
    # how salaries are written there: India uses lakhs per annum, the rest thousands ("120k")
    unit = "lpa" if code == "INR" else ("m" if USD_PER[code] < 0.002 else "k")
    return {"code": code, "symbol": SYMBOL.get(code, code + " "), "per_usd": 1 / USD_PER[code], "unit": unit}


# ---------------------------------------------------------------- cities and metro areas
# metro name: (country, aliases). A job "near you" is in the same metro as the city you chose.
METROS = {
    # India
    "Delhi NCR": ("IN", ["delhi", "new delhi", "noida", "greater noida", "gurgaon", "gurugram", "ghaziabad", "faridabad", "ncr"]),
    "Bengaluru": ("IN", ["bengaluru", "bangalore"]),
    "Mumbai": ("IN", ["mumbai", "navi mumbai", "thane", "bombay"]),
    "Pune": ("IN", ["pune"]),
    "Hyderabad": ("IN", ["hyderabad", "secunderabad"]),
    "Chennai": ("IN", ["chennai", "madras"]),
    "Kolkata": ("IN", ["kolkata", "calcutta"]),
    "Ahmedabad": ("IN", ["ahmedabad", "gandhinagar"]),
    "Chandigarh": ("IN", ["chandigarh", "mohali", "panchkula"]),
    "Jaipur": ("IN", ["jaipur"]),
    "Kochi": ("IN", ["kochi", "cochin"]),
    "Thiruvananthapuram": ("IN", ["thiruvananthapuram", "trivandrum"]),
    "Coimbatore": ("IN", ["coimbatore"]),
    "Indore": ("IN", ["indore"]),
    # Americas
    "San Francisco Bay Area": ("US", ["san francisco", "bay area", "oakland", "san jose", "palo alto", "mountain view",
                                      "sunnyvale", "menlo park", "redwood city", "santa clara", "cupertino", "san mateo"]),
    "New York": ("US", ["new york", "nyc", "brooklyn", "manhattan", "jersey city"]),
    "Seattle": ("US", ["seattle", "bellevue", "redmond", "kirkland"]),
    "Los Angeles": ("US", ["los angeles", "santa monica", "irvine", "pasadena"]),
    "Boston": ("US", ["boston", "cambridge, ma"]),
    "Austin": ("US", ["austin"]),
    "Chicago": ("US", ["chicago"]),
    "Denver": ("US", ["denver", "boulder"]),
    "Atlanta": ("US", ["atlanta"]),
    "Washington DC": ("US", ["washington, dc", "washington dc", "arlington, va", "reston"]),
    "Dallas": ("US", ["dallas", "plano", "irving"]),
    "Miami": ("US", ["miami"]),
    "Toronto": ("CA", ["toronto", "mississauga", "waterloo"]),
    "Vancouver": ("CA", ["vancouver", "burnaby"]),
    "Montreal": ("CA", ["montreal", "montréal"]),
    "Mexico City": ("MX", ["mexico city", "ciudad de méxico", "cdmx"]),
    "São Paulo": ("BR", ["são paulo", "sao paulo"]),
    "Buenos Aires": ("AR", ["buenos aires"]),
    "Bogotá": ("CO", ["bogotá", "bogota"]),
    # Europe, Middle East, Africa
    "London": ("GB", ["london"]),
    "Manchester": ("GB", ["manchester"]),
    "Edinburgh": ("GB", ["edinburgh"]),
    "Dublin": ("IE", ["dublin"]),
    "Berlin": ("DE", ["berlin"]),
    "Munich": ("DE", ["munich", "münchen", "munchen"]),
    "Hamburg": ("DE", ["hamburg"]),
    "Frankfurt": ("DE", ["frankfurt"]),
    "Paris": ("FR", ["paris"]),
    "Amsterdam": ("NL", ["amsterdam"]),
    "Rotterdam": ("NL", ["rotterdam"]),
    "Brussels": ("BE", ["brussels", "bruxelles"]),
    "Madrid": ("ES", ["madrid"]),
    "Barcelona": ("ES", ["barcelona"]),
    "Lisbon": ("PT", ["lisbon", "lisboa"]),
    "Milan": ("IT", ["milan", "milano"]),
    "Zurich": ("CH", ["zurich", "zürich"]),
    "Vienna": ("AT", ["vienna", "wien"]),
    "Stockholm": ("SE", ["stockholm"]),
    "Oslo": ("NO", ["oslo"]),
    "Copenhagen": ("DK", ["copenhagen", "københavn"]),
    "Helsinki": ("FI", ["helsinki"]),
    "Warsaw": ("PL", ["warsaw", "warszawa"]),
    "Kraków": ("PL", ["kraków", "krakow"]),
    "Prague": ("CZ", ["prague", "praha"]),
    "Bucharest": ("RO", ["bucharest"]),
    "Istanbul": ("TR", ["istanbul"]),
    "Tel Aviv": ("IL", ["tel aviv", "herzliya"]),
    "Dubai": ("AE", ["dubai"]),
    "Abu Dhabi": ("AE", ["abu dhabi"]),
    "Riyadh": ("SA", ["riyadh"]),
    "Cairo": ("EG", ["cairo"]),
    "Cape Town": ("ZA", ["cape town"]),
    "Johannesburg": ("ZA", ["johannesburg", "sandton"]),
    "Lagos": ("NG", ["lagos"]),
    "Nairobi": ("KE", ["nairobi"]),
    # Asia Pacific
    "Singapore": ("SG", ["singapore"]),
    "Kuala Lumpur": ("MY", ["kuala lumpur"]),
    "Jakarta": ("ID", ["jakarta"]),
    "Manila": ("PH", ["manila", "makati", "taguig"]),
    "Ho Chi Minh City": ("VN", ["ho chi minh", "saigon"]),
    "Bangkok": ("TH", ["bangkok"]),
    "Tokyo": ("JP", ["tokyo"]),
    "Seoul": ("KR", ["seoul"]),
    "Shanghai": ("CN", ["shanghai"]),
    "Beijing": ("CN", ["beijing"]),
    "Shenzhen": ("CN", ["shenzhen"]),
    "Hong Kong": ("HK", ["hong kong"]),
    "Taipei": ("TW", ["taipei"]),
    "Karachi": ("PK", ["karachi"]),
    "Lahore": ("PK", ["lahore"]),
    "Islamabad": ("PK", ["islamabad"]),
    "Dhaka": ("BD", ["dhaka"]),
    "Colombo": ("LK", ["colombo"]),
    "Kathmandu": ("NP", ["kathmandu"]),
    "Sydney": ("AU", ["sydney"]),
    "Melbourne": ("AU", ["melbourne"]),
    "Brisbane": ("AU", ["brisbane"]),
    "Auckland": ("NZ", ["auckland"]),
    "Wellington": ("NZ", ["wellington"]),
}

# State/province names and codes that give away the country ("Austin, TX", "Pune, Maharashtra")
_STATES = {
    "US": ["alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut", "delaware", "florida",
           "georgia", "hawaii", "idaho", "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine",
           "maryland", "massachusetts", "michigan", "minnesota", "mississippi", "missouri", "montana", "nebraska",
           "nevada", "new hampshire", "new jersey", "new mexico", "north carolina", "north dakota", "ohio", "oklahoma",
           "oregon", "pennsylvania", "rhode island", "south carolina", "south dakota", "tennessee", "texas", "utah",
           "vermont", "virginia", "west virginia", "wisconsin", "wyoming"],
    "CA": ["ontario", "quebec", "québec", "british columbia", "alberta", "manitoba", "nova scotia"],
    "IN": ["maharashtra", "karnataka", "tamil nadu", "telangana", "haryana", "uttar pradesh", "west bengal",
           "gujarat", "rajasthan", "kerala", "punjab", "madhya pradesh", "andhra pradesh", "odisha"],
    "AU": ["new south wales", "victoria", "queensland"],
}
# (IN is left out: in job feeds it far more often means India than Indiana)
_US_CODES = ("AL AK AZ AR CA CO CT DE FL GA HI ID IL IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND "
             "OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC").split()
_CA_CODES = "ON QC BC AB MB NS".split()


def _rx(words):
    words = sorted({w for w in words if w}, key=len, reverse=True)
    return re.compile(r"(?<![\w])(" + "|".join(re.escape(w) for w in words) + r")(?![\w])", re.I)


_METRO_RX = [(name, cc, _rx(al)) for name, (cc, al) in METROS.items()]
_COUNTRY_RX = [(code, _rx(c["aliases"])) for code, c in COUNTRIES.items()]
_STATE_RX = [(code, _rx(names)) for code, names in _STATES.items()]
# "Austin, TX" / "Toronto, ON": a state code right after a comma, in capitals
_US_CODE_RX = re.compile(r",\s*(" + "|".join(_US_CODES) + r")\b")
_CA_CODE_RX = re.compile(r",\s*(" + "|".join(_CA_CODES) + r")\b")
_ISO_RX = re.compile(r"(?:^|[,(\s/|:;-])(" + "|".join(COUNTRIES) + r")(?:$|[,)\s/|:;-])")

REGION_WORDS = {
    "europe": "europe", "european": "europe", "eu": "eu", "emea": "emea", "eea": "eu", "dach": "dach",
    "nordics": "nordics", "nordic": "nordics", "benelux": "benelux", "cee": "cee", "eastern europe": "cee",
    "apac": "apac", "asia": "asia", "asia pacific": "apac", "asia-pacific": "apac", "south asia": "south asia",
    "southeast asia": "southeast asia", "sea": "southeast asia", "oceania": "oceania", "anz": "anz",
    "americas": "americas", "amer": "americas", "apj": "apac", "north america": "north america", "latam": "latam", "latin america": "latam",
    "south america": "south america", "africa": "africa", "middle east": "middle east", "mena": "middle east",
    "gcc": "gcc",
}
_REGION_RX = _rx(REGION_WORDS)
_WORLDWIDE_RX = re.compile(r"worldwide|anywhere|global|any\s*where|all countries|international|fully remote$", re.I)


def find_metro(text: str):
    """(metro name, country) for the first known city in the text, else (None, None)."""
    for name, cc, rx in _METRO_RX:
        if rx.search(text or ""):
            return name, cc
    return None, None


def find_countries(text: str) -> list[str]:
    """Every country named in the text (names, aliases, ISO codes, US/CA/IN/AU states)."""
    t = text or ""
    found = [code for code, rx in _COUNTRY_RX if rx.search(t)]
    for code, rx in _STATE_RX:
        if rx.search(t) and code not in found:
            found.append(code)
    if _US_CODE_RX.search(t) and "US" not in found:
        found.append("US")
    if _CA_CODE_RX.search(t) and "CA" not in found:
        found.append("CA")
    for m in _ISO_RX.finditer(t):
        code = m.group(1)
        # "Austin, CA" is California, not Canada, once we know it's the US
        if code not in found and not ("US" in found and code in _US_CODES):
            found.append(code)
    return found


def parse_location(text: str) -> tuple[str | None, str | None]:
    """(city, country code) as best we can tell from a location string."""
    metro, cc = find_metro(text)
    if metro:
        return metro, cc
    countries = find_countries(text)
    city = None
    first = (text or "").split(",")[0].strip()
    if countries and first and len(first) <= 40 and not re.search(r"remote|hybrid|anywhere|multiple|locations", first, re.I):
        if first.lower() not in COUNTRIES.get(countries[0], {}).get("aliases", []):
            city = first
    return city, (countries[0] if countries else None)


def remote_open_to(region_text: str, country: str) -> int | None:
    """Is a remote job with this location restriction open to someone in `country`?
    1 = yes, 0 = no (names other places only), None = it doesn't say."""
    t = (region_text or "").strip()
    if not t or t.lower() in ("remote", "remote job", "remote, remote", "fully remote"):
        return None
    if _WORLDWIDE_RX.search(t):
        return 1
    named = find_countries(t)
    metro, mcc = find_metro(t)
    if mcc and mcc not in named:
        named.append(mcc)
    if country in named:
        return 1
    regions = {REGION_WORDS[m.group(1).lower()] for m in _REGION_RX.finditer(t)}
    if regions:
        mine = set(COUNTRIES.get(country, {}).get("regions", []))
        if regions & mine:
            return 1
        return 0
    if named:
        return 0
    return None


def metro_aliases(city: str) -> list[str]:
    """The names that count as your city: the whole metro area for a known one."""
    if not city:
        return []
    for name, (cc, aliases) in METROS.items():
        if city.lower() == name.lower() or city.lower() in aliases:
            return [name.lower(), *aliases]
    return [city.lower()]


def is_near(job_city: str | None, job_location: str, user_city: str) -> bool:
    aliases = metro_aliases(user_city)
    if not aliases:
        return False
    rx = _rx(aliases)
    return bool(rx.search(job_city or "") or rx.search(job_location or ""))


def country_options():
    """For the settings form: every country, with its known cities."""
    cities = {}
    for name, (cc, _) in METROS.items():
        cities.setdefault(cc, []).append(name)
    return [{"code": c["code"], "name": c["name"], "currency": c["currency"], "cities": cities.get(c["code"], [])}
            for c in sorted(COUNTRIES.values(), key=lambda c: c["name"])]
