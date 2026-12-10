"""Keep Nandi's development workspace independent of the original Genie app."""
from contextlib import closing
from pathlib import Path

from .store import DevelopmentStore


def configure_workspace(database_path: Path, root: Path, partner: Path) -> DevelopmentStore:
    """Unregister other roots and pause their automation, retaining files and history."""
    store = DevelopmentStore(database_path, root, allowed_roots=(root, partner))
    if partner.is_dir():
        store.add_project(partner, "KamaSutra")
    allowed = {str(root.resolve()), str(partner.resolve())}
    with closing(store._connect()) as db:
        rows = db.execute("SELECT id, path FROM development_projects").fetchall()
        removed = [row["id"] for row in rows if row["path"] not in allowed]
        db.executemany("DELETE FROM development_projects WHERE id = ?", [(key,) for key in removed])
        db.execute("UPDATE development_projects SET name = 'Nandi' WHERE id = 'genie'")
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "development_tasks" in tables:
            db.execute("UPDATE development_tasks SET status='paused' WHERE project_id NOT IN "
                       "(SELECT id FROM development_projects) AND status NOT IN ('completed', 'cancelled')")
        if "git_backup_policies" in tables:
            for row in db.execute("SELECT id, root FROM git_backup_policies").fetchall():
                if str(Path(row["root"]).resolve()) not in allowed:
                    db.execute("UPDATE git_backup_policies SET enabled=0, pending_day='' WHERE id=?", (row["id"],))
        db.commit()
    return store
