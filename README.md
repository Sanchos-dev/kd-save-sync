# kd-save-sync

A desktop utility with a GUI for syncing **Keep Driving** saves between PC (Steam) and a modded Nintendo Switch. The game stores saves as plain INI files, so no patching is needed: saves are transferred as-is, validated, and automatically backed up before every change .

---

## Features

- **Switch ➔ PC over FTP** — finds `/JKSV/Keep Driving` on the Switch, downloads the newest valid `.zip` backup and installs it into the PC saves folder.
- **PC ➔ Switch over FTP** — builds a JKSV-compatible archive named `Profile - date.zip` and uploads it to the Switch. If the console is offline, the ZIP is kept locally for manual copying.
- **Local Switch import** — import a JKSV `.zip`, an extracted folder, or a raw `savedata.ini` (offline mode, no FTP required).
- **Automatic backups** — before every import, restore, export or any change to PC saves, a snapshot is created in `backups/PC_Backup_<timestamp>`. Downloaded and imported Switch ZIPs are kept in `backups/Switch/`.
- **Backup manager** — browse PC backups, see details (size, in-game day, number of settings), restore with an automatic safety backup of current saves, and delete old backups.
- **Automatic PC path detection** — Windows `%LOCALAPPDATA%\KeepDriving\savedata`, Linux Steam Proton (`compatdata/2756920/.../KeepDriving/savedata`), macOS. The path can also be set manually.
- **Zero dependencies** — only Python 3.10+ with Tkinter (all standard library).

---

## Requirements

**On PC:**
- Python 3.10+ with Tkinter (or a prebuilt executable from Releases).
  - Arch Linux: `sudo pacman -S tk`
  - Ubuntu/Debian: `sudo apt install python3-tk`
- Disable **Steam Cloud** for Keep Driving in Steam (Properties → General → Steam Cloud), otherwise Steam may overwrite synced saves with an older cloud copy.

**On Switch:**
- Modded console with homebrew.
- **JKSV** to create and restore Keep Driving backups.
- An **FTP server** (e.g. sys-ftpd / ftpd) for the FTP modes. Offline import/export still works without FTP.

---

## Running

```bash
python3 SaveSyncGUI.py
```

Or download `KeepDrivingSaveSync.exe` / `KeepDrivingSaveSync` from Releases.

Close the game before syncing — otherwise it may overwrite save files when exiting.

---

## How to use

### 1. Switch ➔ PC over FTP

1. On the Switch, launch the game, open **JKSV**, select **Keep Driving** and create a backup.
2. Start the FTP server on the Switch and note its IP and port (default 5000).
3. In the **Switch FTP Sync** section, enter the IP, port, profile and JKSV path (default `/JKSV/Keep Driving`). The path is auto-detected if left as-is.
4. Press **📥 Switch ➔ PC (FTP)**.
5. The utility will:
   - connect to FTP and pick the newest `.zip` containing `savedata.ini` (invalid archives are skipped);
   - keep a copy of the archive in `backups/Switch/`;
   - automatically back up current PC saves in `backups/`;
   - atomically write `savedata.ini`, `prev_savedata.ini` (kept in sync) and `settings.ini` into the PC saves folder.
6. Start the game on PC and load the save.

### 2. Local Switch import (offline)

1. Create a backup in JKSV and copy the `.zip` from `/JKSV/Keep Driving/` to your PC (or extract it, or take just `savedata.ini`).
2. In **Switch Save Import (Local File)**, press **📄 File** or **📁 Folder** and select the save.
3. Press **📥 Import Local Save ➔ PC**.
4. The save is validated, current PC saves are backed up, and the selected save is installed.

### 3. PC ➔ Switch

1. Make sure there is at least one Keep Driving backup in JKSV on the Switch (its metadata is reused as a template; a built-in JKSV metadata template is used as fallback).
2. Optionally start the FTP server on the Switch and fill in the FTP fields. If the console is offline, the ZIP is still created.
3. Press **📤 PC ➔ Switch (FTP)**.
4. The utility will:
   - validate the PC `savedata.ini` and create another automatic PC backup;
   - build a JKSV-compatible archive `Profile - YYYY-MM-DD_HH-MM-SS.zip` in `exports/` containing `.nx_save_meta.bin`, `savedata/savedata.ini` and `savedata/settings.ini`;
   - try to upload the archive into the JKSV folder on the Switch via FTP.
5. If FTP is unreachable, the utility shows the ZIP path — copy it manually to `/JKSV/Keep Driving/` on the SD card.
6. On the Switch open **JKSV → Keep Driving**, find the `Profile - date` backup, press **Restore** and launch the game.

> `prev_savedata.ini` is mirrored from the imported `savedata.ini` so the game's own fallback copy never rolls back to an older save.

---

## Backups

Everything is stored next to the program:

```
backups/
├── PC_Backup_2026-12-23_18-10-00/
│   ├── savedata.ini
│   ├── prev_savedata.ini
│   └── settings.ini
├── PC_Backup_2026-12-23_18-25-13/
└── Switch/
    └── sanchos - 2026-12-23_17-51-28.zip
exports/
└── sanchos - 2026-12-23_18-30-00.zip
```

- A backup is created automatically before every change to PC saves: Switch FTP import, local import, PC ➔ Switch export and backup restore.
- Restoring a backup first snapshots current saves, then replaces them with the selected backup.
- Individual backups can be deleted with **🗑 Delete Backup** (with confirmation).

---

## Settings (`config.json`)

Created next to the script/executable after the first settings save. Can be edited manually while the app is closed:

```json
{
    "switch_ip": "192.168.1.XXX",
    "ftp_port": 5000,
    "profile_name": "user",
    "jksv_folder": "/JKSV/Keep Driving",
    "pc_save_dir": "",
    "local_save_path": ""
}
```

- `switch_ip`, `ftp_port` — Switch FTP server address and port.
- `profile_name` — name used as the prefix of new Switch backup archives.
- `jksv_folder` — JKSV folder on the Switch; if missing, similar folders under `/JKSV` are discovered automatically.
- `pc_save_dir` — path to the PC `savedata` folder. Empty means auto-detect. Can be changed with **✏️ PC Folder**.
- `local_save_path` — last selected local Switch file/folder.

The `KD_PC_SAVE_DIR` environment variable has the highest priority and overrides the PC saves folder.

---

## License

MIT — see [LICENSE](LICENSE).

---

Made by Sanchos - https://sanchos.su
