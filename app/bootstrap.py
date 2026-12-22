from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Role
from app.services.territory_zones import seed_territory_zones


DEFAULT_ROLES = {
    "admin": "Ruolo amministratore storico (compatibilità)",
    "congregation_admin": "Amministrazione completa della congregazione",
    "territory_department": "Reparto Territori e notifiche",
    "territory_light": "Reparto Territori · consegna e rientro",
    "operator": "Uscite e rientri",
    "viewer": "Sola consultazione",
}


def seed_roles(db: Session) -> None:
    for name, description in DEFAULT_ROLES.items():
        if not db.scalar(select(Role).where(Role.name == name)):
            db.add(Role(name=name, description=description))
    db.commit()


def seed_defaults(db: Session) -> None:
    seed_roles(db)
    seed_territory_zones(db)
