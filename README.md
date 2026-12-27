# Ludus homelab launcher

Pick a lab in your browser, choose OS versions, tick the SIEM and DFIR tooling
you want, and click **Build lab**. Ludus then builds the whole thing on your
Proxmox node: VMs, VLANs, firewall rules, the Active Directory domain and every
agent.

**Lab builder** (the web GUI) runs on the node at `https://<node-ip>:8443`:

- **Build a lab:** pick a lab, change its settings and OS versions, add tooling. A live
  *range map* shows each VLAN as a colour-coded cable with its VMs, the RAM it
  needs against what's free, and which templates still need building.
- **Your labs:** status, VMs and IPs, tool logins, power, snapshots and roll back,
  testing mode, rebuild, RDP files, the live build log, delete.
- **Templates:** what's built, build what isn't, add other OS versions ahead of time.
- **Connect:** download your WireGuard config and see the default logins.

Prefer a terminal? `lab` on the node does the same things as a menu, and both build
exactly the same labs.

## What's in the catalogue

| Lab | What you get | You can change | RAM (standard / lean) |
|---|---|---|---|
| **Single VM sandbox** | One machine to tinker with, behind the router so it has internet. No domain, no extra network | **Any Windows or Linux OS**, hostname, RAM, CPUs, and apps to pre-install | ~4 GB + what you give it |
| **Basic Active Directory** | A DC, Windows workstation(s), Kali on its own VLAN | Domain name, DC / workstation / member server **versions**, 1-4 workstations, add a member server, drop Kali, install Office | ~18 GB / ~13 GB |
| **Custom (build your own)** | Whatever you compose: 0-2 domain controllers, 0-5 workstations, 0-3 member servers, 0-3 Linux boxes and Kali — with or without a domain | **Number of each** machine, run a domain or not, per-type **versions**, Office, drop Kali. Stack any add-on on top | depends what you pick |
| **GOAD** (Game of Active Directory) | The official Ludus GOAD blueprint: 3 domains across 2 forests, 5 Windows servers, Kali | Drop Kali, RAM profile (Windows versions stay on the tested Server 2022 build) | ~46 GB / ~26 GB |
| **Linux networking** | Web, app, database and jump servers across DMZ, internal and management VLANs, with the Ludus router as the firewall | **Distro and version**, 1-3 web and app servers, drop DB or jump box, segmented or open firewall, RAM per server | ~10 GB |
| **Detection lab** | A domain, Windows endpoint(s) and a MITRE CALDERA server, for purple-teaming: generate ATT&CK-mapped activity and hunt it in your SIEM | **Emulation engine** (Atomic Red Team, CALDERA, or both), domain name, DC / endpoint **versions**, 1-3 endpoints | ~20 GB (both) / ~16 GB (atomic only) |
| **SOC lab** | A Velociraptor + Elastic SOC server, a Windows IIS box staging the agent installers, and clean endpoints — the servers come up with no agents pushed, so you practise deployment yourself | **Engine** (Elastic, Velociraptor, or both), 1-3 endpoints, endpoint **version** | ~20 GB / ~24 GB (2 endpoints) |

Every lab can also get any mix of the **security tooling add-ons** below. The
detection lab in particular is meant to be paired with a SIEM add-on (Wazuh or
Elastic) so there's somewhere to collect and hunt the activity it generates — see
[Adversary emulation](#adversary-emulation-the-detection-lab).

**Building your own.** The **Custom** lab is the modular one: set how many domain
controllers, workstations, member servers and Linux boxes you want (0 is allowed,
so "just a DC" or "just a workstation" are a couple of clicks), choose whether
they form a domain, and stack add-ons on top. On any domain field, the dice/↻
button next to *Domain name* rolls a fresh themed name.

**About domain users.** Ludus itself only creates a *Domain Admin* — a bare,
empty domain with nothing to hunt, enumerate or escalate from. So every lab with
a domain is **automatically populated** with a realistic Active Directory: ~25
named users spread across department OUs (IT, HR, Finance, Sales, Operations) and
groups, plus a few deliberate, classic misconfigurations to practise on — a
kerberoastable service account (`svc-sql`), an AS-REP-roastable user, and an
over-permissive ACL (a normal user granted `GenericAll` over the service account).
No toggle, no checkbox — it just happens. Everyone gets the password
`Password123!`. To turn the misconfigurations off (or change the count), set
`ad_users_vulns: false` / `ad_users_count` in the `homelab_ad_users` role vars.

RAM figures include the small router VM Ludus adds to every lab. Labs you aren't
using can be powered off from *Manage my labs* and they stop using RAM.

Any other blueprint you add to Ludus later shows up in the GUI and the menu too,
with the general options (add-ons, RAM profile, timezone).

## Services

Alongside the cyber-range labs, the builder has a **Services** group: single,
ready-to-use servers for yourself and your household. They're built the same way
(one Debian VM behind the router) and appear in *Your labs* once they're up, so
everything on the node stays in one pane of glass.

| Service | What you get | You can change |
|---|---|---|
| **Minecraft server** | A Minecraft Java server (Paper or Vanilla) on Debian, run under systemd | Server type, version (or "latest"), RAM, CPUs, max players, difficulty, game mode, description, whitelist |
| **Jellyfin media server** | The Jellyfin media server; you finish setup in a browser at `http://<ip>:8096` | Hostname, RAM, CPUs, media folder |
| **Samba file share** | One password-protected SMB share on your LAN | Share name, folder, username, password, RAM, CPUs |

These are LAN/VPN services by default. To reach one from outside your network,
forward its port on your router to the VM's IP (Minecraft `25565/tcp`, Jellyfin
`8096/tcp`). Each service's page shows exactly how to connect once it's deployed.

## Sharing it with others

You sign in with your **Proxmox account** (root, or a Ludus admin user) — that's
the admin, and it can do everything.

To let family or friends use the builder without handing out your Proxmox
password, open the **People** page and create a login for them. Those logins can
build and manage labs and services, but can't manage other people, update the
install, or reset the node — the destructive controls stay with you. Passwords
are stored hashed (PBKDF2-SHA256) in the node's data directory; nothing leaves
your network. First time you sign in, a short welcome page sums up what's
connected and points you at your first lab, service, or shared login.

## On your phone

