
from __future__ import annotations

import base64
import ftplib
import io
import os
import platform
import re
import shutil
import sys
import tempfile
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

APP_NAME = "Keep Driving Save Sync"
APP_VERSION = "1.0.0"


STEAM_APP_ID = "2756920"


SAVE_FILE = "savedata.ini"
PREV_SAVE_FILE = "prev_savedata.ini"
SETTINGS_FILE = "settings.ini"


PC_ONLY_FILES = {"steam_autocloud.vdf"}


META_FILE = ".nx_save_meta.bin"


DEFAULT_META_BYTES = base64.b64decode(
    "SktTVgEAQPQlcPUAAXBPRk4AAAAQiIBxB+lSh/sAAAAAAAAAAAEAAAAAQPQlcPUAAdjfK2s"
    "AAAAAAAAAAAAAAAIAAAAAAAAAAgAAAAD3LLbHIUMslQE="
)

LogFn = Optional[Callable[[str], None]]


class SaveSyncError(Exception):
    pass

def app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def default_config() -> dict:
    return {
        "switch_ip": "192.168.1.100",
        "ftp_port": 5000,
        "profile_name": "sanchos",
        "jksv_folder": "/JKSV/Keep Driving",
        "pc_save_dir": "",
        "local_save_path": "",
    }


def _expand_path(value: str, base_dir: str) -> str:
    value = os.path.expandvars(os.path.expanduser(value.strip()))
    if value and not os.path.isabs(value):
        value = os.path.abspath(os.path.join(base_dir, value))
    return value


