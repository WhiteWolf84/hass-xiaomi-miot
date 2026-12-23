"""The entities the H50 Pro vacuum adds next to the ones built from its spec.

They live in other platforms and leave their entity id to Home Assistant, so the
map camera has to find the vacuum's layer toggles through their unique ids.
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from homeassistant.const import CONF_DEVICE
from homeassistant.helpers import entity_registry as er

from custom_components.xiaomi_miot import DOMAIN
from custom_components.xiaomi_miot.camera import RobotMapCamera
from custom_components.xiaomi_miot.vacuum import MiotOv42glVacuumEntity

ROOMS = '{"rooms": [{"id": 1, "name": "Living room"}, {"id": 2, "name": "Kitchen"}]}'
VALUES = {'room_information': ROOMS, 'cleaning_progress': 42}


@pytest.fixture
def device(make_device, load_miot_spec):
    device = make_device(
        load_miot_spec('xiaomi.vacuum.ov42gl.json'),
        model='xiaomi.vacuum.ov42gl', customizes=None,
    )

    async def read(did=None, mapping=None, **kwargs):
        return [
            {**prop, 'code': 0, 'value': VALUES.get(key, '')}
            for key, prop in mapping.items()
        ]

    device.local = SimpleNamespace(async_get_properties_for_mapping=AsyncMock(side_effect=read))
    return device


@pytest.fixture
def vacuum(hass, device):
    entity = MiotOv42glVacuumEntity({CONF_DEVICE: device}, device.spec.get_service('vacuum'))
    entity.hass = hass
    yield entity
    entity._call_on_remove_callbacks()


@pytest.fixture
def camera(hass, device):
    entity = RobotMapCamera({CONF_DEVICE: device}, device.spec.get_service('vacuum'))
    entity.hass = hass
    return entity


async def test_every_group_of_sub_entities_is_created(device, vacuum):
    added = {}
    device.entry.adders = {
        domain: lambda entities, domain=domain, **kwargs: added.setdefault(domain, []).extend(entities)
        for domain in ('button', 'number', 'select', 'sensor', 'switch', 'text', 'time')
    }

    await vacuum._async_setup_room_entities()
    await vacuum._async_setup_zone_entities()
    await vacuum._async_setup_map_entities()
    await vacuum._async_setup_dnd_entities()
    await vacuum._async_setup_schedule_entities()
    await vacuum._async_setup_extra_sensors()
    await vacuum._async_setup_area_sweep_entities()
    await vacuum._async_setup_map_display_toggles()

    assert set(added) == set(device.entry.adders)
    entities = [entity for group in added.values() for entity in group]
    assert all(entity.entity_id is None for entity in entities)
    for group in added.values():
        unique_ids = [entity.unique_id for entity in group]
        assert len(set(unique_ids)) == len(unique_ids)
    # Their first values were read before any of them had an entity id to write to.
    values = {entity.name: entity.native_value for entity in added['sensor']}
    assert values['Cleaning Progress'] == 42
    names = {entity.name for entity in added['button']}
    assert {'Clean Room: Living room', 'Clean Room: Kitchen'} <= names


def test_the_map_camera_has_its_own_name_and_identity(vacuum, camera):
    assert camera.name == 'Map'
    assert camera.entity_id is None
    assert camera.unique_id == f'{vacuum.unique_id}-map'


@pytest.mark.parametrize(('state', 'shown'), [
    ('on', True), ('off', False), ('unavailable', True), (None, True),
])
async def test_the_camera_reads_a_renamed_layer_toggle(hass, device, vacuum, camera, state, shown):
    switches = []
    device.entry.adders = {'switch': lambda entities, **kwargs: switches.extend(entities)}
    await vacuum._async_setup_map_display_toggles()
    robot = next(entity for entity in switches if entity.unique_id.endswith('map_show_robot'))
    entry = er.async_get(hass).async_get_or_create(
        'switch', DOMAIN, robot.unique_id, suggested_object_id='renamed_by_the_user',
    )
    if state:
        hass.states.async_set(entry.entity_id, state)

    assert camera._toggle('map_show_robot') is shown


def test_the_camera_shows_layers_without_a_toggle(camera):
    assert camera._toggle('map_show_base') is True
