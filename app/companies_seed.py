"""Starting list of companies, their tier and careers page.

Tiers can be changed from the website (Companies page, or by clicking a tier
badge on a job). The seed only inserts companies that are missing, so your
changes are never overwritten.

ats / ats_slug: companies whose job boards expose a public feed. These are
pulled by the "Company career portals" source. workday slugs are
"host|tenant|site".
"""

import json
import re

# (name, tier, careers_url, aliases, ats, ats_slug)
COMPANIES = [
    # ---------------- Top tier: big IT services, Big 4, large MNC product companies
    ("TCS", "top", "https://ibegin.tcs.com/iBegin/", ["tata consultancy services", "tata consultancy"], None, None),
    ("Infosys", "top", "https://career.infosys.com/joblist", ["infosys limited", "infosys bpm"], None, None),
    ("Wipro", "top", "https://careers.wipro.com/", [], None, None),
    ("HCLTech", "top", "https://www.hcltech.com/careers", ["hcl", "hcl technologies", "hcl tech"], None, None),
    ("Tech Mahindra", "top", "https://careers.techmahindra.com/", ["techm"], None, None),
    ("Accenture", "top", "https://www.accenture.com/in-en/careers", ["accenture in india"], "workday", "accenture.wd103.myworkdayjobs.com|accenture|AccentureCareers"),
    ("Deloitte", "top", "https://www2.deloitte.com/in/en/careers.html", ["deloitte usi", "deloitte india", "deloitte consulting"], None, None),
    ("Capgemini", "top", "https://www.capgemini.com/in-en/careers/", ["capgemini engineering"], None, None),
    ("Cognizant", "top", "https://careers.cognizant.com/", ["cognizant technology solutions"], None, None),
    ("IBM", "top", "https://www.ibm.com/careers", ["ibm india"], None, None),
    ("EY", "top", "https://www.ey.com/en_in/careers", ["ernst & young", "ernst and young", "ey gds", "ey global delivery services"], None, None),
    ("KPMG", "top", "https://kpmg.com/in/en/careers.html", ["kpmg india", "kpmg global services"], None, None),
    ("PwC", "top", "https://www.pwc.in/careers.html", ["pricewaterhousecoopers", "pwc india", "pwc ac"], None, None),
    ("LTIMindtree", "top", "https://www.ltimindtree.com/careers/", ["lti mindtree", "larsen & toubro infotech", "mindtree"], None, None),
    ("Google", "top", "https://www.google.com/about/careers/applications/jobs/results", ["google india"], None, None),
    ("Microsoft", "top", "https://jobs.careers.microsoft.com/", ["microsoft india"], None, None),
    ("Amazon", "top", "https://www.amazon.jobs/", ["amazon web services", "aws", "amazon development centre"], None, None),
    ("Adobe", "top", "https://careers.adobe.com/", [], "workday", "adobe.wd5.myworkdayjobs.com|adobe|external_experienced"),
    ("Salesforce", "top", "https://careers.salesforce.com/", [], "workday", "salesforce.wd12.myworkdayjobs.com|salesforce|External_Career_Site"),
    ("NVIDIA", "top", "https://www.nvidia.com/en-us/about-nvidia/careers/", [], "workday", "nvidia.wd5.myworkdayjobs.com|nvidia|NVIDIAExternalCareerSite"),
    ("Oracle", "top", "https://www.oracle.com/careers/", [], None, None),
    ("SAP", "top", "https://jobs.sap.com/", ["sap labs"], None, None),
    ("American Express", "top", "https://www.americanexpress.com/en-us/careers/", ["amex"], None, None),
    ("Goldman Sachs", "top", "https://www.goldmansachs.com/careers/", [], None, None),
    ("JPMorgan Chase", "top", "https://careers.jpmorgan.com/", ["jp morgan", "jpmorgan", "j.p. morgan"], None, None),
    ("Walmart Global Tech", "top", "https://careers.walmart.com/", ["walmart"], None, None),
    ("Uber", "top", "https://www.uber.com/us/en/careers/", [], None, None),
    ("Atlassian", "top", "https://www.atlassian.com/company/careers", [], None, None),
    ("Stripe", "top", "https://stripe.com/jobs", [], "greenhouse", "stripe"),
    ("Airbnb", "top", "https://careers.airbnb.com/", [], "greenhouse", "airbnb"),
    ("Databricks", "top", "https://www.databricks.com/company/careers", [], "greenhouse", "databricks"),
    ("Cloudflare", "top", "https://www.cloudflare.com/careers/", [], "greenhouse", "cloudflare"),
    ("MongoDB", "top", "https://www.mongodb.com/careers", [], "greenhouse", "mongodb"),
    ("Datadog", "top", "https://careers.datadoghq.com/", [], "greenhouse", "datadog"),
    ("Okta", "top", "https://www.okta.com/company/careers/", [], "greenhouse", "okta"),
    ("Coinbase", "top", "https://www.coinbase.com/careers", [], "greenhouse", "coinbase"),
    ("GitLab", "top", "https://about.gitlab.com/jobs/", [], "greenhouse", "gitlab"),
    ("Elastic", "top", "https://www.elastic.co/careers", [], "greenhouse", "elastic"),
    ("Twilio", "top", "https://www.twilio.com/en-us/company/jobs", [], "greenhouse", "twilio"),
    ("Rubrik", "top", "https://www.rubrik.com/company/careers", [], "greenhouse", "rubrik"),
    # ---------------- Mid tier: mid-size IT services / listed Indian product companies
    ("Nagarro", "mid", "https://www.nagarro.com/en/careers", [], None, None),
    ("Coforge", "mid", "https://www.coforge.com/careers", ["niit technologies"], None, None),
    ("Persistent Systems", "mid", "https://www.persistent.com/careers/", ["persistent"], None, None),
    ("Mphasis", "mid", "https://careers.mphasis.com/", [], None, None),
    ("Zensar", "mid", "https://www.zensar.com/careers", ["zensar technologies"], None, None),
    ("Hexaware", "mid", "https://hexaware.com/careers/", ["hexaware technologies"], None, None),
    ("Birlasoft", "mid", "https://www.birlasoft.com/careers", [], None, None),
    ("Publicis Sapient", "mid", "https://careers.publicissapient.com/", ["sapient"], None, None),
    ("GlobalLogic", "mid", "https://www.globallogic.com/career-search-page/", [], None, None),
    ("EPAM Systems", "mid", "https://www.epam.com/careers", ["epam"], None, None),
    ("Thoughtworks", "mid", "https://www.thoughtworks.com/careers", [], None, None),
    ("Sopra Steria", "mid", "https://www.soprasteria.in/careers", [], None, None),
    ("Genpact", "mid", "https://www.genpact.com/careers", [], None, None),
    ("R Systems", "mid", "https://www.rsystems.com/career/", ["r systems international"], None, None),
    ("Iris Software", "mid", "https://www.irissoftware.com/careers/", [], None, None),
    ("Infogain", "mid", "https://www.infogain.com/careers/", [], None, None),
    ("Xebia", "mid", "https://xebia.com/careers/", [], None, None),
    ("Cvent", "mid", "https://www.cvent.com/en/careers", [], None, None),
    ("Successive Digital", "mid", "https://successive.tech/careers/", ["successive technologies"], None, None),
    ("Appinventiv", "mid", "https://appinventiv.com/careers/", [], None, None),
    ("Zomato", "mid", "https://www.zomato.com/careers", ["eternal", "eternal limited"], None, None),
    ("Paytm", "mid", "https://paytm.com/careers", ["one97 communications", "one 97 communications"], None, None),
    ("PolicyBazaar", "mid", None, ["pb fintech", "policybazaar.com", "paisabazaar"], None, None),
    ("MakeMyTrip", "mid", "https://careers.makemytrip.com/", ["mmt", "goibibo"], None, None),
    ("Info Edge", "mid", "https://careers.infoedge.com/", ["naukri.com", "infoedge"], None, None),
    ("Nykaa", "mid", "https://www.nykaa.com/careers", ["fsn e-commerce"], None, None),
    ("Delhivery", "mid", "https://www.delhivery.com/careers", [], None, None),
    ("Swiggy", "mid", "https://careers.swiggy.com/", [], None, None),
    ("OYO", "mid", "https://www.oyorooms.com/careers/", ["oravel stays"], None, None),
    ("Druva", "mid", "https://www.druva.com/about/careers/", [], "greenhouse", "druva"),
    # ---------------- Startups
    ("Groww", "startup", "https://groww.in/careers", [], "greenhouse", "groww"),
    ("slice", "startup", "https://www.sliceit.com/careers", [], "greenhouse", "slice"),
    ("HackerRank", "startup", "https://www.hackerrank.com/careers/", [], "greenhouse", "hackerrank"),
    ("CRED", "startup", "https://careers.cred.club/", ["dreamplug"], "lever", "cred"),
    ("Meesho", "startup", "https://www.meesho.io/jobs", [], "lever", "meesho"),
    ("Zeta", "startup", "https://jobs.lever.co/zeta", ["zeta suite"], "lever", "zeta"),
    ("Mindtickle", "startup", "https://www.mindtickle.com/careers/", [], "lever", "mindtickle"),
    ("Notion", "startup", "https://www.notion.com/careers", [], "ashby", "notion"),
    ("Linear", "startup", "https://linear.app/careers", [], "ashby", "linear"),
    ("Ramp", "startup", "https://ramp.com/careers", [], "ashby", "ramp"),
    ("Replit", "startup", "https://replit.com/careers", [], "ashby", "replit"),
    ("Supabase", "startup", "https://supabase.com/careers", [], "ashby", "supabase"),
    ("PostHog", "startup", "https://posthog.com/careers", [], "ashby", "posthog"),
    ("Atlan", "startup", "https://atlan.com/careers/", [], "ashby", "atlan"),
    ("Sarvam AI", "startup", "https://www.sarvam.ai/careers", ["sarvam"], "ashby", "sarvam"),
    ("Cars24", "startup", "https://www.cars24.com/careers/", [], None, None),
    ("Spinny", "startup", "https://www.spinny.com/careers/", [], None, None),
    ("Zepto", "startup", "https://www.zeptonow.com/careers", ["kiranakart"], None, None),
    ("Razorpay", "startup", "https://razorpay.com/jobs/", [], None, None),
    ("PhonePe", "startup", "https://www.phonepe.com/careers/", [], None, None),
    ("Blinkit", "startup", "https://blinkit.com/careers", ["grofers"], None, None),
    ("Urban Company", "startup", "https://careers.urbancompany.com/", ["urbanclap"], None, None),
    ("Lenskart", "startup", "https://www.lenskart.com/careers", [], None, None),
    ("OfBusiness", "startup", None, ["ofb tech"], None, None),
    ("Innovaccer", "startup", "https://innovaccer.com/careers", [], None, None),
    ("Physics Wallah", "startup", None, ["physicswallah", "pw"], None, None),
    ("CarDekho", "startup", "https://careers.cardekho.com/", ["girnarsoft"], None, None),
    ("Classplus", "startup", "https://classplusapp.com/careers", [], None, None),
    ("Pristyn Care", "startup", None, [], None, None),
    ("Upstox", "startup", "https://upstox.com/careers/", [], None, None),
    ("Ola", "startup", "https://www.olacabs.com/careers", ["ani technologies", "ola electric", "krutrim"], None, None),
    # ---------------- Global: big tech, banks and well-known product companies
    ("Apple", "top", "https://jobs.apple.com", [], None, None),
    ("Meta", "top", "https://www.metacareers.com/jobs", ["facebook", "meta platforms"], None, None),
    ("Netflix", "top", "https://jobs.netflix.com", [], None, None),
    ("LinkedIn", "top", "https://careers.linkedin.com", [], None, None),
    ("Intel", "top", "https://jobs.intel.com", [], None, None),
    ("Cisco", "top", "https://jobs.cisco.com", [], None, None),
    ("Qualcomm", "top", "https://careers.qualcomm.com", [], None, None),
    ("Dell Technologies", "top", "https://jobs.dell.com", ["dell"], None, None),
    ("Siemens", "top", "https://jobs.siemens.com", ["siemens healthineers"], None, None),
    ("Bosch", "top", "https://www.bosch.com/careers/", ["robert bosch"], None, None),
    ("Intuit", "top", "https://www.intuit.com/careers/", [], None, None),
    ("PayPal", "top", "https://careers.pypl.com", [], None, None),
    ("Visa", "top", "https://corporate.visa.com/en/jobs/", [], None, None),
    ("Mastercard", "top", "https://careers.mastercard.com", [], None, None),
    ("Morgan Stanley", "top", "https://www.morganstanley.com/people-opportunities", [], None, None),
    ("Citi", "top", "https://jobs.citi.com", ["citigroup", "citibank"], None, None),
    ("Barclays", "top", "https://search.jobs.barclays", [], None, None),
    ("HSBC", "top", "https://www.hsbc.com/careers", [], None, None),
    ("Deutsche Bank", "top", "https://careers.db.com", [], None, None),
    ("UBS", "top", "https://www.ubs.com/global/en/careers.html", [], None, None),
    ("BlackRock", "top", "https://careers.blackrock.com", [], None, None),
    ("Bloomberg", "top", "https://www.bloomberg.com/company/careers/", ["bloomberg lp"], None, None),
    ("ServiceNow", "top", "https://careers.servicenow.com", [], None, None),
    ("Workday", "top", "https://www.workday.com/en-us/company/careers.html", [], None, None),
    ("Broadcom", "top", "https://www.broadcom.com/company/careers", ["vmware"], None, None),
    ("Shopify", "top", "https://www.shopify.com/careers", [], None, None),
    ("Booking.com", "top", "https://jobs.booking.com", ["booking holdings"], None, None),
    ("Spotify", "top", "https://www.lifeatspotify.com", [], None, None),
    ("Expedia Group", "top", "https://careers.expediagroup.com", ["expedia"], None, None),
    ("eBay", "top", "https://jobs.ebayinc.com", [], None, None),
    ("Snowflake", "top", "https://careers.snowflake.com", [], None, None),
    ("ByteDance", "top", "https://careers.tiktok.com", ["tiktok"], None, None),
    ("Alibaba", "top", "https://talent.alibaba.com", ["alibaba group"], None, None),
    ("Tencent", "top", "https://careers.tencent.com", [], None, None),
    ("Samsung", "top", "https://www.samsung.com/us/careers/", ["samsung electronics"], None, None),
    ("Sony", "top", "https://www.sony.com/en/SonyInfo/Careers/", [], None, None),
    ("Red Hat", "top", "https://www.redhat.com/en/jobs", [], None, None),
    ("Reddit", "top", "https://job-boards.greenhouse.io/reddit", [], "greenhouse", "reddit"),
    ("Pinterest", "top", "https://job-boards.greenhouse.io/pinterest", [], "greenhouse", "pinterest"),
    ("Dropbox", "top", "https://job-boards.greenhouse.io/dropbox", [], "greenhouse", "dropbox"),
    ("Block", "top", "https://job-boards.greenhouse.io/block", ["square", "cash app"], "greenhouse", "block"),
    ("Lyft", "top", "https://job-boards.greenhouse.io/lyft", [], "greenhouse", "lyft"),
    ("Instacart", "top", "https://job-boards.greenhouse.io/instacart", ["maplebear"], "greenhouse", "instacart"),
    ("OpenAI", "top", "https://openai.com/careers", [], "ashby", "openai"),
    # ---------------- Global: established mid-size companies and IT services
    ("Globant", "mid", "https://www.globant.com/careers", [], None, None),
    ("Endava", "mid", "https://www.endava.com/careers", [], None, None),
    ("DXC Technology", "mid", "https://dxc.com/careers", ["dxc"], None, None),
    ("NTT Data", "mid", "https://www.nttdata.com/global/en/careers", [], None, None),
    ("CGI", "mid", "https://www.cgi.com/en/careers", [], None, None),
    ("Kyndryl", "mid", "https://www.kyndryl.com/careers", [], None, None),
    ("Zalando", "mid", "https://jobs.zalando.com", [], None, None),
    ("Delivery Hero", "mid", "https://careers.deliveryhero.com", [], None, None),
    ("Grab", "mid", "https://grab.careers", [], None, None),
    ("Sea", "mid", "https://www.sea.com/careers", ["shopee", "garena"], None, None),
    ("Rakuten", "mid", "https://rakuten.careers", [], None, None),
    ("Canva", "mid", "https://www.canva.com/careers/", [], None, None),
    ("Revolut", "mid", "https://www.revolut.com/careers/", [], None, None),
    ("Klarna", "mid", "https://www.klarna.com/careers/", [], None, None),
    ("Wise", "mid", "https://job-boards.greenhouse.io/wise", ["transferwise"], "greenhouse", "wise"),
    ("Monzo", "mid", "https://job-boards.greenhouse.io/monzo", [], "greenhouse", "monzo"),
    ("N26", "mid", "https://job-boards.greenhouse.io/n26", [], "greenhouse", "n26"),
    ("Robinhood", "mid", "https://job-boards.greenhouse.io/robinhood", [], "greenhouse", "robinhood"),
    ("Affirm", "mid", "https://job-boards.greenhouse.io/affirm", [], "greenhouse", "affirm"),
    ("Asana", "mid", "https://job-boards.greenhouse.io/asana", [], "greenhouse", "asana"),
    ("Duolingo", "mid", "https://job-boards.greenhouse.io/duolingo", [], "greenhouse", "duolingo"),
    ("Intercom", "mid", "https://job-boards.greenhouse.io/intercom", [], "greenhouse", "intercom"),
    ("Celonis", "mid", "https://job-boards.greenhouse.io/celonis", [], "greenhouse", "celonis"),
    ("HelloFresh", "mid", "https://job-boards.greenhouse.io/hellofresh", [], "greenhouse", "hellofresh"),
    ("Discord", "mid", "https://job-boards.greenhouse.io/discord", [], "greenhouse", "discord"),
    ("Figma", "mid", "https://job-boards.greenhouse.io/figma", [], "greenhouse", "figma"),
    # ---------------- Global: startups
    ("Brex", "startup", "https://job-boards.greenhouse.io/brex", [], "greenhouse", "brex"),
    ("Gusto", "startup", "https://job-boards.greenhouse.io/gusto", [], "greenhouse", "gusto"),
    ("Airtable", "startup", "https://job-boards.greenhouse.io/airtable", [], "greenhouse", "airtable"),
]

