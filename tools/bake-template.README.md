# Template baking — pre-install common software into a Proxmox template

Every lab deploy re-runs the same Chocolatey / apt installs on every endpoint. That
is the single biggest chunk of spin-up time. **Baking** moves those installs into the
Proxmox *template* so they happen **once**, at image-build time. Labs that use the
baked template then come up with the apps already present — the deploy-time roles see
them installed and skip straight past (Chocolatey and apt are idempotent).

This is a Ludus-native approach: a template is a Packer build, and Packer runs
*provisioners* during the build. Baking = adding one provisioner that installs the
apps. `tools/bake-template.sh` does this by cloning an existing base template (so it
inherits the correct ISO / Autounattend / connection config for **your** Ludus
version) and injecting that provisioner.

> **Must run on the Ludus node.** This container can't reach your node, can't run
> Packer, and a Windows image build takes ~an hour — so this was lint/structure-tested
> here (the HCL injection is unit-tested against a sample `build{}` block) but **not**
> run against a real build. Review the generated `.pkr.hcl` before you build.

## Quick start (on the node)

```bash
# 1. Find your base template's packer dir:
#    built-in : /opt/ludus/packer/<template>/
#    your own : /opt/ludus/users/<you>/packer/<template>/
ludus templates list                       # names of what you have

# 2. Dry run — writes the baked template dir, injects the provisioner, validates,
#    but does NOT register it. Review the output.
./tools/bake-template.sh \
    --src /opt/ludus/packer/win11-22h2-x64-enterprise \
    --name win11-22h2-x64-enterprise-baked-template

cat ~/baked-templates/win11-22h2-x64-enterprise-baked-template/*.pkr.hcl   # eyeball it

# 3. Register + build it (the build is the slow, one-time part):
./tools/bake-template.sh --src ... --name ...-baked-template --apply
ludus templates build -n win11-22h2-x64-enterprise-baked-template
ludus templates status                     # watch it build

# 4. Use it: pick the baked template in the Custom lab, or set it as the
#    `template:` of a VM in a blueprint.
```

### Options

| flag | default | meaning |
|------|---------|---------|
| `--src DIR` | *(required)* | base template's packer directory |
| `--name NAME` | *(required)* | new template name, must end in `-template` |
| `--type windows\|linux` | `windows` | chooses the install provisioner |
| `--packages "..."` | chrome firefox 7zip notepad++ vlc putty acroread | Windows choco packages |
| `--apt-packages "..."` | curl wget vim git htop jq unzip | Linux apt packages |
| `--out DIR` | `~/baked-templates` | where the baked dir is written |
| `--apply` | *(off)* | actually register with `ludus templates add` |

Keep the Windows package list in step with the common set in
`source/ansible/roles/homelab_choco_software/defaults/main.yml` so a baked image and a
non-baked one install the same apps.

## Manual fallback

If the auto-injector can't find the `build{}` block (unusual template layout), bake by
hand: copy the base packer dir, change the `*-template` name string, and paste this
provisioner as the **last** one inside the `build { }` block (so it runs after the base
setup), then `ludus templates add -d <dir>`:

```hcl
  # --- baked software -------------------------------------------------------
  provisioner "powershell" {
    inline = [
      "Set-ExecutionPolicy Bypass -Scope Process -Force",
      "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12",
      "if (-not (Test-Path \"$env:ProgramData\\chocolatey\\bin\\choco.exe\")) { iex ((New-Object System.Net.WebClient).DownloadString(\"https://community.chocolatey.org/install.ps1\")) }",
      "& \"$env:ProgramData\\chocolatey\\bin\\choco.exe\" install -y --no-progress googlechrome firefox 7zip notepadplusplus vlc putty adobereader"
    ]
  }
```

For a Linux template use a `provisioner "shell"` with `apt-get install -y ...` instead.

## What baking does and doesn't skip

- **Skips on deploy:** the common desktop apps above — they're already in the image.
- **Still runs on deploy (by design):** anything per-range or per-host — AD domain
  join, security-agent enrolment (Elastic/Wazuh/Velociraptor agents point at *this*
  range's server IP), SIEM/EDR server roles, user accounts, the lab dashboard. These
  can't be baked because they depend on values only known at deploy time.

So baking is most worthwhile for templates used by **many** endpoints in a lab. A
one-off server gains little. Rebuild the baked template when you want to refresh the
app versions it carries.
