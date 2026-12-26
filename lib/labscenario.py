"""The mission scenario: what weaknesses a domain is given, and the missions that
go with them. One lab gets one scenario, fixed at build time and saved in the
domain controller's role vars, so three things always agree: what the Ansible role
plants, what the missions ask, and what the lab check looks for.

Everything here is deterministic from a seed, so the same seed always gives the
same lab. Only the Python standard library is used (no labcore), so the scenario
can be generated at build time and read back with nothing else loaded.

The difficulty decides how many weaknesses a lab gets and from how deep a pool,
how many hints each mission offers, and how much the points are worth. The seed
decides which weaknesses, which accounts, which passwords and which department
sizes - so two labs at the same difficulty are still different puzzles."""
import base64
import json
import random
import re

VERSION = 1

# --------------------------------------------------------------------------
# Difficulty
# --------------------------------------------------------------------------
# weaknesses: how many to plant. tier: how deep into the pool it may reach.
# hints: how many hints each mission offers (fewer, vaguer, higher up). factor:
# points multiplier (the same crack is worth more in a harder lab).
DIFFICULTY = {
    "easy":   {"label": "Easy",   "weaknesses": 3, "tier": 0, "hints": 3, "factor": 1.0,
               "blurb": "The classic three attack paths, spelled out, with plenty of hints."},
    "medium": {"label": "Medium", "weaknesses": 4, "tier": 1, "hints": 2, "factor": 1.3,
               "blurb": "A wider set of weaknesses and fewer hints."},
    "hard":   {"label": "Hard",   "weaknesses": 5, "tier": 2, "hints": 1, "factor": 1.7,
               "blurb": "Advanced paths like DCSync and delegation, one hint each."},
    "expert": {"label": "Expert", "weaknesses": 6, "tier": 3, "hints": 1, "factor": 2.2,
               "blurb": "The full pool, terse briefs, one hint. You're on your own."},
}
ORDER = ["easy", "medium", "hard", "expert"]
DEFAULT_DIFFICULTY = "medium"


def valid_difficulty(name):
    return name if name in DIFFICULTY else DEFAULT_DIFFICULTY


def difficulties():
    """For the build UI: the pickable difficulties, easiest first."""
    return [{"key": k, **{f: DIFFICULTY[k][f] for f in ("label", "blurb")}} for k in ORDER]


# --------------------------------------------------------------------------
# Pools the generator draws from
# --------------------------------------------------------------------------
FIRST = ["James", "Mary", "Robert", "Patricia", "John", "Jennifer", "Michael", "Linda", "David",
         "Elizabeth", "William", "Barbara", "Richard", "Susan", "Joseph", "Jessica", "Thomas",
         "Karen", "Charles", "Nancy", "Daniel", "Lisa", "Matthew", "Betty", "Anthony", "Sandra"]
LAST = ["Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller", "Davis", "Rodriguez",
        "Martinez", "Hernandez", "Lopez", "Gonzalez", "Wilson", "Anderson", "Taylor", "Moore",
        "Jackson", "Martin", "Lee", "Thompson", "White", "Harris", "Clark", "Lewis", "Walker"]
DEPARTMENTS = ["IT", "HR", "Finance", "Sales", "Operations", "Legal", "Marketing", "Support"]

# Service accounts: (sam, what it runs, SPN template). {dns} is filled in by the role.
SERVICES = [
    ("svc-sql", "SQL Server service account", "MSSQLSvc/sql.{dns}:1433"),
    ("svc-mssql", "database service account", "MSSQLSvc/db.{dns}:1433"),
    ("svc-web", "web application pool account", "HTTP/intranet.{dns}"),
    ("svc-iis", "IIS application account", "HTTP/portal.{dns}"),
    ("svc-backup", "backup service account", "BackupSvc/backup.{dns}"),
    ("svc-vmware", "VMware service account", "STS/vcenter.{dns}"),
    ("svc-exchange", "mail connector account", "SMTP/mail.{dns}"),
    ("svc-share", "file share service account", "CIFS/files.{dns}"),
    ("sql-svc", "reporting SQL account", "MSSQLSvc/reports.{dns}:1433"),
    ("svc-jenkins", "build server account", "HTTP/ci.{dns}"),
]

