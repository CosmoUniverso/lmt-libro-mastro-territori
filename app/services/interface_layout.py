from copy import deepcopy
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from app.models import OperatorLayout
from app.services.audit import record_audit


ROLES = ("territory_light", "operator", "viewer", "territory_department", "congregation_admin")
ROLE_LABELS = {"territory_light": "Reparto Territori", "operator": "Operatore", "viewer": "Lettore",
               "territory_department": "Reparto Territori (tecnico)", "congregation_admin": "Amministratore"}
PAGES = {"/dashboard": "Sportello ordinari", "/dashboard?book=commercial": "Sportello commerciali",
         "/notifications": "Notifiche", "/circulation": "Percorrenza", "/availability": "Disponibilità"}
SECTIONS = {"quick": "Azioni rapide", "summary": "Riepilogo", "checkout": "Nuova assegnazione",
            "views": "Sportello e ricerca", "statistics": "Statistiche e notifiche", "overdue": "Avviso territori fuori oltre soglia"}
VIEWS = {"assigned": "Assegnati", "available": "Disponibili", "all": "Tutti"}
LOCAL = {"sort": "Ordinamento", "status": "Stato", "movement": "Storico", "zones": "Zone", "overdue": "Fuori oltre soglia"}
GLOBAL = {"query": "Ricerca globale", "status": "Stato globale", "zones": "Zone globali"}
NAVIGATION = {
    "ordinary": ("Ordinari", "/dashboard?book=ordinary"),
    "commercial": ("Commerciali", "/dashboard?book=commercial"),
    "catalog": ("Catalogo", "/catalogo"),
    "search": ("Ricerca", "/search"),
    "availability": ("Disponibilità", "/availability"),
    "circulation": ("Percorrenza", "/circulation"),
    "notifications": ("Notifiche", "/notifications"),
    "people": ("Fratelli", "/people"),
    "campaigns": ("Campagne", "/campaigns"),
    "maps": ("Mappe", "/maps"),
}
BOOKS = ("ordinary", "commercial")
ALLOWED_NAV = {
    "territory_light": BOOKS,
    "operator": BOOKS + ("people", "campaigns", "circulation", "notifications"),
    "viewer": BOOKS + ("catalog", "search", "availability", "circulation", "notifications"),
    "territory_department": BOOKS + ("catalog", "search", "availability", "circulation", "notifications", "maps", "people", "campaigns"),
    "congregation_admin": BOOKS + ("catalog", "search", "availability", "circulation", "notifications", "maps"),
}
SORTS = {f"{field}-{direction}": f"{label} · {caption}"
         for field, label, directions in (
             ("number", "Numero", ("Dal più piccolo", "Dal più grande")),
             ("zone", "Zona", ("A–Z", "Z–A")),
             ("out", "Data di uscita", ("Meno recente", "Più recente")),
             ("return", "Ultimo rientro", ("Meno recente", "Più recente")))
         for direction, caption in zip(("asc", "desc"), directions)}

DEFAULT = {
    "sections": list(SECTIONS), "visible_sections": ["quick", "summary", "checkout", "views", "statistics"],
    "views": list(VIEWS), "visible_views": list(VIEWS), "initial_view": "assigned", "home": "/dashboard",
    "global_filters": ["zones", "query"], "local_filters": {
        "assigned": ["sort", "movement", "zones"], "available": ["sort", "movement", "zones"],
        "all": ["sort", "status", "movement", "zones"],
    }, "sorts": {"assigned": "out-desc", "available": "return-asc", "all": "number-asc"},
}


def _validate_keys(values, choices, *, complete=False):
    unique = set(values)
    if len(unique) != len(values) or not unique <= choices.keys() or (complete and unique != choices.keys()):
        raise ValueError("Ordine o elementi non validi")


