# bbport-discord-rpc-linux

Zero-dependency **Discord Rich Presence** companion for [`deadinside28/bloodborne_pc`](https://github.com/deadinside28/bloodborne_pc) (`bbport`) on Linux.

Automatically shows your live Bloodborne status on Discord without modifying any files inside your `bloodborne_pc` folder:

- **Area Name (Line 2):** `Title Screen`, `Main Menu`, `Opening Cutscene`, `Hunter's Dream`, `Central Yharnam`, `Cathedral Ward`, `Chalice Dungeon`, DLC areas, and more.
- **Current Action (Line 3):** Boss fights with HP% (`Fighting Cleric Beast (64%)`), `In Combat`, `Exploring`, `Resting`, NPC conversations (`Talking to Plain Doll`, etc.), workshop & shop screens (`Leveling Up with Plain Doll`, `Shopping at Bath Messengers`, `Fortifying Weapons`, `Fortifying Blood Gems`, `Memorizing Caryll Runes`, `Organizing Storage Box`), `At Awakening Headstone`, `Resting at Lamp`, `Watching a Cutscene`, `Loading...`, or `YOU DIED`.
- **HP & Deaths (Image Hover):** Hovering over the Bloodborne icon displays your current HP and session death count (for example, `HP 698/698 • 0 Deaths`).
- **Co-op / PvP Party Status:** Shows session role (`Hosting Co-op`, `Co-op`, `Invading`, `PvP / Co-op`) and party size counter during multiplayer sessions.
- **Pure Python Standard Library:** No `pip install` needed. Reads game state read-only via Linux `process_vm_readv` and talks directly to Discord's local IPC socket.

---

## Requirements

- Linux `x86_64` with **Python 3.10+** and `git`
- Working [`deadinside28/bloodborne_pc`](https://github.com/deadinside28/bloodborne_pc) (`bbport`) setup (Bloodborne `1.09`)
- **Discord** desktop client (native, Flatpak, or Snap) or **Vesktop** (with **arRPC** enabled) running on your PC

---

## Installation

### 1. Clone the repository

Pick a folder where you want to keep the project (for example `~/Games`):

```bash
mkdir -p ~/Games && cd ~/Games
git clone https://github.com/akash2003git/bbport-discord-rpc-linux.git
cd bbport-discord-rpc-linux
```

> **Note:** Keep this cloned folder in place — the installer creates links to it so updating later is just a single `git pull`.

### 2. Run the installer

If your `bloodborne_pc` folder is in `~/Games/Bloodborne/bloodborne_pc`, `~/Games/bloodborne_pc`, or `~/bloodborne_pc`, run:

```bash
./install.sh
```

If your `bloodborne_pc` folder is somewhere else, pass `--port-dir`:

```bash
./install.sh --port-dir /path/to/your/bloodborne_pc
```

What `./install.sh` creates:
- Command symlink: `~/.local/bin/bbport-discord-rpc`
- Desktop menu entry **`Bloodborne`** (launches straight into the game with Rich Presence)
- Desktop menu entry **`Bloodborne (bbport)`** (opens the `bbport` GTK4 launcher with Rich Presence)
- Saved path config: `~/.config/bbport-discord-rpc/config.json`

### 3. Test Discord connection (optional, recommended)

Make sure Discord or Vesktop is open, then run:

```bash
~/.local/bin/bbport-discord-rpc --test-ipc
```

If it prints `Connected!`, Discord will display a 5-second test card (`Testing Rich Presence`) and then clear it.

### 4. One-time Discord Registered Games check

In Discord, open **User Settings → Registered Games** (under Activity Settings). If you see `bbport_launcher.py` or `bb-probe` listed there, **toggle it off or remove it** so Discord displays the Bloodborne Rich Presence card instead of the raw launcher/process name.

### 5. Play

Launch **`Bloodborne`** or **`Bloodborne (bbport)`** from your desktop application menu, or from a terminal:

```bash
bbport-discord-rpc --play   # Launch directly into Bloodborne
bbport-discord-rpc --gui    # Open the bbport GTK4 launcher first
```

Rich Presence updates automatically while you play and clears cleanly when you exit the game.

---

## Updating & Uninstalling

**Update** to the latest version anytime from inside the cloned folder:

```bash
git pull
```

**Uninstall** cleanly at any time:

```bash
rm -f ~/.local/bin/bbport-discord-rpc \
      ~/.local/share/applications/io.github.bbport.Launcher.desktop \
      ~/.local/share/applications/bloodborne-play.desktop
rm -rf ~/.config/bbport-discord-rpc
```

---

## CLI Options & Privacy Flags

You do not need any flags for normal use, though you can override behavior from the terminal:

```bash
bbport-discord-rpc --play --no-boss       # Hide boss names (spoiler-free)
bbport-discord-rpc --play --no-boss-hp    # Show boss name without HP%
bbport-discord-rpc --play --no-deaths     # Hide death counter and YOU DIED flash
bbport-discord-rpc --play --no-party      # Hide co-op / PvP party status
bbport-discord-rpc --play --no-activity   # Show BL / build / Echoes / Insight on Line 3 instead of live actions
bbport-discord-rpc --test-ipc             # Verify Discord IPC connectivity for 5 seconds
bbport-discord-rpc --print-config         # Show the active resolved configuration
bbport-discord-rpc --help                 # List all flags
```

---

## Configuration (`~/.config/bbport-discord-rpc/config.json`)

No manual configuration is required — `./install.sh` creates `config.json` with your `port_dir`, and all other settings have built-in defaults.

If you want to customize defaults permanently, add only the keys you want to change to `~/.config/bbport-discord-rpc/config.json`:

```json
{
  "port_dir": "/home/you/Games/Bloodborne/bloodborne_pc",
  "show_boss": true,
  "show_boss_hp": true,
  "show_deaths": true,
  "show_party": true
}
```

Supported boolean flags include `live_memory`, `show_activity`, `show_boss`, `show_boss_hp`, `show_build`, `show_echoes`, `show_insight`, `show_stats_tooltip`, `show_deaths`, `show_death_flash`, `show_party`, and `area_images`. Run `bbport-discord-rpc --print-config` to inspect all resolved settings.

### Custom Artwork (Optional)

By default, the app uses Discord Application ID `1573767625723609229` (`Bloodborne`) with asset key `icon0`. To use your own artwork (such as per-area thumbnails or small status badges):

1. Create an application named `Bloodborne` in the [Discord Developer Portal](https://discord.com/developers/applications) and upload assets under **Rich Presence → Art Assets**.
2. Set `"client_id"` in `config.json`, plus `"area_images": true` (expects `area_<slug>` keys such as `area_hunters_dream`, `area_central_yharnam`) and/or `"small_images"` (`"boss"`, `"coop"`, `"death"`, `"combat"`, `"explore"`, `"lamp"`, etc.).

---

## Troubleshooting

- **Discord only shows `Hunting in Yharnam` (no live area, HP, or actions):**  
  Most Linux distros set `kernel.yama.ptrace_scope = 1`, which only lets a parent process read memory via `process_vm_readv`. Always launch Bloodborne through the installed **`Bloodborne`** / **`Bloodborne (bbport)`** shortcut (or `bbport-discord-rpc --play` / `--gui`) rather than starting `bb-launcher.sh` separately and using `--watch`.
- **`Error: no Discord IPC socket found`:**  
  Open Discord or Vesktop first and run `~/.local/bin/bbport-discord-rpc --test-ipc` again. On **Vesktop**, enable **arRPC** in **Settings → Vesktop Settings**.
- **`bbport-discord-rpc: command not found`:**  
  Either run `~/.local/bin/bbport-discord-rpc`, add `export PATH="$HOME/.local/bin:$PATH"` to your `~/.bashrc` or `~/.zshrc`, or launch from your desktop application menu.
- **`Could not locate bloodborne_pc directory`:**  
  Re-run `./install.sh --port-dir /exact/path/to/bloodborne_pc` pointing to the directory containing `launcher/bb-launcher.sh`.

---

## Project Structure

- `bbport_discord_rpc.py` — standalone entrypoint so a cloned checkout works directly without `pip`
- `install.sh` — sets up `~/.local/bin/bbport-discord-rpc` and desktop shortcuts
- `src/bbport_rpc/config.py` — config discovery (`config.json`, env vars, `bbport` path detection)
- `src/bbport_rpc/game_data.py` — Bloodborne `1.09` offsets, area/boss/NPC tables, and snapshots
- `src/bbport_rpc/proc_memory.py` — `/proc` discovery, VMA coalescing, and `process_vm_readv` reader
- `src/bbport_rpc/reader.py` — guest memory → `GameSnapshot`
- `src/bbport_rpc/presence.py` — state transitions, death tracking, and Rich Presence formatting
- `src/bbport_rpc/discord_ipc.py` — Discord Unix domain socket IPC client
- `src/bbport_rpc/monitor.py` — polling and rate-limited update loop
- `src/bbport_rpc/cli.py` — CLI flags and `.desktop` entry installer
- `tests/` — unit and `/proc/<pid>/mem` integration tests

---

## Credits & License

- Built on static offsets and game data research from [`deadinside28/bloodborne_pc`](https://github.com/deadinside28/bloodborne_pc), BBSC, and [`shadPS4`](https://github.com/shadps4-emu/shadPS4).
- Inspired on Windows by [`erezeth/bloodborne-rpc`](https://github.com/erezeth/bloodborne-rpc).
- Licensed under **GPL-2.0-or-later** (see [LICENSE](LICENSE)).