# Weak but genuinely crackable with a common wordlist and rules - so the crack
# mission can actually be finished. All are rockyou-class.
CRACKABLE = ["Summer2024!", "Autumn2023!", "Welcome1!", "Password1!", "Spring2024!", "Winter2023!",
             "Company123!", "Qwerty123!", "Letmein1!", "Baseball1!", "Changeme1!", "Monday01!",
             "Falcon2023!", "Hunter2024!", "Dragon123!", "Liverpool1!"]
# The password every ordinary account shares (also crackable, for spraying / reuse).
SHARED = ["Welcome2024!", "Company2024!", "Password123!", "Autumn2024!", "Start123!", "Default2024!"]

# Groups that shouldn't contain ordinary people - the privileged-membership weakness.
SENSITIVE_GROUPS = ["Backup Operators", "Account Operators", "Server Operators", "DnsAdmins", "Print Operators"]
NESTED_GROUP_NAMES = ["IT Admins", "Helpdesk Admins", "Workstation Admins", "Legacy Admins", "Tier 0 Support"]


# --------------------------------------------------------------------------
# The weakness catalogue. Each entry knows its tier (lowest difficulty it can
# appear at), what the role must plant, and how to turn itself into missions.
# "person" weaknesses target one of the generated users; "service" ones create a
# dedicated service account.
# --------------------------------------------------------------------------
TIER = {"easy": 0, "medium": 1, "hard": 2, "expert": 3}
POOL = ["kerberoast", "asrep", "genericall", "desc_password", "priv_group", "unconstrained", "dcsync", "nested_admins"]
WEAK_TIER = {"kerberoast": 0, "asrep": 0, "genericall": 0, "desc_password": 1, "priv_group": 1,
             "unconstrained": 2, "dcsync": 2, "nested_admins": 3}


def _round10(n):
    return max(10, int(round(n / 10.0)) * 10)


