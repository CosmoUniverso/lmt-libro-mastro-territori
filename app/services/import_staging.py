"""Short-lived local import material, scoped to the authenticated tenant and actor."""
import json
import re
import secrets
import shutil
import time

from app.tenancy import tenant_data_root_for_session

LIFETIME = 45 * 60


def new_stage(db, actor_id, purpose):
    root = tenant_data_root_for_session(db).resolve() / "local_import_staging"
    root.mkdir(exist_ok=True, mode=0o700)
    now = time.time()
    for existing in root.iterdir():
        if (re.fullmatch("[0-9a-f]{32}", existing.name) and existing.is_dir() and not existing.is_symlink()
                and existing.stat().st_mtime < now - LIFETIME):
            shutil.rmtree(existing, ignore_errors=True)
    key = secrets.token_hex(16)
    path = root / key
    path.mkdir(mode=0o700)
    (path / "owner.json").write_text(json.dumps({"actor": actor_id, "purpose": purpose, "created": now}),
                                     encoding="utf-8")
    return key, path


def load_stage(db, actor_id, purpose, key):
    if not re.fullmatch("[0-9a-f]{32}", key):
        raise ValueError("Anteprima non valida")
    root = tenant_data_root_for_session(db).resolve() / "local_import_staging"
    path = root / key
    if path.resolve().parent != root or path.is_symlink():
        raise ValueError("Anteprima non valida")
    try:
        owner = json.loads((path / "owner.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("Anteprima scaduta: carica nuovamente il file") from exc
    if owner.get("actor") != actor_id or owner.get("purpose") != purpose or time.time() - owner["created"] > LIFETIME:
        raise ValueError("Anteprima scaduta o non autorizzata")
    return path