The GUI is responsive and installs to a phone home screen. The quickest way onto
it is the **QR code on the Connect page** — scan it from your desktop with your
phone's camera and it opens straight to BASTION. Then use **Add to Home Screen**
(a button on that same panel, or Safari's Share menu on iOS): it gets its own icon
and opens full-screen like an app, so you can power labs on and off, watch a build,
or check the node from the sofa. Tick **Keep me signed in** at the sign-in screen
and the session sticks around (it even survives a server restart or update).

On a phone it behaves like a native app: a **bottom tab bar** (Labs, Missions,
Build, Connect, and More) within thumb reach, the machine and template tables
reflow into **cards** instead of scrolling sideways, **pull down to refresh** a
list, and key actions give a light **haptic** tap. A **service worker** caches the
app shell once the certificate is trusted, so it loads instantly and rides out a
flaky signal; tapping a [phone alert](#phone-alerts) opens straight to the lab it's
about.

The labs list carries a one-tap **power toggle** on each lab (is it on? turn it
off — without opening it) and a **"what needs attention"** strip at the top
(failed builds, labs left powered on, an available update). Missions become a
**swipeable deck** — one at a time per track, with position dots.

To stop the certificate warning on every visit, install the node's certificate
once from **Connect -> Trust this site on your devices** (see [Trusting the site
on your devices](#trusting-the-site-on-your-devices)).

To reach it from *outside* your network — on cellular, away from home — you need
a way into your LAN: a VPN (WireGuard or Tailscale are the usual homelab picks)
or a port-forward. On your home Wi-Fi it just works at the node's address.

## OS versions

You pick the version wherever it makes sense.

| | Choices |
|---|---|
| Windows Server (DCs, member servers) | 2022, 2025, 2019, 2016, 2012 R2 |
| Windows client (workstations, sandbox) | 11 22H2, 11 23H2, 11 24H2, 11 25H2, 10 22H2 |
| Linux servers | Debian 13, 12, 11 · Ubuntu 24.04, 22.04, 20.04 · Rocky Linux 9, 8 |
| Linux desktops (sandbox) | Ubuntu 24.04 desktop, Kali, REMnux |
| DFIR workstation | any of the Windows client or server versions |

Server 2022, Windows 11 22H2, Debian 12/13 and Kali are built by `setup.sh`.
Pick anything else and the lab builder offers to download its definition from the
Bad Sector Labs source and build it. That happens once per version (Windows takes an hour
or more), and after that it's instant for every lab. A Server 2025 DC
automatically gets the 2016 domain functional level it requires.

Older Windows (7, 8.1, XP) and other distros (Mint, Arch, Fedora) aren't in the
Bad Sector Labs library, so they need your own ISO and a custom template
definition — ask and I'll wire up a specific one you want.

## The sandbox and the app installer

The **Single VM sandbox** is the quickest way to get one box up: pick any OS
above, give it a hostname, RAM and CPUs, tick any apps, and build. No domain,
no network to think about — just a machine, ready in minutes.

The **app installer** pre-installs software during the build, before you ever
log in. It's a tick-list grouped by category (browsers, dev tools, security,
media, and so on), and it filters to whatever the chosen OS can take. On
Windows it uses Chocolatey (so almost anything is available); on Linux it only
offers packages that install cleanly from the distro's own repos. It's wired
into the sandbox, and the same mechanism is there for any lab.

Every build screen also shows an **estimated build time** before you commit,
worked out from which templates still need building, the number and type of
VMs, and any tooling.

## Security tooling add-ons

Pick any combination when you launch a lab. Tool servers go on their own VLAN
(normally `10.x.50.0/24`), agents go on every Windows and Linux VM in the lab
(never on Kali), and the lab's firewall is opened just enough for agents to
reach the tools.

| Add-on | Adds | Agents / clients go on | Login |
|---|---|---|---|
| **Elastic Security** (ELK) | Debian VM, 8 GB: Elasticsearch, Kibana, Fleet, Elastic Defend | Windows, Debian, Ubuntu, Rocky | Kibana `https://10.x.50.10:5601`, `elastic` / `elasticpassword` |
| **Wazuh** | Ubuntu 22.04 VM, 8 GB: Wazuh 4.12 all-in-one with SOCFortress rules | Windows, Debian, Ubuntu, Rocky | `https://10.x.50.11`, `admin` / `Wazuh-Admin-1` |
| **Velociraptor** | Debian VM, 4 GB; the community **Artifact Exchange** is imported on deploy | Windows, Debian, Ubuntu (no Rocky client exists) | `https://10.x.50.12:8889`, `admin` / `password` |
| **Sysmon logging** | nothing extra | Windows | Rich Windows logging, fed into whichever SIEM you add (see below) |
| **Lab dashboard (on endpoints)** | nothing extra | Windows (DC included) | A "Lab Dashboard" desktop shortcut + local landing page listing this range's tool URLs (CALDERA, Velociraptor, Arkime, Wazuh, GHOSTS …) and logins, so a fresh lab is navigable from inside a VM. Addresses are resolved on-box from the VM's own subnet |
| **DFIR workstation** | Windows VM, 6 GB, your choice of version | - | RDP `10.x.50.20`, `localuser` / `password`; tools in `C:\Tools` |
| **GHOSTS user activity** | Ubuntu 24.04 VM, 6 GB: GHOSTS server + Grafana | Windows endpoints (never the DC) | GHOSTS UI `http://10.x.50.13:8080`; Grafana `http://10.x.50.13:3000`, `admin` / `admin` |

(Realistic AD users, department OUs/groups and the planted weaknesses are **not**
add-ons — they're created automatically on every lab that has a domain. Two more
things are always-on rather than selectable. A **branded range wallpaper**: a
per-range, domain-branded enterprise/cyber desktop, forced on every Windows box so
each range looks distinct, locked by policy and re-asserted at logon so it overrides
Ludus's default BGInfo wallpaper; colours and strapline are editable in
`homelab_wallpaper`. And **realistic endpoint software**: common end-user apps
(Chrome, Firefox, 7-Zip, Notepad++, VLC, PuTTY, Adobe Reader) installed via
Chocolatey on every Windows workstation, so machines look like real user
workstations — realistic process telemetry to hunt and real apps for GHOSTS to
drive. It's never put on the DC, since Chocolatey can leave a pending reboot and a
DC promotion is the one place that bites; the package list, including pinning an
older/vulnerable version with `{name: firefox, version: "115.0"}`, is editable in
`homelab_choco_software`'s defaults. See *About domain users* above.)

**GHOSTS** is the remaining **realism** add-on. It drives simulated user behaviour
(browsing, documents, email, command-line activity) on each Windows workstation
from a Linux controller, so a SIEM has lifelike noise to hunt in; it is heavy
(~12 GB of Docker images and a bundled LLM), so budget the RAM. GHOSTS is only
offered on labs that have a Windows endpoint. The builder greys out any add-on when
the lab can't take it and says why.

**Velociraptor community artifacts.** Wherever a Velociraptor server is built —
the Velociraptor add-on above, or the SOC lab — the deploy also imports the
[Velociraptor Artifact Exchange](https://docs.velociraptor.app/exchange/), the
community's shared library of hunt and collection artifacts (persistence sweeps,
LOLBAS, browser and registry forensics, and much more), plus — where the server
version has them — the **curated Sigma** rules (compiled to VQL) and the
**DetectRaptor** detection pack, which turn Velociraptor into a detection engine,
not just a collection tool. They land in the server's own library, so they're
ready to pick from the GUI's *Hunt* and *Collect* screens — a much richer kit for
responding to what CALDERA throws at your endpoints than the built-ins alone. This
runs the server's own `Server.Import.ArtifactExchange`, `Server.Import.CuratedSigma`
and `Server.Import.DetectRaptor` artifacts, needs internet at deploy, and is
best-effort: if it can't reach them, the server still comes up with its built-in
artifacts. These are community-contributed and used at your own risk,
which is exactly what a throwaway isolated range is for. To skip the import,
set the role variable `velociraptor_import_exchange: false`.

**What's on the DFIR workstation:** Eric Zimmerman's full toolset via his
official `Get-ZimmermanTools` script (Timeline Explorer, Registry Explorer,
MFTECmd, EvtxECmd, PECmd and the rest) plus the .NET 9 runtime they need. It
also has Hayabusa, Chainsaw with Sigma rules, CyberChef, Volatility 3,
Sysinternals Suite, Wireshark, HxD, DB Browser for SQLite, 7-Zip and Notepad++.
Hayabusa, Chainsaw and CyberChef are fetched from their latest GitHub release
when the VM is built. `C:\Tools\README.txt` lists what installed. One tool
failing to download is reported but never breaks the lab.

KAPE and FTK Imager aren't included because their downloads need a
registration form. Grab them by hand once the workstation is up.

**Sysmon logging** is a toggle you can turn on or off per lab, and it routes
to whichever SIEM you picked:

- **With Elastic**, the Elastic agent installs and collects Sysmon itself on
  each Windows endpoint, so the events land in Kibana with no extra wiring.
- **With Wazuh**, every Windows endpoint gets the sysmon-modular config and the
  Wazuh agent forwards the Sysmon channel to the dashboard.
- **With both**, Elastic handles the Sysmon install (no double-install) and
  Wazuh also reads it.
- **With no SIEM**, the builder warns you: Sysmon still runs, but its events
  just sit in each machine's Windows event log with nothing collecting them.

So "enable/disable Sysmon" is simply ticking or un-ticking the add-on, and it
always feeds the SIEM you chose.

The exact login for each tool in a lab, with the real IP filled in, is on the lab's
page under **Your labs** (or *Manage my labs → Show security tool logins* in `lab`).

**Sizing on 64 GB**, examples:

| Combination | Standard | Lean |
|---|---|---|
| AD lab + Elastic | ~26 GB | ~19 GB |
| AD lab + Elastic + Velociraptor + Sysmon + DFIR workstation | ~36 GB | ~25 GB |
| AD lab + all five add-ons | ~44 GB | ~31 GB |
| GOAD + Elastic + Sysmon | ~54 GB | ~32 GB |
| Linux lab + Wazuh + Velociraptor | ~22 GB | ~18 GB |

To change the tool lists, edit `source/ansible/roles/homelab_dfir_tools/defaults/main.yml`
(Chocolatey packages, GitHub tools, pip packages) and re-run `./setup.sh`.

## 1. Before you start

- Proxmox VE 8 or 9 on the node, connected by **Ethernet** (Ludus doesn't support WiFi).
- At least 200 GB free on fast storage for templates, plus about 50 GB per lab.
- **Don't install Docker on the node itself** - it breaks Ludus networking.

## 2. Install Ludus on the node (about 15 minutes)

SSH to the node as root and run the official installer:

```bash
curl --proto '=https' --tlsv1.2 -sSf https://ludus.cloud/install | bash
```

Say **yes** when it offers to install the server. On an existing Proxmox node it
doesn't need a reboot. When it asks:

- **What pool will store VMs?** your VM storage: `local-lvm`, `local-zfs`, or `local` if that's the only one listed
- **What pool will store ISO files?** `local`
- **Format** keep the suggested one (`qcow2` for `local`, `raw` for LVM-thin or ZFS)
- **Public IP of this host** use the node's **LAN IP**. This is the WireGuard endpoint your laptop will connect to.
- **License key** leave as `community`
- **Node name** keep your existing node name; don't change it to `ludus`
- **Initial admin** your name, email, a short user ID (e.g. `JL`) and a password

Then wait for it to finish:

```bash
ludus-install-status
```

It's done when it says *Ludus install completed successfully* and prints your
admin credentials. If it instead says *sdn zone 'ludus' does not exist*, see
**Troubleshooting** below.

## 3. Copy this folder to the node and run setup

From your computer:

```bash
scp ludus-homelab.tar.gz root@<proxmox-ip>:
ssh root@<proxmox-ip>
tar xzf ludus-homelab.tar.gz
cd ludus-homelab
./setup.sh
```

`setup.sh` does the following:

1. Creates an API key for your Ludus admin and saves it to `/root/.config/ludus-lab/env` (root-only)
2. Installs the terminal menu as `/usr/local/bin/lab`
3. Registers the catalogue with Ludus as the `homelab` source (the labs, the Minecraft / Jellyfin / Samba services) along with all the add-on and service roles
4. Installs the add-on roles. Elastic and Wazuh come from Ansible Galaxy. The two Velociraptor roles are downloaded from GitHub at a pinned commit and cached in `/opt/ludus-homelab/vendor`.
5. Installs the official GOAD blueprint from the Bad Sector Labs source
6. Sets up the web GUI as the `ludus-lab-web` service (details under **About the web GUI**)
7. Offers to start building the five base VM templates: Debian 12 and 13, Kali, Server 2022 and Windows 11

It finishes by printing the GUI's address and who to sign in as.

**The template builds are the long part**: a few hours, once. Ludus downloads
each ISO and installs the OS from scratch, and every lab reuses the result. You
can follow progress on the GUI's **Templates** page, or with `ludus templates logs -f`.

Re-running `setup.sh` is safe; do it after editing the catalogue.

## 4. Build a lab

Open `https://<node-ip>:8443` in your browser — or, on the same network, the
friendlier `https://bastion.local:8443` (the node advertises that name over mDNS,
no DNS server or client setup needed; most Android browsers are the exception and
still want the IP). The name is in the certificate too. Your browser shows a
certificate warning the first time (the GUI signs its own certificate); accept it
once, like you do for Proxmox - or remove it for good by installing the node's
certificate, see [Trusting the site on your devices](#trusting-the-site-on-your-devices).
Sign in with your Ludus admin's Proxmox username and password (`setup.sh` prints
the name), or with `root`.

> The `bastion.local` name is set by `MDNS_NAME` near the top of `setup.sh` —
> change it there if you'd like a different one, then re-run setup.

1. Pick a lab.
2. Change its settings and OS versions. (Labs with a domain controller come
   pre-filled with a random cyber/techy domain name like `blackice.corp` — keep
   it or type your own.)
3. Tick any security tooling.
4. Choose Standard or Lean RAM and a short lab ID.

The range map updates as you go. If a template isn't built yet, the map says so
and offers a **Download and build** button. On the **Templates** page a build in
progress shows a live progress bar with an elapsed-time estimate. Once everything
is ready, click **Build lab**. You land on the lab's page, which follows the build
log live.

The Basic AD and Linux labs take roughly 20-40 minutes. GOAD and labs with
several add-ons can take a few hours.

In a terminal, `lab` → **Launch a new lab** asks the same questions.

Each lab gets its own network, `10.<range number>.0.0/16`, and its own VLANs,
so labs never clash with each other or with your home network.

## 5. Connect to your labs

In the GUI, open **Connect** and click **Download WireGuard config**. Import the
file into the [WireGuard app](https://www.wireguard.com/install/) and connect.
(In `lab`, *How to connect* saves it to `/root/ludus-wireguard.conf` instead.) You
can then reach lab VMs directly:

- Windows: RDP to the VM's IP (the lab's page has an **RDP files** button with ready-made `.rdp` files)
- Linux: `ssh debian@<ip>`
- Kali desktop in a browser: `https://<kali-ip>:8444`

Default lab logins:

| Machine | Username | Password |
|---|---|---|
| Windows local admin | `localuser` | `password` |
| Domain admin | `<DOMAIN>\domainadmin` | `password` |
| Domain user | `<DOMAIN>\domainuser` | `password` |
| Debian | `debian` | `debian` |
| Kali | `kali` | `kali` (browser desktop: `password`) |
| Kibana | `elastic` | `elasticpassword` |
| Wazuh dashboard | `admin` | `Wazuh-Admin-1` |
| Velociraptor | `admin` | `password` |

These are deliberately weak. Keep the labs on their isolated networks and don't
forward ports to them from the internet.

## Day-to-day

From a lab's page under **Your labs** (or *Manage my labs* in `lab`) you can:

- Power a lab on or off
- Snapshot everything and roll back
- Switch **testing mode** on. Ludus snapshots the VMs and cuts the Windows machines off from the internet, and switching it off rolls them back.
- Re-run the build or delete the lab

Everything the GUI and `lab` do is an ordinary `ludus` command underneath, so you
can always drop to the CLI (`ludus --help`). The configs they generate are kept in
`/var/lib/ludus-lab/configs/<lab-id>.yml`.

### Lab check

When a build finishes, BASTION waits a minute, then tests the lab and puts the result
at the top of its page: every machine is up and in the domain, the domain has its people
and planted weaknesses, each agent is running, each tool answers, and data is really
arriving in Elastic, Wazuh and CALDERA. Anything broken comes with what to do about it.
If something fails it looks twice more, a few minutes apart, because big tools start
slowly. **Check again** reruns it any time. A test that couldn't be done says so; it's
never counted as a pass or a failure. Looking inside machines needs
[live monitoring](#live-monitoring-and-password-reset).

### Missions

The **Missions** page has objectives for any lab with a domain or CALDERA: attack the
weaknesses planted in the domain, find the evidence each one leaves, then run a CALDERA
operation and name a technique it used. Two are checked against the lab itself rather than
by typing an answer. Hints cost 20% each, wrong answers are free, everyone who signs in
gets their own score, and scores belong to the lab (they go when it's deleted).

**Every lab is randomised.** When you build a lab with a domain you pick a **difficulty**
(Easy, Medium, Hard or Expert, under Security tooling on the Build page). That decides how
many weaknesses get planted and from how deep a pool - Easy is the classic three (a
kerberoastable service account, an AS-REP-roastable user, an over-permissive ACL); harder
labs add a password left in a description, a user in a sensitive group, unconstrained
delegation, DCSync rights and a hidden path to Domain Admins. The accounts, passwords,
department sizes and which weaknesses appear are all picked at random per lab, so two labs
at the same difficulty are different puzzles - you can't reuse last lab's answers. Higher
difficulties also give fewer hints, terser briefs and more points. Rebuilding a lab keeps
its scenario (and your scores); a brand-new lab rolls a fresh one. The missions page shows
each lab's difficulty. SOC Lab on its own has no domain, so no missions.

The scenario is saved with the lab in encoded form, so the build log doesn't give the answers
away. That's to avoid spoilers, not security: anyone with root on the node can decode it.

**More to do with a lab, on its page and the Missions page:**

- **New missions** (on the Missions page) gives a built lab a fresh puzzle - the
  same machines and people, a new random set of weaknesses and answers - without a
  full rebuild. It redeploys (re-runs Ansible only, no re-imaging) and resets that
  lab's scores. Faster than building from scratch when you want to go again.
- **Harden it** missions pair with each weakness: close it on the domain controller
  (rotate the account, re-enable pre-auth, remove the permission, and so on) and
  press Check - BASTION re-inspects the domain and confirms it's gone. A weakness
  you've closed is no longer flagged by the lab check.
- A **Debrief** on the Missions page lays out the whole attack path the lab
  contains, how each step shows up in the logs, and how it's closed - techniques,
  not answers, so it's safe to read any time.
- A **clean snapshot** is taken automatically when a freshly-built lab passes its
  check, so there's always a known-good point under **Roll back** to return to
  after a drill breaks something.
- **Live fire** (admin, on the Missions page, for a lab with CALDERA) arms a
  surprise attack: at a random time BASTION starts a CALDERA operation with no
  warning, and a "Catch the live fire" mission asks you to find it in your logs and
  name a technique it used - timed, so you see how long detection took. It runs real
  emulation in the isolated range; turn it off to stop arming new ones.

The lab check verifies each planted weakness independently, so if the domain controller
didn't take one you'll see exactly which on the lab's page.

### Automatic power-off

On a lab's page, under **Automatic power-off**: at a set time every day, after some hours
with nobody using it, or both. You get 15 minutes' warning and a **Keep it on** button, and
it never interrupts a build. "In use" means someone active on Remote Desktop or SSH, or a
machine using over 30% CPU; when it can't tell, it leaves the lab on. It can't see
somebody typing in a Proxmox Console window. GHOSTS keeps machines busy, so those labs may
never count as idle: use a set time for them. Idle detection needs live monitoring.

### Presets

**Save as a preset** (under the Build button, or on a built lab's page) keeps a whole setup.
Presets sit at the top of Build a lab; one click fills everything in and opens the summary.
They're shared by everyone who signs in, and never keep passwords.

### Phone alerts

Under **Connect**, for the admin account: a message when a build finishes or fails, a lab is about
to power off by itself, or the server is in trouble. It's off until you pick where they go:

- **ntfy**: a free app, no account. By default it uses ntfy.sh, a public service run by
  someone else, and anyone who knows your topic can read your messages, so keep the random
  topic private or point it at your own ntfy server.
- **Discord**: a channel webhook.

Messages carry the lab's name, what happened and a link back to the GUI. This is the only
feature that sends anything about your labs outside your network.

## Adding your own labs

Copy one of the folders in `source/blueprints/`, change `blueprint.yml` (give it
a new `id`) and `range-config.yml`, then re-run `./setup.sh`. It appears in the
GUI and the menu straight away. The range config format is documented at
<https://docs.ludus.cloud/docs/configuration>.

## Speeding up lab spin-up

The provisioning roles are already tuned to waste less time on each deploy:
Chocolatey apps install in one batched call (with a per-package fallback), apt
roles reuse the package cache for an hour (`cache_valid_time`), and the DFIR
toolkit skips any tool that's already present on a rebuild.

The biggest single win is **template baking** - pre-installing the common desktop
apps into the Proxmox template so every lab that uses it comes up without
re-running those installs. `tools/bake-template.sh` does this by cloning an
existing template and adding one Packer provisioner; run it on the node and see
[`tools/bake-template.README.md`](tools/bake-template.README.md) for the full
workflow. (Per-range things - domain join, agent enrolment, SIEM/EDR servers -
still run at deploy time, since they depend on values only known then.)

## About the web GUI

- It runs as the `ludus-lab-web` systemd service, under its own `ludus-lab` user,
  with no shell and no root rights. It can only talk to Ludus through its API key
  in `/etc/ludus-lab/env`, which only root and that user can read.
- Sign-in is checked by Proxmox itself, so there's no extra password to manage.
  Only `root` and Ludus admins can sign in. Accounts with two-factor sign-in
  aren't supported. Five wrong passwords lock that address out for 10 minutes.
- HTTPS is served with a certificate signed by a small local certificate
  authority that `setup.sh` creates on the node (in `/etc/ludus-lab/tls/`). The
  authority's private key stays root-only and never leaves the node; install the
  authority on your devices to drop the browser warning (see below). Sessions
  last 12 hours.
- It's meant for your home network, like the Proxmox UI. Don't port-forward
  8443 to the internet.
- Restart it with `systemctl restart ludus-lab-web`, and read its log with
  `journalctl -u ludus-lab-web`.
- It has a light/dark theme toggle (top-right, remembered per browser) and
  follows your system theme by default.
- Next to the theme toggle, the **colour picker** (the droplet) recolours the
  whole GUI: background, panels, borders, text greys, buttons, shield logo,
  OS/tool logos and the range map. Seven presets (ice, crimson, ember, viridian,
  aqua, violet, magenta) plus a custom colour. Only status colours stay fixed
  (green = up, amber = building, red = failed). Remembered per browser.
- When a newer version has been published, an **Update** badge appears on the **Updates**
  tab (checked in the background, about every 15 minutes), so you know without looking.
- The **Updates** page has a **Refresh catalogue** button (pulls the latest
  template and blueprint definitions, with live per-source progress), a
  **System health** panel (NIC errors, memory, disk and load - the topbar shows
  an amber/red dot when something needs attention), a **Recent activity** audit
  trail (every build, power change, snapshot and reset, with who and when), and a
  **Danger zone**: *Delete all labs* (every range) and *Reset the node* (every
  range plus every built template - a clean slate). Both need you to type a
  confirmation phrase, and both only touch what the lab builder made - never
  Proxmox itself or VMs you made outside it.
- Each VM's **Connect** button shows copy-ready RDP/SSH logins and a **Console**
  button that opens its screen in the Proxmox noVNC console.
- Deleting a lab shows a live progress modal while the VMs are torn down, then
  returns you to the list - or you can let it finish in the background.
- If the node becomes unreachable, a banner says so and clears itself when it
  recovers; if a `git pull` lands newer code than the running service, the About
  page says to restart it.
- Press **?** for keyboard shortcuts (**g** then a letter jumps between sections).
- Run the checks with `bash tests/run.sh` (see [Tests](#tests)).
- The icons and the sign-in artwork are original line drawings generated in the
  page itself (no third-party logos, no stock photos, no external image or font
  requests), so the GUI loads fully offline. Nothing about your labs leaves your
  network unless you turn on [phone alerts](#phone-alerts).

### Trusting the site on your devices

The browser warning appears because the GUI's certificate is signed by the
node's own certificate authority rather than a public one. Install that authority
on a device once and the warning is gone for good on that device - handy on a
phone, where dismissing the warning every visit gets old.

Open **Connect** in the GUI and find **Trust this site on your devices**. It has a
**Download the certificate** button (also at `https://<node-ip>:8443/ca.crt`), the
authority's SHA-256 fingerprint so you can confirm you have the right file, and
step-by-step instructions for each platform:

- **iPhone / iPad:** download in Safari, then Settings -> General -> VPN & Device
  Management to install the profile, and Settings -> General -> About ->
  Certificate Trust Settings to turn on full trust.
- **Android:** download it, then Settings -> search "CA certificate" -> install
  from storage. Chrome and Firefox honour it (some apps ignore user authorities).
- **Windows:** double-click the file -> Install Certificate -> Local Machine ->
  Trusted Root Certification Authorities (or `certutil -addstore -f Root` as admin).
- **macOS:** open it in Keychain Access, then set it to Always Trust.

Only the public certificate is ever served; the authority's private key stays in
a root-only file on the node. The certificate covers the node's IP, so if that IP
changes, re-run `setup.sh` to re-issue it (the authority, and the trust you've
already set up, stay the same).

### Live monitoring and password reset

The top bar shows how much RAM and VM storage the node has free, and each lab's
page has a **Live stats** panel (CPU, memory, network and uptime per VM,
refreshed every 5 seconds) plus a **Reset** button on each VM to set a new
password if someone gets locked out — a local account on any VM, or a domain
account from a domain controller row.

These need a Proxmox API token, which `setup.sh` creates for you
(`root@pam!labbuilder`). It is **privilege-separated** and limited to a custom
`LabBuilder` role with only four privileges: `Sys.Audit`, `Datastore.Audit`,
`VM.Audit` and `VM.Monitor`. So the GUI can read stats and reset guest
passwords through the QEMU guest agent, but **cannot create, delete, move or
reconfigure VMs, storage or networks** — if the service were ever compromised,
the blast radius is read access plus guest-agent commands, not control of the
node.

Be aware of the trade-off this token does carry: `VM.Monitor` allows
guest-agent command execution on the node's VMs, which is what makes the
domain password reset work. That's acceptable for a single-admin homelab on a
trusted LAN behind WireGuard, which is exactly what this is for. If you'd
rather not have it, decline and the token simply won't be created: everything
else in the GUI still works, and the stats panel and reset buttons just don't
appear. To remove it later: `pveum user token remove root@pam labbuilder`,
then delete the `PROXMOX_TOKEN_*` lines from `/etc/ludus-lab/env` and restart
the service. Password resets are also only ever applied to VMs that Ludus
reports as part of one of your labs.

### Tests

`bash tests/run.sh` runs the whole check suite in one go: Python/JS/shell syntax,
the 143-config Ludus invariant validator, unit tests for the fiddly logic
(`tests/test_units.py`), a server integration smoke test that boots the real
server with a stubbed Ludus and exercises auth, same-origin, the catalogue-refresh
state machine and the request-body handling (`tests/smoke_server.py`), and a
browser smoke test that loads the key views and fails on any page error
(`tests/smoke_ui.js`, needs Playwright + Chrome — skipped cleanly if absent). No
Ludus, Proxmox or network access is required. `tests/test_ps_roles.py` runs the
active-directory script, and the lab check that inspects it, against a small fake AD
(needs `pwsh`, skipped if absent). `tests/test_labops.py` covers the lab check, missions,
automatic power-off, presets and alerts.
Run it before every commit.

## Adversary emulation (the detection lab)

The **Detection lab** blueprint is for purple-teaming: it builds a small domain
and a Windows endpoint, and installs an established, ATT&CK-mapped emulation
framework so you can generate realistic attacker activity and then hunt it in
your SIEM. You pick the engine when you build:

- **Atomic Red Team** installs on the Windows endpoint(s). It's Red Canary's
  library of small, documented tests, each mapped to an ATT&CK technique and run
  with `Invoke-AtomicTest <technique id>`; every test documents its own cleanup.
- **MITRE CALDERA** runs as a server on the tools VLAN (web UI + API on port
  `8888`). It chains abilities into automated operations, including adversary
  profiles modelled on real groups. You drive it from CALDERA's own interface.
- **Both** gives you the endpoint tests and the CALDERA server together.

CALDERA and Atomic Red Team are also available as **add-ons**, so you can drop
them onto any lab (not just the detection lab) for custom networks — CALDERA as
its own server VM, Atomic Red Team onto the Windows endpoints. The Red page and
Claude pick up any CALDERA server automatically, however it was deployed.

The technique and APT content comes from those frameworks' own libraries — this
project installs and wires them up, it doesn't ship its own attack content. Pair
the lab with a **SIEM add-on** (Wazuh or Elastic; Elastic brings Sysmon with it)
so the activity lands somewhere, then hunt it by the matching ATT&CK technique
id. That's the whole loop: run a technique, go find it, tune your detection.

Keep it safe and repeatable: everything stays on the range's private VLANs (the
blueprint only opens traffic between the endpoints and the tools VLAN), only ever
run it against machines inside the range, and snapshot a VM before a run so you
can revert it afterwards. The frameworks are built for exactly this.

**Letting Claude run the red side.** If you want to focus on the blue/IR side,
Claude (over the MCP connector) can operate CALDERA for you. It can list the
adversary profiles on your server and start one, but it can also go tactic-first:
ask *"I'm weak on persistence — drill that"* and it finds the persistence
techniques your CALDERA has, builds a custom operation from just those, runs it
against the endpoints, and tells you what to hunt. It reports progress as it goes
(the tools behind this are `list_abilities`, `run_tactic`, `start_operation`,
`operation_detail` and `red_status`). The GUI's **Red** page shows each detection
lab's CALDERA server, whether it's reachable, and the running/recent operations.

**Named APTs, answer keys and blind drills.** CALDERA comes with MITRE's **emu**
plugin enabled, so you can run real adversary profiles by name — *"emulate APT29"*
— not just generic technique chains. After (or during) an operation, ask for its
**answer key**: `operation_report` returns the ground-truth ATT&CK timeline of
exactly what ran, when, and on which host, so you can grade your hunt against what
truly happened — and the Red page has a *Reveal answer key* button on each
operation for the same thing. **Stuck mid-hunt?** Ask for a hint rather than the
whole answer — `operation_hint` rations it by level (1 = how big it is and which
tactics; 2 = + which hosts and the rough time window; 3 = + the specific
techniques; 4 = the full key), so you can get a nudge without spoiling it. For the
hardest practice, have Claude run a **blind drill**: `run_random_emulation` starts
a random profile without telling you which,
so you walk into an unknown incident. Pair it with a scheduled task (*"every
weekday at 8am, start a random emulation on range X and don't tell me what it
is"*) to sit down to a fresh case each morning. Snapshot the range first
(`snapshot_range`, or the Red page's **Snapshot** button) and **Revert** when
you're done to reset it clean.

For this to actually execute, the detection lab (and the CALDERA add-on) deploy a
CALDERA agent onto each Windows endpoint and **relax Windows Defender** on those
boxes — otherwise Defender quarantines the agent and blocks the techniques, and
there's nothing to detect. Your Sysmon and SIEM telemetry still flows, which is
what you hunt on. Best-effort caveat: on a Windows template with **Tamper
Protection** enabled, Defender can refuse those changes — if emulations aren't
running, disable Tamper Protection on the endpoint (or build the template with it
off) and re-deploy.

No key setup is needed: the CALDERA role pins its API key to CALDERA's standard
lab default and the builder uses it automatically. Everything runs inside the
isolated range.

## Full packet capture (Arkime)

The **Arkime** add-on (tick it on any lab) stands up a packet-capture sensor on
its own Debian VM, with its own OpenSearch backend and the Arkime viewer on port
`8005` — the lab's page links to it, login `admin` / `arkime`. Use it to practise
FPC: searching sessions, pulling PCAP, pivoting on an indicator.

One thing Ludus can't do for you: **feed the sensor other machines' traffic**. A
VM normally only sees its own packets, so by default Arkime captures just its own.
To capture the rest of the range you mirror traffic to the sensor's interface at
the Proxmox level — a one-off, node-side step. The shape of it, run as root on the
node (swap in the real tap names — `qm config <vmid>` and `ip link` show them):

```
# Mirror a source VM's tap to the Arkime VM's tap (both directions)
SRC=tap101i0        # the VM you want to watch
ARK=tap105i0        # the Arkime sensor's tap
tc qdisc add dev "$SRC" ingress
tc filter add dev "$SRC" parent ffff: protocol all u32 match u8 0 0 \
   action mirred egress mirror dev "$ARK"
tc qdisc add dev "$SRC" handle 1: root prio
tc filter add dev "$SRC" parent 1: protocol all u32 match u8 0 0 \
   action mirred egress mirror dev "$ARK"
```

Repeat per source VM (or script it across a bridge's taps). These rules clear on
reboot. See Proxmox's port-mirroring notes for doing it in the VM's NIC config so
it persists. Once traffic is arriving, Arkime indexes it and it shows up in the
viewer.

## Building labs from Claude Desktop (MCP)

As well as the GUI, the node runs a small **MCP server** (`ludus-lab-mcp`, port
`8444`) so you can build and manage labs by chatting with Claude in Claude
Desktop — it calls tools instead of you clicking. It reuses the builder's own
logic and the same certificate, runs as the same unprivileged user, and every
call must carry a bearer token. It's a node service only: it never deploys a lab
on its own — Claude plans a lab and you confirm before anything is built.

The easiest way to set it up: open the GUI's **Connect** page, which shows the
config below with your token already filled in, plus a one-click certificate
download — copy it, drop it in, done. The manual version, for reference:

It's reached over your LAN through `mcp-remote`. Add this to Claude Desktop's
`claude_desktop_config.json` (Settings → Developer → Edit Config), then restart
the app:

```json
{
  "mcpServers": {
    "ludus-lab-builder": {
      "command": "npx",
      "args": [
        "-y", "mcp-remote",
        "https://<node-ip>:8444/mcp",
        "--header", "Authorization: Bearer <token>"
      ],
      "env": { "NODE_EXTRA_CA_CERTS": "/absolute/path/to/lab-builder-ca.crt" }
    }
  }
}
```

- The **token** is printed once at the end of `setup.sh`, and lives in
  `/etc/ludus-lab/env` as `LAB_MCP_TOKEN` (root-readable). Keep it private — it
  can build and destroy labs.
- **`NODE_EXTRA_CA_CERTS`** points Node at the node's CA certificate so the TLS
  connection is trusted. Download it from `https://<node-ip>:8443/ca.crt` (the
  same one the **Connect** page offers) and give its full path here.
- It's meant for your LAN, like the GUI. Don't forward `8444` to the internet.

Once connected, Claude has tools to `list_labs`, check `node_status`, `plan_lab`
(validate a choice and show the plan — RAM, templates, time, warnings),
`build_lab`, follow a build with `list_ranges` / `range_status`, and
`destroy_lab`. Ask for something — *"spin up a detection lab with two endpoints
and both engines"* — and Claude will plan it, show you the plan, and build it on
your OK. On the red side it can also list and run adversary profiles, drill a
single tactic, start a blind random emulation, reveal an operation's answer key,
and snapshot or revert a range — see *Adversary emulation* above.

## Updating

New versions install over the old one in place — your labs, templates and the
monitoring token are untouched. There are two ways to get an update onto the node.

### One command, from Git (recommended)

Set this up once and every future update is a single command, with no file
copying. On the node:

```
apt-get install -y git
cd ~
git clone <your-repo-url> ludus-homelab      # how to make the repo is below
cd ludus-homelab
./setup.sh
```

`setup.sh` installs a `lab-update` command, so from then on updating from a
terminal is just:

```
lab-update          # you're root on Proxmox, so no sudo needed
```

(If you operate the node through `sudo`, use `sudo lab-update` instead — the
GUI shows whichever form applies to your node.) It pulls the latest version and
re-runs `setup.sh`, which is safe to run any time and never touches running
labs.

**One-click updates from the GUI.** The **Updates** page shows your current
version. Once the install is Git-based (set up as below), that page also gets
an **Update now** button — click it and the node pulls the latest and
re-applies it, then the page reloads on the new version. No SSH, no commands.

The button has a deliberately tight privilege boundary, and needs **no `sudo`**
(Proxmox nodes usually don't have it installed). The web service runs
unprivileged and can't touch the system. All it can do is create one file in a
runtime directory it owns. A root-owned systemd **path unit**
(`ludus-lab-update.path`) watches for that file and, when it appears, starts
`ludus-lab-update.service` — which runs the same root-owned `lab-update` script
you'd run by hand, in its own cgroup so it survives the web-service restart the
update performs. The web user can't change the unit or the script, only ask for
that one update to run. If any of that can't be set up, the page falls back to
showing the update command. The **Updates** page also has a box for sending
feature requests.

**Making the repo** (one time, free): create an empty private repo on GitHub
(call it `ludus-homelab`). On your computer, in the folder you unpacked:

```
git init
git add .
git commit -m "Lab builder"
git branch -M main
git remote add origin https://github.com/<your-username>/ludus-homelab.git
git push -u origin main
```

Then `git clone` that URL on the node as shown above.

**Getting improvements into the repo.** For `lab-update` to pull a new version,
it has to land in your repo first. The smoothest way: connect your GitHub
account to Claude (claude.ai → Settings → Connectors), and improvements get
pushed straight to your repo — then you just click **Update now** in the GUI, or
run `lab-update` on the node. Otherwise you're handed the changed files, drop
them into your computer's copy, `git commit -am "update" && git push`, and
update from the GUI or with `lab-update`.

### Without Git

If you'd rather not use Git, unpack the new version's folder over the old one on
the node (however you like — `scp`, the Proxmox shell's upload button, a USB
stick) and run `./setup.sh` again. The Git route above exists to save you
exactly that copying step.

## Optional: Ludus's own web UI

Ludus also has its own web interface for visual range design, but it's a Pro feature. Bad Sector Labs offers a free one-year,
non-commercial **Pro NFR** licence for it (apply at <https://ludus.cloud/pricing>).
Once you have a key, set `license_key` in `/opt/ludus/config.yml` and run
`systemctl restart ludus ludus-admin`. Everything set up here keeps working
alongside it. The catalogue appears there as blueprints.

## Troubleshooting

- **The Ludus install ends with "sdn zone 'ludus' does not exist"** - Ludus thought the node was part of a
  cluster, usually because `/etc/pve/nodes` still holds a folder from an old node name. Check `ls /etc/pve/nodes`.
  If there's an empty folder besides this node's, back it up and remove it, e.g.
  `cp -r /etc/pve/nodes/OLDNAME /root/ && rm -r /etc/pve/nodes/OLDNAME`. Then set `cluster_mode: false`
  in `/opt/ludus/config.yml` and run `systemctl restart ludus-admin && sleep 10 && systemctl restart ludus`,
  which retries creating your admin user.
- **The GUI page doesn't load** - check `systemctl status ludus-lab-web`. If you've turned on the Proxmox
  firewall, allow TCP 8443 from your network.
- **Can't sign in to the GUI** - use your Ludus admin's *Proxmox* username (e.g. `jloftus`, not `JL`) or
  `root`. After five wrong tries, wait 10 minutes.
- **"template not found or not built"** - the templates are still building. Check the **Templates** page.
- **A lab deploy failed** - BASTION retries it for you automatically (up to twice). Before each retry it power-cycles the domain controller, which is the cure for the common "DCPromo exited with 15: role change in progress / needs restart" - the promotion got stuck half-done and only a real reboot clears it. AD deploys often just need that. The lab page shows "retrying automatically" while it does. If it still fails after that, **Show build errors**, then **Rebuild** by hand (re-running is safe: Ludus re-applies the config and skips anything already done).
- **The build fails on the router installing AdGuard Home** (`curl: (56) ... unexpected eof while reading` downloading from `static.adtidy.org`) - every Ludus range's router runs AdGuard Home for DNS, and this is just that download getting cut off, not a problem with your lab. It's almost always a transient network hiccup: **Show build errors → Rebuild** and it usually goes through. If it keeps failing, check the node itself can fetch it - `curl -I https://static.adtidy.org/adguardhome/release/AdGuardHome_linux_amd64.tar.gz` from the Proxmox node - and if your uplink is PPPoE or a VPN with a reduced MTU, large TLS downloads can stall mid-stream (see <https://docs.ludus.cloud/docs/troubleshooting/network>).
- **VMs get no IP / no internet** - see <https://docs.ludus.cloud/docs/troubleshooting/network>.
- **The launcher says it can't find an API key** - re-run `./setup.sh`.
- **Download buttons (WireGuard config, RDP files, CA cert) fail with "Failed - Network error"** - this was a browser quirk with the GUI's self-signed certificate: Chrome lets the page and its API calls through once you accept the cert, but blocks `<a download>` navigations. The GUI now fetches these files over the same (working) API path and saves them from memory, so the buttons work without trusting the cert first. If you're on an old build, grab them from the node instead: `ludus user wireguard` (WireGuard) and `ludus range rdp -r <lab>` (RDP). Installing the CA cert (Connect page → Download the certificate) also clears the browser warnings for good.
- **The Kali template won't build / its ISO fails to download** - Kali only keeps the latest release on its
  mirror, so the ISO URL and checksum pinned in Ludus's template go stale and the download fails. Run
  `sudo fix-kali` on the node: it finds the current Kali release, rewrites the template to match (keeping a
  backup), and tells you to rebuild it. Re-run it any time Kali's build starts failing on the ISO again.
- **No live stats / the Reset buttons are missing** - the monitoring token isn't set up. Re-run `./setup.sh`
  (it needs `pveum`, so run it on the Proxmox node itself), then reload the page. If a reset says the guest
  agent isn't reachable, the VM needs to be powered on with the QEMU guest agent running.
- **"These roles aren't installed"** - press **Update now** on the Updates page, or run `lab-update` on the node. Setup
  remembers when it couldn't download something, so this tries again even when you're already on the latest version. Roles come from
  Ansible Galaxy, or from the same projects on GitHub when Galaxy is down.
- **A build fails with "couldn't resolve module/action '...windows....'" or "chocolatey.chocolatey...."** - an Ansible module is being called under the wrong collection, or a required collection isn't installed. Note `win_scheduled_task` lives in **`community.windows`**, not `ansible.windows` (a common mix-up). `setup.sh` installs the collections the add-on roles need (`ansible.windows`, `community.windows`, `chocolatey.chocolatey`, `community.docker`, `community.grafana`) globally; re-run `./setup.sh` with internet access, then Rebuild.
- **Kibana, Wazuh or Velociraptor isn't up yet** - these servers are configured after the base VMs, so they come up near the end of the build. Check **Show build errors** if the build has finished.
- **A build is rejected with "invalid YAML: ludus.N ... windows is required (oneOf)"** - a VM in the config is missing its OS block (every VM must declare exactly one of `windows:` / `linux:` / `macOS:`). The repo ships `tests/validate_range_configs.py`, which checks every blueprint and every generated config offline for this - plus duplicate VM names/IPs, out-of-range octets and role dependencies that point at a missing VM. Run `python3 tests/validate_range_configs.py` after editing a blueprint to catch these before you deploy.
- **GHOSTS fails on `docker compose pull` with "pull access denied for dustinupdyke/ghosts-shadows"** - the GHOSTS role's compose includes an optional "shadows" LLM content generator whose image (`dustinupdyke/ghosts-shadows:latest`, ~3.4 GB) is no longer pullable from Docker Hub, and one unpullable image aborts the whole pull. `setup.sh` strips that one service from the vendored compose (nothing else depends on it; the core GHOSTS stack, `pandora` and `ollama` stay), so a `git pull && ./setup.sh` and a **Rebuild** clears it.
- **The CALDERA VM fails with "MODULE FAILURE ... Shared connection to ... closed" and empty output** (usually on the task *Create a Python virtualenv and install requirements*) - this looks cryptic but is almost always the VM running out of memory: the kernel's OOM-killer kills pip mid-install and takes the SSH session down with it, so Ansible sees an empty result. The CALDERA role now adds a `caldera_swap_gb` swapfile (4 GB by default) before the install so it has headroom on a small VM - just **Rebuild**. If it still fails, give the CALDERA box more RAM, raise `caldera_swap_gb`, or check the VM's disk isn't full (a full disk produces the same empty-output failure).

## Credits

The add-ons use community roles: [badsectorlabs.ludus_elastic_container / _agent](https://github.com/badsectorlabs),
[aleemladha.wazuh_server_install / ludus_wazuh_agent](https://github.com/aleemladha) and
[fmurer's Velociraptor roles](https://github.com/fmurer) (GPLv3, pinned to a reviewed commit). The
`homelab_sysmon`, `homelab_dfir_tools` and `homelab_wazuh_agent_linux` roles in `source/ansible/roles` were
written for this package. The GUI uses the Barlow typeface (SIL Open Font License, see
`web/static/fonts/OFL-Barlow.txt`).