def load_config(config_path: str) -> dict:
    cfg = default_config()
    if os.path.exists(config_path):
        import json

        try:
            with open(config_path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                cfg.update(data)
        except Exception:

            pass
    try:
        cfg["ftp_port"] = int(cfg.get("ftp_port") or 5000)
    except (TypeError, ValueError):
        cfg["ftp_port"] = 5000
    return cfg


def save_config(config_path: str, cfg: dict) -> None:
    import json

    with open(config_path, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=4, ensure_ascii=False)
        fh.write("\n")


def _candidate_pc_dirs() -> List[str]:
    system = platform.system()
    home = os.path.expanduser("~")
    candidates: List[str] = []

    if system == "Windows":
        local = os.environ.get("LOCALAPPDATA") or os.path.join(
            home, "AppData", "Local"
        )
        candidates.append(os.path.join(local, "KeepDriving", "savedata"))
    elif system == "Darwin":
        candidates.append(
            os.path.join(
                home, "Library", "Application Support", "KeepDriving", "savedata"
            )
        )
    else:

        steam_roots = [
            os.path.join(home, ".local", "share", "Steam"),
            os.path.join(home, ".steam", "steam"),
            os.path.join(home, ".var", "app", "com.valvesoftware.Steam", ".local", "share", "Steam"),
        ]
        for steam in steam_roots:
            pfx = os.path.join(
                steam,
                "steamapps",
                "compatdata",
                STEAM_APP_ID,
                "pfx",
                "drive_c",
                "users",
                "steamuser",
            )
            candidates.append(
                os.path.join(pfx, "AppData", "Local", "KeepDriving", "savedata")
            )
        candidates.append(
            os.path.join(home, ".wine", "drive_c", "users", "steamuser", "AppData", "Local", "KeepDriving", "savedata")
        )


    seen = set()
    result = []
    for path in candidates:
        norm = os.path.normpath(path)
        if norm not in seen:
            seen.add(norm)
            result.append(norm)
    return result


def resolve_pc_save_dir(cfg: dict, base_dir: str) -> str:
    env_path = os.environ.get("KD_PC_SAVE_DIR", "").strip()
    if env_path:
        return _expand_path(env_path, base_dir)

    configured = str(cfg.get("pc_save_dir") or "").strip()
    if configured:
        return _expand_path(configured, base_dir)

    candidates = _candidate_pc_dirs()
    for path in candidates:
        if os.path.isdir(path) and os.listdir(path):
            return path
    for path in candidates:
        if os.path.isdir(path):
            return path

    return candidates[0] if candidates else ""


def save_dir_info(pc_dir: str) -> dict:
    info = {
        "path": pc_dir,
        "exists": bool(pc_dir) and os.path.isdir(pc_dir),
        "has_save": False,
        "size": 0,
        "modified": None,
    }
    save_path = os.path.join(pc_dir, SAVE_FILE) if pc_dir else ""
    if save_path and os.path.isfile(save_path):
        info["has_save"] = True
        info["size"] = os.path.getsize(save_path)
        info["modified"] = datetime.fromtimestamp(os.path.getmtime(save_path))
    return info


@dataclass
class SaveSummary:
    size: int
    keys: int
    sections: List[str] = field(default_factory=list)
    progress: str = ""
    in_game_time: str = ""
    dest_current: str = ""


def summarize_savedata(data: bytes, label: str = "save") -> SaveSummary:
    if not data or len(data) < 32:
        raise SaveSyncError(f"{label}: file is too small or empty.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = data.decode("latin-1")
        except Exception as exc:
            raise SaveSyncError(f"{label}: could not read the file ({exc}).")

    if "[save]" not in text:
        raise SaveSyncError(
            f"{label}: no [save] section found. Is this really a Keep Driving save?"
        )
    if not re.search(r"^save_exists\s*=", text, re.MULTILINE):
        raise SaveSyncError(f"{label}: save_exists field not found.")

    keys = 0
    sections: List[str] = []
    values: Dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(";"):
            continue
        m = re.match(r"^\[([^\]]+)\]$", line)
        if m:
            sections.append(m.group(1))
            continue
        m = re.match(r'^([^=]+)="?(.*?)"?$', line)
        if m:
            key = m.group(1).strip()
            val = m.group(2)
            keys += 1

            values.setdefault(key, val)

    summary = SaveSummary(size=len(data), keys=keys, sections=sections)
    summary.dest_current = values.get("dest_current", "")
    test_value = values.get("test", "")
    if test_value:
        try:
            summary.in_game_time = f"{int(float(test_value))}"
        except ValueError:
            summary.in_game_time = test_value
    if summary.in_game_time:
        summary.progress = f"day {summary.in_game_time}"
    else:
        summary.progress = f"{keys} settings"
    return summary


ALLOWED_SAVE_NAMES = {SAVE_FILE, PREV_SAVE_FILE, SETTINGS_FILE}


def _safe_member_basename(name: str) -> str:
    return name.replace("\\", "/").rstrip("/").split("/")[-1]


def _pick_savedata_dir(names: Sequence[str]) -> Optional[str]:
    candidates = []
    for name in names:
        norm = name.replace("\\", "/")
        if norm.endswith("/"):
            continue
        if _safe_member_basename(norm) != SAVE_FILE:
            continue
        prefix = norm[: -len(SAVE_FILE)]
        depth = prefix.count("/")
        ends_with_savedata = prefix.rstrip("/").endswith("savedata")
        candidates.append((0 if ends_with_savedata else 1, depth, prefix))
    if not candidates:
        return None
    candidates.sort()
    return candidates[0][2]


def read_savedata_from_zip(source) -> Tuple[Dict[str, bytes], Optional[bytes]]:
    try:
        if isinstance(source, (bytes, bytearray)):
            zf = zipfile.ZipFile(io.BytesIO(source), "r")
        else:
            zf = zipfile.ZipFile(source, "r")
    except zipfile.BadZipFile as exc:
        raise SaveSyncError(f"Corrupted ZIP archive: {exc}")

    with zf:
        infos = zf.infolist()
        names = [info.filename.replace("\\", "/") for info in infos]
        prefix = _pick_savedata_dir(names)
        if prefix is None:
            raise SaveSyncError(
                "Archive does not contain savedata.ini. Is this really a Keep Driving JKSV backup?"
            )
        files: Dict[str, bytes] = {}
        meta: Optional[bytes] = None
        for info, norm in zip(infos, names):
            if info.is_dir():
                continue
            if norm == META_FILE:
                meta = zf.read(info)
                continue
            if not norm.startswith(prefix):
                continue
            rel = norm[len(prefix):]
            if "/" in rel or not rel:
                continue
            base = rel
            if base == META_FILE:
                meta = zf.read(info)
                continue
            if base in ALLOWED_SAVE_NAMES:
                files[base] = zf.read(info)
        if SAVE_FILE not in files:
            raise SaveSyncError("savedata.ini was not found in the archive.")
        if meta is None:
            try:
                meta = zf.read(META_FILE)
            except KeyError:
                pass
        return files, meta


def _locate_savedata_in_dir(folder: str) -> Optional[str]:
    direct = os.path.join(folder, SAVE_FILE)
    if os.path.isfile(direct):
        return folder
    found: List[Tuple[int, str]] = []
    for root, dirs, files in os.walk(folder):
        dirs.sort()
        if SAVE_FILE in files:
            depth = os.path.relpath(root, folder).count(os.sep)
            ends = os.path.basename(root).lower() == "savedata"
            found.append((0 if ends else 1, depth, root))
    if not found:
        return None
    found.sort()
    return found[0][2]


def read_savedata_from_dir(folder: str) -> Tuple[Dict[str, bytes], Optional[bytes]]:
    save_dir = _locate_savedata_in_dir(folder)
    if save_dir is None:
        raise SaveSyncError(
            "The selected folder has no savedata.ini. Choose an extracted JKSV backup."
        )
    files: Dict[str, bytes] = {}
    for name in os.listdir(save_dir):
        full = os.path.join(save_dir, name)
        if not os.path.isfile(full):
            continue
        if name in ALLOWED_SAVE_NAMES:
            with open(full, "rb") as fh:
                files[name] = fh.read()
    meta = None
    for candidate in (
        os.path.join(folder, META_FILE),
        os.path.join(save_dir, META_FILE),
    ):
        if os.path.isfile(candidate):
            with open(candidate, "rb") as fh:
                meta = fh.read()
            break
    if SAVE_FILE not in files:
        raise SaveSyncError("savedata.ini was not found.")
    return files, meta


@dataclass
class SwitchSave:
    files: Dict[str, bytes]
    meta: Optional[bytes]
    source: str
    kind: str


def load_switch_source(path: str) -> SwitchSave:
    path = os.path.expandvars(os.path.expanduser(path.strip()))
    if not path or not os.path.exists(path):
        raise SaveSyncError(f"Path not found: {path}")

    if os.path.isdir(path):
        files, meta = read_savedata_from_dir(path)
        kind = "folder"
    elif zipfile.is_zipfile(path):
        with open(path, "rb") as fh:
            raw = fh.read()
        files, meta = read_savedata_from_zip(raw)
        kind = "zip"
    else:
        name = os.path.basename(path)
        if name not in ALLOWED_SAVE_NAMES:
            raise SaveSyncError(
                "Unsupported file. Choose a JKSV .zip, an extracted folder, "
                "or a savedata.ini file."
            )
        if name != SAVE_FILE:
            raise SaveSyncError(
                "Choose savedata.ini (or a ZIP / folder). A settings.ini alone "
                "does not contain any progress."
            )
        with open(path, "rb") as fh:
            files = {name: fh.read()}
        meta = None
        kind = "file"

    summarize_savedata(files[SAVE_FILE], SAVE_FILE)
    return SwitchSave(files=files, meta=meta, source=path, kind=kind)


def find_template_meta(search_zips: Iterable[str]) -> Optional[bytes]:
    for path in search_zips:
        if not path or not os.path.isfile(path) or not zipfile.is_zipfile(path):
            continue
        try:
            with zipfile.ZipFile(path, "r") as zf:
                names = [n.replace("\\", "/") for n in zf.namelist()]
                candidates = [n for n in names if _safe_member_basename(n) == META_FILE]
                if candidates:
                    return zf.read(candidates[0])
        except Exception:
            continue
    return None


def _timestamp() -> str:
    return datetime.now().strftime("%Y-%m-%d_%H-%M-%S")


def _unique_path(parent: str, stem: str) -> str:
    candidate = os.path.join(parent, stem)
    counter = 2
    while os.path.exists(candidate):
        candidate = os.path.join(parent, f"{stem}_{counter}")
        counter += 1
    return candidate


def copies_dir_files(src: str) -> bool:
    if not src or not os.path.isdir(src):
        return False
    for _, _, files in os.walk(src):
        if files:
            return True
    return False


def create_pc_backup(
    pc_dir: str,
    backups_dir: str,
    prefix: str = "PC_Backup",
    log: LogFn = None,
) -> Optional[str]:
    if not copies_dir_files(pc_dir):
        return None
    os.makedirs(backups_dir, exist_ok=True)
    target = _unique_path(backups_dir, f"{prefix}_{_timestamp()}")
    shutil.copytree(pc_dir, target)
    if log:
        log(f"Backup saved: {os.path.basename(target)}")
    return target


def list_pc_backups(backups_dir: str) -> List[str]:
    if not os.path.isdir(backups_dir):
        return []
    names = [
        name
        for name in os.listdir(backups_dir)
        if name.startswith("PC_Backup_")
        and os.path.isdir(os.path.join(backups_dir, name))
    ]
    names.sort(reverse=True)
    return names


def _atomic_write(target: str, data: bytes) -> None:
    directory = os.path.dirname(target)
    os.makedirs(directory, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".kdsync_", dir=directory)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, target)
    except BaseException:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise


def deploy_to_pc(
    files: Dict[str, bytes],
    pc_dir: str,
    backups_dir: str,
    log: LogFn = None,
) -> Optional[str]:
    if SAVE_FILE not in files:
        raise SaveSyncError("The selected save has no savedata.ini.")
    summarize_savedata(files[SAVE_FILE], SAVE_FILE)
    if not pc_dir:
        raise SaveSyncError("PC saves folder not found.")

    backup_path = create_pc_backup(pc_dir, backups_dir, log=log)
    if backup_path and log:
        log(f"Current PC saves backed up before changes.")

    os.makedirs(pc_dir, exist_ok=True)
    clean_files = {
        name: data
        for name, data in files.items()
        if name in ALLOWED_SAVE_NAMES and not name.startswith(".")
    }
    for name, data in sorted(clean_files.items()):
        _atomic_write(os.path.join(pc_dir, name), data)
        if log:
            log(f"Wrote: {name} ({len(data):,} bytes)".replace(",", " "))

    save_data = clean_files[SAVE_FILE]
    _atomic_write(os.path.join(pc_dir, PREV_SAVE_FILE), save_data)
    if log:
        log(f"Wrote: {PREV_SAVE_FILE} (copy of savedata.ini)")
    return backup_path


def restore_pc_backup(
    backup_name: str,
    backups_dir: str,
    pc_dir: str,
    log: LogFn = None,
) -> Optional[str]:
    source = os.path.join(backups_dir, backup_name)
    if not os.path.isdir(source):
        raise SaveSyncError(f"Backup not found: {backup_name}")
    if not os.path.isfile(os.path.join(source, SAVE_FILE)):
        raise SaveSyncError("Backup has no savedata.ini; restore cancelled.")
    if not pc_dir:
        raise SaveSyncError("PC saves folder not found.")

    pre_backup = create_pc_backup(pc_dir, backups_dir, log=log)

    os.makedirs(pc_dir, exist_ok=True)

    for entry in os.listdir(pc_dir):
        full = os.path.join(pc_dir, entry)
        if os.path.isdir(full) and not os.path.islink(full):
            shutil.rmtree(full)
        else:
            os.remove(full)
    for entry in os.listdir(source):
        src = os.path.join(source, entry)
        dst = os.path.join(pc_dir, entry)
        if os.path.isdir(src):
            shutil.copytree(src, dst)
        else:
            shutil.copy2(src, dst)
    if log:
        log(f"Restored backup: {backup_name}")
    return pre_backup


def switch_backups_dir(backups_dir: str) -> str:
    return os.path.join(backups_dir, "Switch")


def save_switch_archive(source_path: str, backups_dir: str) -> Optional[str]:
    if not source_path or not os.path.isfile(source_path):
        return None
    if not zipfile.is_zipfile(source_path):
        return None
    target_dir = switch_backups_dir(backups_dir)
    os.makedirs(target_dir, exist_ok=True)
    base = os.path.basename(source_path)
    target = os.path.join(target_dir, base)
    if os.path.abspath(source_path) == os.path.abspath(target):
        return target
    if os.path.exists(target):
        stem, ext = os.path.splitext(base)
        target = _unique_path(target_dir, f"{stem}_{_timestamp()}{ext}")
    shutil.copy2(source_path, target)
    return target


def _unique_file(parent: str, filename: str) -> str:
    stem, ext = os.path.splitext(filename)
    candidate = os.path.join(parent, filename)
    counter = 2
    while os.path.exists(candidate):
        candidate = os.path.join(parent, f"{stem}_{counter}{ext}")
        counter += 1
    return candidate


def save_switch_bytes(data: bytes, filename: str, backups_dir: str) -> Optional[str]:
    if not data or not zipfile.is_zipfile(io.BytesIO(data)):
        return None
    target_dir = switch_backups_dir(backups_dir)
    os.makedirs(target_dir, exist_ok=True)
    safe = os.path.basename(filename.replace("\\", "/")) or "switch_backup.zip"
    if not safe.lower().endswith(".zip"):
        safe += ".zip"
    target = _unique_file(target_dir, safe)
    with open(target, "wb") as fh:
        fh.write(data)
    return target


def list_switch_backup_zips(backups_dir: str) -> List[str]:
    folder = switch_backups_dir(backups_dir)
    if not os.path.isdir(folder):
        return []
    zips = [
        os.path.join(folder, name)
        for name in os.listdir(folder)
        if name.lower().endswith(".zip")
        and os.path.isfile(os.path.join(folder, name))
    ]
    zips.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    return zips


def read_pc_files(pc_dir: str) -> Dict[str, bytes]:
    files: Dict[str, bytes] = {}
    save_path = os.path.join(pc_dir, SAVE_FILE)
    if not os.path.isfile(save_path):
        raise SaveSyncError(
            "PC save not found: " + save_path + "\n"
            "Run the game at least once or choose the saves folder manually."
        )
    for name in (SAVE_FILE, SETTINGS_FILE):
        path = os.path.join(pc_dir, name)
        if os.path.isfile(path):
            with open(path, "rb") as fh:
                files[name] = fh.read()
    summarize_savedata(files[SAVE_FILE], SAVE_FILE)
    return files


def build_switch_zip(
    files: Dict[str, bytes],
    meta_bytes: Optional[bytes] = None,
    date_time: Optional[Tuple[int, ...]] = None,
) -> bytes:
    if SAVE_FILE not in files:
        raise SaveSyncError("Nothing to export: savedata.ini is missing.")
    summarize_savedata(files[SAVE_FILE], SAVE_FILE)
    if date_time is None:
        now = datetime.now()
        date_time = (now.year, now.month, now.day, now.hour, now.minute, now.second)
    meta = meta_bytes or DEFAULT_META_BYTES

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zi = zipfile.ZipInfo(META_FILE, date_time=date_time)
        zi.compress_type = zipfile.ZIP_DEFLATED
        zf.writestr(zi, meta)

        zi = zipfile.ZipInfo("savedata/", date_time=date_time)
        zi.compress_type = zipfile.ZIP_STORED
        zf.writestr(zi, b"")

        for name in (SAVE_FILE, SETTINGS_FILE):
            if name not in files:
                continue
            zi = zipfile.ZipInfo(f"savedata/{name}", date_time=date_time)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(zi, files[name])
    return out.getvalue()


def export_zip_name(profile: str, timestamp: Optional[datetime] = None) -> str:
    profile = re.sub(r'[\\/:*?"<>|\r\n]+', "_", (profile or "user").strip()) or "user"
    timestamp = timestamp or datetime.now()
    return f"{profile} - {timestamp.strftime('%Y-%m-%d_%H-%M-%S')}.zip"


def write_export(
    files: Dict[str, bytes],
    profile: str,
    exports_dir: str,
    template_zips: Iterable[str] = (),
    backups_dir: Optional[str] = None,
    log: LogFn = None,
) -> str:
    meta = find_template_meta(template_zips)
    if meta is None:
        meta = DEFAULT_META_BYTES
        if log:
            log("JKSV metadata not found, using built-in template.")
    elif log:
        log("JKSV metadata taken from the latest Switch backup.")
    data = build_switch_zip(files, meta_bytes=meta)
    os.makedirs(exports_dir, exist_ok=True)
    name = export_zip_name(profile)
    path = os.path.join(exports_dir, name)
    if os.path.exists(path):
        path = _unique_path(exports_dir, os.path.splitext(name)[0]) + ".zip"
    with open(path, "wb") as fh:
        fh.write(data)
    if log:
        log(f"Switch ZIP created: {os.path.basename(path)} ({len(data):,} bytes)".replace(",", " "))
    return path


def find_jksv_dir(ftp: ftplib.FTP, configured: str = "") -> str:
    candidates: List[str] = []
    configured = (configured or "").strip()
    if configured:
        norm = "/" + configured.strip("/")
        candidates.append(norm)
        if not configured.lower().startswith("/jksv"):
            candidates.append("/JKSV/" + configured.strip("/"))
    candidates += [
        "/JKSV/Keep Driving",
        "/JKSV/KeepDriving",
        "/JKSV/Keep driving",
        "/JKSV/Keep_Driving",
    ]

    tried = set()
    for cand in candidates:
        if cand.lower() in tried:
            continue
        tried.add(cand.lower())
        try:
            ftp.cwd(cand)
            return ftp.pwd()
        except Exception:
            continue


    for base in ("/JKSV", "/"):
        try:
            ftp.cwd(base)
            entries = []
            for entry in ftp.nlst():
                name = _safe_member_basename(entry)
                if name and name not in (".", ".."):
                    entries.append(name)
            for name in entries:
                low = name.lower()
                if "keep" in low and "driv" in low:
                    path = (base.rstrip("/") + "/" + name) or "/" + name
                    try:
                        ftp.cwd(path)
                        return path
                    except Exception:
                        continue

            if any(n.lower().endswith(".zip") for n in entries):
                return ftp.pwd()
        except Exception:
            continue

    raise SaveSyncError(
        "Could not find the Keep Driving folder in /JKSV on the Switch. "
        "Check the JKSV SD Path setting."
    )


def list_zips_with_time(ftp: ftplib.FTP) -> List[Tuple[float, str]]:
    names = set()
    try:
        listing = ftp.nlst()
    except Exception:
        listing = []
    for entry in listing:
        base = _safe_member_basename(entry)
        if base and base.lower().endswith(".zip"):
            names.add(base)

    result: List[Tuple[float, str]] = []
    for name in names:
        ts = 0.0
        try:
            resp = ftp.sendcmd(f"MDTM {name}")
            digits = resp.split()[-1][:14]
            dt = datetime.strptime(digits, "%Y%m%d%H%M%S")
            if dt.year < 2000:
                raise ValueError("invalid time")
            ts = dt.timestamp()
        except Exception:
            ts = 0.0
            m = re.search(
                r"(\d{4})-(\d{2})-(\d{2})[ _-](\d{2})[-:_](\d{2})[-:_](\d{2})", name
            )
            if m:
                try:
                    ts = datetime(*[int(x) for x in m.groups()]).timestamp()
                except Exception:
                    ts = 0.0
        result.append((ts, name))
    result.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return result


def download_latest_valid_zip(
    ftp: ftplib.FTP, log: LogFn = None
) -> Tuple[str, bytes]:
    candidates = list_zips_with_time(ftp)
    if not candidates:
        raise SaveSyncError(f"No JKSV .zip backups found in {ftp.pwd()}.")
    last_err: Optional[Exception] = None
    for _, name in candidates:
        if log:
            log(f"Checking backup: {name}")
        try:
            buf = io.BytesIO()
            ftp.retrbinary(f"RETR {name}", buf.write)
            data = buf.getvalue()
            read_savedata_from_zip(data)
            return name, data
        except Exception as exc:
            last_err = exc
            if log:
                log(f"  Skipping {name}: {exc}")
    raise SaveSyncError(
        f"No valid Keep Driving backup (zip with savedata.ini) found. {last_err or ''}".strip()
    )


def upload_zip(ftp: ftplib.FTP, directory: str, name: str, data: bytes) -> None:
    ftp.cwd(directory)
    ftp.storbinary(f"STOR {name}", io.BytesIO(data))


def fetch_latest_from_switch(
    ip: str,
    port: int,
    jksv_folder: str = "",
    timeout: int = 10,
    log: LogFn = None,
) -> Tuple[str, bytes, str]:
    ftp = ftplib.FTP()
    try:
        if log:
            log(f"Connecting to Switch FTP {ip}:{port}...")
        ftp.connect(ip, int(port), timeout=timeout)
        ftp.login()
        folder = find_jksv_dir(ftp, jksv_folder)
        if log:
            log(f"JKSV folder: {folder}")
        name, data = download_latest_valid_zip(ftp, log=log)
        return name, data, folder
    except SaveSyncError:
        raise
    except Exception as exc:
        raise SaveSyncError(f"FTP error: {exc}")
    finally:
        try:
            ftp.quit()
        except Exception:
            try:
                ftp.close()
            except Exception:
                pass


def upload_zip_to_switch(
    ip: str,
    port: int,
    name: str,
    data: bytes,
    jksv_folder: str = "",
    timeout: int = 10,
    log: LogFn = None,
) -> str:
    ftp = ftplib.FTP()
    try:
        if log:
            log(f"Connecting to Switch FTP {ip}:{port}...")
        ftp.connect(ip, int(port), timeout=timeout)
        ftp.login()
        folder = find_jksv_dir(ftp, jksv_folder)
        if log:
            log(f"Uploading {name} to {folder}...")
        upload_zip(ftp, folder, name, data)
        return folder
    except SaveSyncError:
        raise
    except Exception as exc:
        raise SaveSyncError(f"FTP error: {exc}")
    finally:
        try:
            ftp.quit()
        except Exception:
            try:
                ftp.close()
            except Exception:
                pass