_SUFFIXES = re.compile(
    r"\b(pvt|private|ltd|limited|inc|llc|llp|corp|corporation|co|company|gmbh|plc|"
    r"technologies|technology|solutions|services|software|india|global|group|labs)\b\.?"
)


def company_key(name: str) -> str:
    s = (name or "").lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = _SUFFIXES.sub(" ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s or (name or "").lower().strip()


def seed_companies(conn):
    for name, tier, careers, aliases, ats, slug in COMPANIES:
        key = company_key(name)
        conn.execute(
            "INSERT INTO companies(key, name, tier, careers_url, aliases, ats, ats_slug, custom) "
            "VALUES(?,?,?,?,?,?,?,0) ON CONFLICT(key) DO NOTHING",
            (key, name, tier, careers, json.dumps(aliases), ats, slug),
        )
        # keep non-tier info fresh for seeded companies (tier stays as you set it)
        conn.execute(
            "UPDATE companies SET careers_url=?, aliases=?, ats=?, ats_slug=? WHERE key=? AND custom=0",
            (careers, json.dumps(aliases), ats, slug, key),
        )


# company names that are ordinary words: only an exact name counts ("Sea", not "Sea Breeze Tech")
_EXACT_ONLY = {"block", "sea", "wise", "grab", "ola", "meta", "linear", "notion", "elastic", "slice", "visa", "citi"}


class TierIndex:
    """Maps any company name seen in a job to a known company."""

    def __init__(self, conn):
        self.exact = {}
        self.word_patterns = []
        for row in conn.execute("SELECT key, name, tier, aliases FROM companies"):
            names = [row["name"], *json.loads(row["aliases"] or "[]")]
            for n in names:
                k = company_key(n)
                if not k:
                    continue
                self.exact.setdefault(k, row)
                if len(k) >= 3 and k not in _EXACT_ONLY:
                    self.word_patterns.append((re.compile(rf"\b{re.escape(k)}\b"), row))
        # longer names first so "tech mahindra" wins over shorter aliases
        self.word_patterns.sort(key=lambda p: -len(p[0].pattern))

    def lookup(self, company_name: str):
        k = company_key(company_name)
        if k in self.exact:
            return self.exact[k]
        for pat, row in self.word_patterns:
            if pat.search(k):
                return row
        return None
