from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.models import Role, User
from app.services.assignments import checkout
from app.services.campaigns import create_campaign, create_tag
from app.services.catalog import create_person, create_territory, set_person_active
from app.services.users import create_user, set_user_active, set_user_roles


def test_assignment_can_store_campaign_and_tags(db, admin):
    campaign = create_campaign(db, name="Campagna speciale", description=None, starts_at=None, ends_at=None, actor_user_id=admin.id)
    tag = create_tag(db, name="Condomini", actor_user_id=admin.id)
    territory = create_territory(db, 20, None, admin.id)
    person = create_person(db, "Campagna Test", None, admin.id)
    assignment = checkout(
        db,
        territory_id=territory.id,
        person_id=person.id,
        copy_kinds=["physical", "digital"],
        checked_out_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        actor_user_id=admin.id,
        campaign_id=campaign.id,
        tag_ids=[tag.id],
    )
    assert assignment.campaign_id == campaign.id
    assert [item.name for item in assignment.tags] == ["Condomini"]


def test_last_active_admin_cannot_be_disabled_or_demoted(db, admin):
    with pytest.raises(ValueError, match="ultimo amministratore"):
        set_user_active(db, user_id=admin.id, active=False, actor_user_id=admin.id)
    with pytest.raises(ValueError, match="ultimo amministratore"):
        set_user_roles(db, user_id=admin.id, role_names=["viewer"], actor_user_id=admin.id)


def test_user_management_and_person_deactivation_guard(db, admin):
    user = create_user(
        db,
        username="reparto",
        password="password-molto-sicura",
        role_names=["territory_department"],
        actor_user_id=admin.id,
    )
    assert user.has_role("territory_department")
    territory = create_territory(db, 21, None, admin.id)
    person = create_person(db, "Persona Attiva", None, admin.id)
    checkout(
        db,
        territory_id=territory.id,
        person_id=person.id,
        copy_kinds=["physical"],
        checked_out_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        actor_user_id=admin.id,
    )
    with pytest.raises(ValueError, match="territori ancora fuori"):
        set_person_active(db, person_id=person.id, active=False, actor_user_id=admin.id)
