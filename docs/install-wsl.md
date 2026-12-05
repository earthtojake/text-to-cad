# Installing text-to-cad on Windows via WSL

This guide covers installing text-to-cad inside the Windows Subsystem for Linux (WSL). It is an alternative to the native-Windows install path in [install.md](install.md), and is the recommended route if you do not want to disable [Smart App Control](https://support.microsoft.com/en-us/topic/what-is-smart-app-control-285ea03d-0260-4e77-9e9e-dc3146741e04) on Windows 11 (which cannot be re-enabled without reinstalling Windows).

Inside WSL, text-to-cad behaves like a normal Linux install.

## Prerequisites

- Windows 10 or 11 with WSL 2 enabled
- A Linux distribution installed (this guide uses Ubuntu 24.04, but any Debian-based distro should work)
- A working internet connection — the install downloads roughly 130 MB for `cad` and, on first build, roughly 620 MB for the CAD kernel

To check whether WSL is already installed and which distributions you have, run this in PowerShell:

```powershell
wsl --list --verbose
```

If you need to install WSL and Ubuntu from scratch, see [Microsoft's WSL install guide](https://learn.microsoft.com/en-us/windows/wsl/install).

## Install

All commands below run inside your WSL shell (`wsl` from PowerShell, or launch Ubuntu from the Start menu).

### 1. Move to your Linux home folder

If you launched `wsl` from a PowerShell window sitting in a Windows directory, you may land in a `/mnt/c/...` path. Move to your Linux home first — installing inside `/mnt/c/...` is slow and causes permission issues:

```bash
cd ~
```

### 2. Update packages and install the one graphics library the CAD kernel needs

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y libgl1 curl
```

Without `libgl1`, `import build123d` fails inside WSL with an `OCP` DLL load error. On Debian/Ubuntu the package is `libgl1`; other distros may name it `libGL`.

### 3. Install your agent (example: Claude Code)

Follow the install steps for your agent of choice from inside WSL. Installing an agent on the Windows side does not expose it to WSL.

For Claude Code:

```bash
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
sudo apt install -y nodejs
sudo npm install -g @anthropic-ai/claude-code
claude   # run once to authenticate, then quit
```

For other agents (Codex, Cursor, Gemini CLI, etc.), use the Linux install command from [install.md](install.md#install-by-hand).

### 4. Install text-to-cad

```bash
curl -fsSL https://texttocad.dev/install.sh | sh
```

This installs `uv` (if missing), the `cad` CLI as a uv tool, and the plugin in each detected agent app. The success line looks like:

```
✓ Claude Code: installed
· N other supported apps were not found here.
```

### 5. Verify the plugin loaded

Start a new agent session (e.g. `claude`) and check the plugins listing (`/plugins` in Claude Code). You should see `text-to-cad` as `enabled` with `8 skills`.

## Using the viewer from a Windows browser

When a build finishes, the agent prints a viewer URL like:

```
http://127.0.0.1:3245/<session-id>?token=<token>
```

**Open this URL in your normal Windows browser** (Chrome, Edge, Firefox). WSL 2 forwards `localhost` from the distribution to Windows automatically, so no port-forwarding configuration is needed.

Each new model opens at a new session path. Old viewer tabs will stop working once the session expires — re-open the latest URL from the agent output.

## Accessing generated files from Windows

Generated STEP, STL, 3MF, and GLB files save under `~/cad_projects/<project-name>/...` inside WSL. To reach them from Windows Explorer, paste this into the address bar:

```
\\wsl.localhost\Ubuntu\home\<your-wsl-username>\cad_projects\
```

(Replace `Ubuntu` with your distribution's name if different, and `<your-wsl-username>` with your WSL user.) You can drag files out to the Windows side from there. STL files open in Windows's built-in 3D Viewer; STEP files open in Fusion 360, SolidWorks, FreeCAD, and most other CAD tools.

## Gotchas

**The viewer's "Describe a change…" box.** The copy button on that box copies the current camera snapshot JSON, not your typed text. If you send only the snapshot to the agent, it will acknowledge the current model but will not know what to change. **Type edit prompts directly in the agent terminal** — the viewer is useful for inspection and the model will auto-refresh on build.

**Keep the checkout inside WSL when contributing code.** As noted in [CONTRIBUTING.md](../CONTRIBUTING.md), a `.venv` or `node_modules` created from Windows does not work when the same folder is accessed from WSL (and vice versa). For code changes, clone and build inside the Linux filesystem (`~`), not under `/mnt/c/...`. Docs-only changes can be edited from either side.

**First build is slow.** The first time an agent runs the `cad` skill, it downloads the CAD kernel (~620 MB). Subsequent builds are fast.

## Removing

To remove text-to-cad from WSL:

```bash
# Remove the plugin from each agent (example for Claude Code)
claude plugin uninstall text-to-cad@earthtojake

# Stop the local server and uninstall cad
cad server stop
uv tool uninstall cad
```

To remove WSL itself, see Microsoft's WSL documentation.