class Layout(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sections: list[str]
    visible_sections: list[str]
    views: list[str]
    visible_views: list[str]
    initial_view: str
    home: str
    global_filters: list[str]
    local_filters: dict[str, list[str]]
    sorts: dict[str, str]
    navigation: list[str] | None = None
    desk_mode: Literal["desk", "catalog"] | None = None
    desk_catalog: bool | None = None
    desk_addresses: bool | None = None
    desk_front: bool | None = None

    @model_validator(mode="after")
    def essential_paths(self):
        if self.desk_mode == "catalog" and self.desk_catalog is False:
            raise ValueError("Attiva il Catalogo prima di impostarlo come modalità iniziale")
        _validate_keys(self.sections, SECTIONS, complete=True)
        _validate_keys(self.visible_sections, SECTIONS)
        _validate_keys(self.views, VIEWS, complete=True)
        _validate_keys(self.visible_views, VIEWS)
        _validate_keys(self.global_filters, GLOBAL)
        if not {"checkout", "views"} <= set(self.visible_sections):
            raise ValueError("Sportello, ricerca e nuova assegnazione devono rimanere accessibili")
        if "all" not in self.visible_views and not {"assigned", "available"} <= set(self.visible_views):
            raise ValueError("Mantieni Tutti oppure entrambe le viste Assegnati e Disponibili")
        if self.initial_view not in self.visible_views or self.home not in PAGES:
            raise ValueError("Scegli una pagina e una vista iniziale accessibili")
        if self.local_filters.keys() != VIEWS.keys() or self.sorts.keys() != VIEWS.keys():
            raise ValueError("Configurazione delle viste incompleta")
        for view, filters in self.local_filters.items():
            _validate_keys(filters, LOCAL)
            if view != "all" and "status" in filters:
                raise ValueError("Il filtro Stato è disponibile nella vista Tutti")
        if any(value not in SORTS for value in self.sorts.values()):
            raise ValueError("Scegli un ordinamento valido")
        return self


def layout_role(user):
    if user.territory_light:
        return "territory_light"
    return next((role for role in reversed(ROLES) if user.has_role(role)), "viewer")


def default_layout(role):
    config = deepcopy(DEFAULT)
    if role == "territory_light":
        config.update({"sections": ["quick", "checkout", "views", "summary"],
                       "visible_sections": ["quick", "checkout", "views"], "initial_view": "all",
                       "global_filters": [],
                       "local_filters": {"assigned": ["sort", "zones"], "available": ["sort", "zones"],
                                         "all": ["sort", "status", "zones"]}})
    return config


def layout_options(role):
    if role == "territory_light":
        return ({key: SECTIONS[key] for key in ("quick", "checkout", "views", "summary")},
                {key: LOCAL[key] for key in ("sort", "status", "zones")},
                {key: GLOBAL[key] for key in ("zones", "query")},
                {key: PAGES[key] for key in ("/dashboard", "/dashboard?book=commercial")})
    return SECTIONS, LOCAL, GLOBAL, PAGES


def validate_layout(configuration, role):
    sections, local, global_filters, pages = layout_options(role)
    config = dict(configuration)
    _validate_keys(config["sections"], sections, complete=True)
    if role == "territory_light":
        if not {"quick", "checkout", "views"} <= set(config["visible_sections"]) or set(config["visible_views"]) != VIEWS.keys():
            raise ValueError("Reparto Territori mantiene le azioni rapide e tutte e tre le viste")
        if config["home"] not in pages:
            raise ValueError("La pagina iniziale deve essere lo sportello")
        # The common model validates known IDs and essential paths. Fill the missing
        # sections only for validation, then put back the role's real section order.
        config["sections"] = config["sections"] + [key for key in SECTIONS if key not in sections]
    result = Layout.model_validate(config).model_dump(exclude_none=True)
    _validate_keys(result["visible_sections"], sections)
    _validate_keys(result["global_filters"], global_filters)
    for filters in result["local_filters"].values():
        _validate_keys(filters, local)
    if "navigation" in result:
        _validate_keys(result["navigation"], dict.fromkeys(ALLOWED_NAV[role]))
        if not set(BOOKS) <= set(result["navigation"]):
            raise ValueError("Mantieni i collegamenti a Ordinari e Commerciali")
    result["sections"] = configuration["sections"]
    return result


def navigation_for(role, config=None):
    return (config or {}).get("navigation", ALLOWED_NAV[role])


def effective_layout(db, role):
    row = db.get(OperatorLayout, role)
    if row:
        try:
            return validate_layout(row.configuration, role)
        except (ValidationError, TypeError, KeyError, ValueError):
            pass
    return default_layout(role)


def save_layout(db, role, configuration, actor_id, *, reset=False):
    if role not in ROLES:
        raise ValueError("Ruolo non valido")
    config = validate_layout(configuration, role)
    before = effective_layout(db, role)
    dialect = db.get_bind().dialect.name
    if reset:
        existing = db.get(OperatorLayout, role)
        if existing:
            db.delete(existing)
    else:
        if dialect == "postgresql":
            from sqlalchemy.dialects.postgresql import insert
        else:
            from sqlalchemy.dialects.sqlite import insert
        statement = insert(OperatorLayout).values(role=role, configuration=config)
        db.execute(statement.on_conflict_do_update(index_elements=["role"], set_={"configuration": config}))
    record_audit(db, actor_user_id=actor_id, action="interface_layout.reset" if reset else "interface_layout.saved",
                 entity_type="interface_layout", entity_id=role, payload={"before": before, "after": config})
    db.commit()