# --------------------------------------------------------------------------
# Generating a scenario
# --------------------------------------------------------------------------
def build_scenario(seed, difficulty, groups=None, users=None):
    """A full, concrete scenario from a seed and difficulty. Deterministic.

    Pass `users` (and their `groups`) to keep the same cast but re-draw the
    weaknesses - that's a reshuffle: a new puzzle on a lab that's already built,
    without re-creating everyone."""
    difficulty = valid_difficulty(difficulty)
    rnd = random.Random(f"{seed}:{difficulty}")
    conf = DIFFICULTY[difficulty]
    groups = list(groups) if groups else DEPARTMENTS[:5]

    # People: keep the existing cast on a reshuffle, else a random headcount spread
    # round-robin across the departments.
    if users:
        users = [{"sam": u["sam"], "name": u["name"], "given": u.get("given", ""),
                  "surname": u.get("surname", ""), "dept": u["dept"]} for u in users]
    else:
        users = _people(rnd, rnd.randint(24, 42), groups)
    people_sams = [u["sam"] for u in users]

    # "Count the crowd" targets one real department, so the answer varies per lab.
    crowd_dept = rnd.choice(groups)
    crowd_count = sum(1 for u in users if u["dept"] == crowd_dept)

    password = rnd.choice(SHARED)

    # Pick the weaknesses: kerberoast is always in (it anchors the crack mission and
    # the richest defensive chain); the rest are sampled from what this difficulty
    # unlocks, so the extra paths differ lab to lab.
    allowed = [w for w in POOL if WEAK_TIER[w] <= conf["tier"] and w != "kerberoast"]
    rnd.shuffle(allowed)
    chosen = ["kerberoast"] + allowed[: max(0, conf["weaknesses"] - 1)]
    # "Prove it" means signing in as an ordinary user, which needs the password they all
    # share. AS-REP roasting is how you earn it, so the two always come together.
    if "genericall" in chosen and "asrep" not in chosen:
        chosen[next(i for i, w in enumerate(chosen) if w not in ("kerberoast", "genericall"))] = "asrep"
    chosen = [w for w in POOL if w in chosen]   # back into a sensible playing order

    # Hand out distinct accounts.
    services = rnd.sample(SERVICES, k=min(len(SERVICES), sum(1 for w in chosen if w in ("kerberoast", "desc_password", "unconstrained"))))
    svc = iter(services)
    people_pool = people_sams[:]
    rnd.shuffle(people_pool)
    person = iter(people_pool)

    weaknesses = []
    kerb_account = None
    for w in chosen:
        if w == "kerberoast":
            sam, display, spn = next(svc)
            kerb_account = sam
            weaknesses.append({"type": "kerberoast", "account": sam, "display": display, "spn": spn,
                               "password": rnd.choice(CRACKABLE), "dept": rnd.choice(groups)})
        elif w == "desc_password":
            sam, display, _ = next(svc)
            weaknesses.append({"type": "desc_password", "account": sam, "display": display,
                               "password": rnd.choice(CRACKABLE), "dept": rnd.choice(groups)})
        elif w == "unconstrained":
            sam, display, spn = next(svc)
            weaknesses.append({"type": "unconstrained", "account": sam, "display": display,
                               "spn": spn, "dept": rnd.choice(groups)})
        elif w == "genericall":
            over = kerb_account or "svc-sql"
            weaknesses.append({"type": "genericall", "who": next(person), "over": over})
        elif w == "asrep":
            weaknesses.append({"type": "asrep", "who": next(person)})
        elif w == "priv_group":
            weaknesses.append({"type": "priv_group", "who": next(person), "group": rnd.choice(SENSITIVE_GROUPS)})
        elif w == "dcsync":
            weaknesses.append({"type": "dcsync", "who": next(person)})
        elif w == "nested_admins":
            weaknesses.append({"type": "nested_admins", "who": next(person), "group": rnd.choice(NESTED_GROUP_NAMES)})

    return {"v": VERSION, "seed": seed, "difficulty": difficulty, "password": password, "groups": groups,
            "users": users, "crowd": {"dept": crowd_dept, "count": crowd_count}, "weaknesses": weaknesses}


def _people(rnd, count, groups):
    """`count` named users, each in a department, with unique sams."""
    out, seen = [], set()
    pairs = [(f, s) for f in FIRST for s in LAST]
    rnd.shuffle(pairs)
    i = 0
    for f, s in pairs:
        if len(out) >= count:
            break
        sam = f"{f}.{s}".lower()
        if sam in seen:
            continue
        seen.add(sam)
        out.append({"sam": sam, "name": f"{f} {s}", "given": f, "surname": s, "dept": groups[i % len(groups)]})
        i += 1
    return out


def reshuffle(scenario, seed):
    """A fresh puzzle for a lab that's already built: the same people and departments,
    new weaknesses, targets, passwords and headcount question."""
    return build_scenario(seed, scenario.get("difficulty"), groups=scenario.get("groups"),
                          users=scenario.get("users"))


def legacy_scenario(count=25, password="Password123!", groups=None, vulns=True):
    """The fixed scenario the role planted before this feature, rebuilt from the old
    role vars, name for name: the check counts these people and "Count the crowd" asks
    about them, so this has to follow the role's own naming exactly.
    tests/test_ps_roles.py compares the two."""
    groups = groups if isinstance(groups, list) else DEPARTMENTS[:5]
    users = []
    for i in range(min(int(count), 676)):
        f, s = FIRST[i % 26], LAST[(7 * (i % 26) + i // 26) % 26]
        users.append({"sam": f"{f}.{s}".lower(), "name": f"{f} {s}", "given": f, "surname": s,
                      "dept": groups[i % len(groups)] if groups else ""})
    dept = "Finance" if "Finance" in groups else (groups or [""])[0]
    weaknesses = []
    if vulns and len(users) > 1:
        weaknesses = [
            {"type": "kerberoast", "account": "svc-sql", "display": "SQL service account",
             "spn": "MSSQLSvc/sql.{dns}:1433", "password": password, "dept": "IT"},
            {"type": "asrep", "who": users[0]["sam"]},
            {"type": "genericall", "who": users[1]["sam"], "over": "svc-sql"},
        ]
    return {"v": VERSION, "seed": 0, "difficulty": "easy", "password": password, "groups": groups,
            "users": users, "crowd": {"dept": dept, "count": sum(1 for u in users if u["dept"] == dept)},
            "weaknesses": weaknesses, "legacy": True}


# --------------------------------------------------------------------------
# Storing it. Ludus prints a machine's role vars in the build log, which anyone
# signed in can read, so the scenario is stored encoded: otherwise the log spells
# out every answer. This stops spoilers; it isn't meant as security.
# --------------------------------------------------------------------------
def pack(scenario):
    return base64.b64encode(json.dumps(scenario, separators=(",", ":")).encode()).decode()


def unpack(value):
    """The scenario from a role var, or None. v1.44.0 and .1 stored it as a plain dict."""
    if isinstance(value, str) and value:
        try:
            value = json.loads(base64.b64decode(value, validate=True))
        except ValueError:
            return None
    return value if isinstance(value, dict) and isinstance(value.get("weaknesses"), list) else None


# --------------------------------------------------------------------------
# Turning a scenario into missions
# --------------------------------------------------------------------------
# Per weakness: the attack mission(s) and the defensive mission(s) it unlocks.
# Hints run general -> specific; the difficulty keeps the first few. Briefs come in
# a full form (easy/medium) and a terse one (hard/expert).
def build_missions(scenario, can_look_inside=True, caldera=False, siem=None):
    diff = valid_difficulty(scenario.get("difficulty"))
    conf = DIFFICULTY[diff]
    terse = diff in ("hard", "expert")
    hint_n = conf["hints"]
    factor = conf["factor"]
    by_type = {w["type"]: w for w in scenario.get("weaknesses") or []}
    out = []

    def add(mid, track, title, base, full, brief_terse, hints, answers=None, live=None,
            placeholder="", learn="", **extra):
        out.append({"id": mid, "track": track, "title": title, "points": _round10(base * factor),
                    "brief": brief_terse if terse and brief_terse else full,
                    "hints": hints[:hint_n], "answers": answers, "live": live,
                    "placeholder": placeholder, "learn": learn, **extra})

    crowd = scenario.get("crowd") or {}
    if scenario.get("groups") and crowd.get("dept"):
        add("crowd", "Attack the domain", "Count the crowd", 50,
            f"Sign in as an ordinary user (Connect on any machine has the login) and ask the directory who works here. "
            f"How many people are in {crowd['dept']}?",
            f"How many user accounts are in the {crowd['dept']} department?",
            ["Any domain account can read almost the whole directory - that's normal, and it's why one login is enough to map a company.",
             f'On a domain-joined Windows box: net group "{crowd["dept"]}" /domain',
             "Count the members it lists, not the header lines."],
            [str(crowd["count"])], placeholder="A number", learn="ATT&CK T1087.002, Domain Account Discovery")

    if "kerberoast" in by_type:
        # A delegation account has a service name too. Any of them is a right answer, and
        # so is its password: those accounts were given the one everybody shares.
        others = [w for w in scenario["weaknesses"] if w.get("spn") and w["type"] != "kerberoast"]
        accounts = [by_type["kerberoast"]["account"]] + [w["account"] for w in others]
        passwords = [by_type["kerberoast"]["password"]] + ([scenario["password"]] if others else [])
        add("odd-one", "Attack the domain", "The odd one out", 100,
            ("Not every account is a person. Some run" if others else "One account isn't a person. It runs")
            + " a service and " + ("have" if others else "has") + " a service name (SPN) registered in the directory. "
            + ("Give the username of one." if others else "What's its username?"),
            "Name an account with a Service Principal Name registered.",
            ["Accounts that run services carry a Service Principal Name (SPN). Search the directory for any that do.",
             "On a domain-joined box: setspn -Q */*",
             "Ignore krbtgt and any computer accounts - you want the human-looking service user."],
            accounts, placeholder="Username",
            learn="An account with an SPN is the starting point for Kerberoasting")
        add("crack", "Attack the domain", "Crack the service account", 200,
            "Anyone in the domain can ask for a service ticket to an account like that, and part of it is encrypted with the account's password. "
            "Request one, crack it offline, and enter the password.",
            "Kerberoast a service account and crack its password offline. What is it?",
            ["The technique is Kerberoasting. Impacket's GetUserSPNs (Linux) or Rubeus (Windows) will fetch the ticket.",
             "Hashcat mode 13100 cracks an RC4 ticket; 19700 if it came back as AES-256.",
             "It's a common word, a capital, a few digits and a symbol - a small wordlist with a rule gets it fast."],
            passwords, placeholder="Password", learn="ATT&CK T1558.003, Kerberoasting")

    if "asrep" in by_type:
        add("asrep", "Attack the domain", "The forgotten setting", 150,
            "One person's account skips a step when it signs in, so an attacker can pull something crackable without knowing any password. Whose is it?",
            "One account has Kerberos pre-authentication disabled. Whose?",
            ["The missing step is Kerberos pre-authentication; the attack on accounts without it is AS-REP roasting.",
             "It's a checkbox on the account: 'Do not require Kerberos preauthentication'. Query the directory for accounts that have it set.",
             "Impacket's GetNPUsers lists them in one command."],
            [by_type["asrep"]["who"]], placeholder="Username", learn="ATT&CK T1558.004, AS-REP Roasting")

    if "genericall" in by_type:
        add("genericall", "Attack the domain", "Follow the permissions", 200,
            "Someone with an ordinary job has full control over a service account and probably has no idea. Who?",
            "Which ordinary user holds full control (GenericAll) over a service account?",
            ["It's a permission on the account object itself, not a group membership or a file.",
             "BloodHound draws these as inbound control. By hand it's the Security tab in AD Users & Computers with Advanced Features on.",
             "You're looking for a normal person with GenericAll over the service account."],
            [by_type["genericall"]["who"]], placeholder="Username", learn="Full control over an object is called GenericAll")
        if can_look_inside and "asrep" in by_type:   # there has to be a way to earn the login
            add("own-it", "Attack the domain", "Prove it", 250,
                "Use that control: sign in as that person, set the service account's description to OWNED, then press Check and "
                "BASTION will look on the domain controller.",
                "Abuse the control to write OWNED into the service account's description, then press Check.",
                ["Everyone here was handed the same starting password. Crack it for one person (the forgotten setting) and it works for the rest.",
                 "Set-ADUser -Identity <svc> -Description OWNED, or the Attribute Editor in AD Users & Computers.",
                 "Change the account the permission is over, not your own."],
                live="owned", owned_target=by_type["genericall"]["over"],
                learn="ATT&CK T1098, Account Manipulation")

    if "desc_password" in by_type:
        add("descpw", "Attack the domain", "Hiding in plain sight", 150,
            "An administrator left a password where anyone in the domain can read it: in an account's description field. Which account?",
            "One account has a password sitting in its description. Which account?",
            ["Every domain user can read the description field on every account.",
             "Pull every account's description and skim for one that looks like a password.",
             "Get-ADUser -Filter * -Properties Description | Where Description"],
            [by_type["desc_password"]["account"]], placeholder="Username",
            learn="Credentials in AD fields: ATT&CK T1552, Unsecured Credentials")

    if "priv_group" in by_type:
        g = by_type["priv_group"]["group"]
        add("privgroup", "Attack the domain", "Keys to the kingdom", 150,
            f"An ordinary user has been dropped into {g}, a group far more powerful than their job needs. Who is it?",
            f"Which ordinary user is a member of {g}?",
            [f"{g} can be abused to take over the domain - its members are as good as admins.",
             f'Get-ADGroupMember "{g}" lists them.',
             "You want the human account that doesn't belong there, not the built-in ones."],
            [by_type["priv_group"]["who"]], placeholder="Username", learn="ATT&CK T1078, Valid Accounts")

    if "unconstrained" in by_type:
        add("unconstrained", "Attack the domain", "Trusted too far", 200,
            "One account is trusted for delegation, so if you can land on it you can impersonate anyone who authenticates to it - including admins. Which account?",
            "Which account is configured for unconstrained delegation?",
            ["Unconstrained delegation lets a host cache other users' tickets - a classic path to Domain Admin.",
             "Query for the TRUSTED_FOR_DELEGATION flag: Get-ADUser -Filter {TrustedForDelegation -eq $true}.",
             "BloodHound flags these directly."],
            [by_type["unconstrained"]["account"]], placeholder="Username",
            learn="ATT&CK T1558 / delegation abuse")

    if "dcsync" in by_type:
        add("dcsync", "Attack the domain", "Replication rights", 300,
            "One ordinary user has been granted directory replication rights, which is enough to pull every password hash in the domain, krbtgt included. Who?",
            "Which non-admin can replicate directory changes (DCSync)? Give the user.",
            ["The rights are Replicating Directory Changes and Replicating Directory Changes All, on the domain head.",
             "BloodHound calls this DCSync. By hand, inspect the domain object's ACL for GetChanges/GetChangesAll.",
             "secretsdump.py with -just-dc proves it once you've found who holds it."],
            [by_type["dcsync"]["who"]], placeholder="Username", learn="ATT&CK T1003.006, DCSync")

    if "nested_admins" in by_type:
        g = by_type["nested_admins"]["group"]
        add("nested", "Attack the domain", "The hidden path", 250,
            "No ordinary user is directly in Domain Admins - but one reaches it through a group of groups. Trace the nesting and name the user.",
            "One user is an indirect member of Domain Admins through nested groups. Who?",
            ["Admin rights are often inherited through nested groups, not granted directly - which is exactly what hides them.",
             'Get-ADGroupMember "Domain Admins" -Recursive expands every nested group.',
             f"Look for a human account that only reaches Domain Admins via {g}."],
            [by_type["nested_admins"]["who"]], placeholder="Username", learn="ATT&CK T1078.002, nested group membership")

    # --- Defend it: each defensive mission pairs with an offence that's present ---
    if "kerberoast" in by_type:
        where = f" Then find your own attack in {siem}." if siem else ""
        add("ticket-trail", "Defend it", "The ticket trail", 100,
            "The domain controller logs an event every time it hands out a service ticket, so Kerberoasting leaves a trail. "
            f"Which event ID do you search for?{where}",
            f"Which Windows event ID records a Kerberos service-ticket request?{where}",
            ["Look in the domain controller's Security log, not the machine you attacked from.",
             "It's titled 'A Kerberos service ticket was requested'."],
            ["4769"], placeholder="Event ID", learn="Event 4769")
        add("giveaway", "Defend it", "The giveaway", 100,
            "Those events are constant, so you filter for the suspicious ones. One field shows a ticket used old RC4 encryption, "
            "which attackers request because it cracks fastest. What value does that field hold?",
            "In event 4769, which Ticket Encryption Type value flags the weak RC4 tickets attackers want?",
            ["The field is Ticket Encryption Type.",
             "AES-256 is 0x12, AES-128 is 0x11 - RC4 is the one that isn't AES."],
            ["0x17", "23", "17"], placeholder="0x..", learn="Ticket Encryption Type 0x17 in event 4769")

    if "asrep" in by_type:
        add("no-password", "Defend it", "No password needed", 100,
            "AS-REP roasting trips a different event: the one written when an account first authenticates to Kerberos with a "
            "pre-authentication type of 0. Which event ID?",
            "Which event ID records a Kerberos TGT request (the one AS-REP roasting shows up in)?",
            ["It's the step before a service ticket: 'A Kerberos authentication ticket (TGT) was requested'."],
            ["4768"], placeholder="Event ID", learn="Event 4768 with Pre-Authentication Type 0")

    if "genericall" in by_type or "dcsync" in by_type:
        add("reset", "Defend it", "Caught in the act", 150,
            "With control over an account, an attacker could simply reset its password. Which event ID records one account "
            "resetting another account's password?",
            "Which event ID records one account resetting another's password?",
            ["It isn't 4723 - that's someone changing their own password.",
             "'An attempt was made to reset an account's password.'"],
            ["4724"], placeholder="Event ID", learn="Event 4724")

    # --- Harden it: close each weakness you found; BASTION re-checks the domain.
    # Only when we can look inside (needs live monitoring), same as "Prove it".
    if can_look_inside:
        for t, (title, full, short, hints, learn) in HARDEN.items():
            if t in by_type:
                add("fix-" + t, "Harden it", title, 120, full, short, hints, live="fixed:" + t, learn=learn)

    # --- Emulate an attacker (needs CALDERA) ---
    if caldera:
        add("operation", "Emulate an attacker", "Run an attack", 100,
            "Start an operation in CALDERA and let it finish, then press Check. The login is under Security tools on the lab's page.",
            "Run a CALDERA operation to completion, then press Check.",
            ["In CALDERA: Operations, create one, pick an adversary and your agents' group.",
             "No agents? Run the lab check - it says which machines haven't called in."],
            live="operation", learn="The Red page shows what each operation did")
        add("name-it", "Emulate an attacker", "Name that technique", 200,
            "Now catch it from the other side: find the operation in your logs and give one ATT&CK technique ID it used, like T1059.",
            "Give one ATT&CK technique ID your finished CALDERA operation used.",
            ["Start from when the operation ran and look for odd commands on the machines it touched.",
             "The Red page has the full answer key - try the logs first."],
            live="technique", placeholder="T....", learn="attack.mitre.org explains every technique")

    return out


# --------------------------------------------------------------------------
# Small helpers the role and the probe share
# --------------------------------------------------------------------------
# For each weakness, how to close it (the "Harden it" missions). Solved when the lab
# check can no longer find it.
HARDEN = {
    "kerberoast": ("Close the Kerberoasting hole",
        "Take the exposure off that service account: give it a long random (or group-managed) password, or remove the SPN if nothing needs it. Then press Check.",
        "Remove the kerberoastable exposure (strong/gMSA password, or drop the SPN), then Check.",
        ["A gMSA, or a 25+ character random password, makes the ticket uncrackable.",
         "Nothing using the account? setspn -D <spn> <account> removes the service name."], "Kerberoasting mitigation"),
    "asrep": ("Turn pre-authentication back on",
        "Re-enable Kerberos pre-authentication on that account so it can't be AS-REP roasted, then press Check.",
        "Re-enable Kerberos pre-authentication on that account, then Check.",
        ["It's the same checkbox, cleared: 'Do not require Kerberos preauthentication'.",
         "Set-ADAccountControl -Identity <user> -DoesNotRequirePreAuth $false"], "AS-REP roasting mitigation"),
    "genericall": ("Take back the permission",
        "Remove the full-control (GenericAll) right that ordinary user has over the service account, then press Check.",
        "Remove the GenericAll right from that user, then Check.",
        ["It's on the Security tab of the account object (Advanced Features on).",
         "Or dsacls, or Set-Acl after removing the matching access rule."], "Least privilege on AD objects"),
    "desc_password": ("Clear the leaked password",
        "Empty that account's description so the password isn't sitting in the clear, then press Check. (Rotate it for real, too.)",
        "Clear the description that holds a password, then Check.",
        ["Set-ADUser -Identity <user> -Clear Description"], "Keep secrets out of AD attributes"),
    "priv_group": ("Get them out of the group",
        "Remove that ordinary user from the privileged group they don't need, then press Check.",
        "Remove the user from the sensitive group, then Check.",
        ["Remove-ADGroupMember -Identity <group> -Members <user>"], "Tiering and group hygiene"),
    "unconstrained": ("Switch delegation off",
        "Clear 'trusted for delegation' on that account, then press Check. Normal accounts never need it.",
        "Turn off unconstrained delegation on that account, then Check.",
        ["Set-ADAccountControl -Identity <user> -TrustedForDelegation $false"], "Delegation hardening"),
    "dcsync": ("Revoke the replication rights",
        "Remove that user's directory-replication (DCSync) rights on the domain, then press Check.",
        "Revoke the DCSync (replication) rights from that user, then Check.",
        ["Remove their GetChanges / GetChangesAll ACEs from the domain head's ACL."], "DCSync mitigation"),
    "nested_admins": ("Break the hidden path",
        "Remove the nested group from Domain Admins (or the user from that group) so the hidden path to admin is gone, then press Check.",
        "Break the nested path to Domain Admins, then Check.",
        ["Remove-ADGroupMember -Identity 'Domain Admins' -Members <group>"], "Audit nested privileged groups"),
}

# The debrief: the whole attack path a lab contains, for the review page. Describes the
# kind of weakness, what it leaves in the logs, and how it's fixed - never the account or
# the answer, so it's safe to show any time.
DEBRIEF = {
    "kerberoast": ("Kerberoasting", "A service account's password was crackable from any domain login.",
        "Event 4769 (a service ticket requested), especially with RC4 (0x17) encryption.", "Use a gMSA or a long random password; alert on RC4 4769s.", "T1558.003"),
    "asrep": ("AS-REP roasting", "An account had Kerberos pre-authentication disabled, so a crackable hash was free to grab.",
        "Event 4768 with pre-authentication type 0.", "Re-enable pre-authentication; alert on type-0 4768s.", "T1558.004"),
    "genericall": ("Abusing an ACL", "An ordinary user had full control (GenericAll) over another account.",
        "Event 4738/5136 (account or directory-object change) and 4724 if a password was reset.", "Remove the right; review who has control over privileged objects.", "T1098"),
    "desc_password": ("Credentials in the directory", "A password was left in an account's description, readable by anyone.",
        "Little or nothing - reading an attribute is normal LDAP traffic.", "Keep secrets out of AD fields; rotate anything exposed.", "T1552"),
    "priv_group": ("A user in a privileged group", "An ordinary account was a member of a group as powerful as admin.",
        "Event 4728/4732 when the member was added.", "Remove them; tier your admin groups.", "T1078"),
    "unconstrained": ("Delegation abuse", "An account was trusted for delegation, a path to impersonating admins.",
        "Event 4738 when the flag was set; unusual TGS requests at exploit time.", "Turn delegation off; use constrained/RBCD only where needed.", "T1558"),
    "dcsync": ("DCSync", "A non-admin could replicate the directory and pull every password hash.",
        "Event 4662 with the replication GUIDs on the domain object.", "Revoke the rights; alert on 4662 for GetChanges.", "T1003.006"),
    "nested_admins": ("Nested admin path", "A user reached Domain Admins through a chain of nested groups.",
        "Event 4728/4732 on the nesting; hard to spot once in place.", "Audit nested membership of privileged groups regularly.", "T1078.002"),
}


def debrief(scenario):
    """The attack path for the review page: each weakness, how it's spotted, how it's
    fixed. Safe to show any time - it names techniques, not accounts or answers."""
    steps = []
    for w in scenario.get("weaknesses") or []:
        d = DEBRIEF.get(w["type"])
        if d:
            steps.append({"title": d[0], "what": d[1], "detect": d[2], "fix": d[3], "attack": d[4]})
    return steps


def weakness_labels(scenario):
    """Human names for the planted weaknesses, by type - for the lab check. These
    name the *kind* of weakness, never the account or answer, so nothing is spoiled."""
    names = {"kerberoast": "a kerberoastable service account", "asrep": "an account without pre-authentication",
             "genericall": "an over-permissive ACL", "desc_password": "a password left in a description",
             "priv_group": "a user in a sensitive group", "unconstrained": "an account trusted for delegation",
             "dcsync": "a user with replication (DCSync) rights", "nested_admins": "a hidden path to Domain Admins"}
    return [(w["type"], names.get(w["type"], w["type"])) for w in scenario.get("weaknesses") or []]


def account_name(text):
    """A forgiving match for how people type an account: strip DOMAIN\\ and @domain."""
    text = str(text or "").strip()
    if "\\" in text:
        text = text.rsplit("\\", 1)[1]
    if re.fullmatch(r"[\w.-]+@[\w-]+(\.[\w-]+)+", text):
        text = text.split("@", 1)[0]
    return re.sub(r"\s+", " ", text).lower()
