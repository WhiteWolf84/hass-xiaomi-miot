"""The entities the H50 Pro vacuum adds next to the ones built from its spec.

They live in other platforms and leave their entity id to Home Assistant, so the
map camera has to find the vacuum's layer toggles through their unique ids.
"""
import json
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from homeassistant.const import CONF_DEVICE
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.translation import async_get_translations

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


@pytest.fixture
async def italian(hass, device, vacuum):
    """Every sub entity by its unique id, on an Italian Home Assistant."""
    hass.config.language = 'it'
    for category in ('entity', 'common'):
        await async_get_translations(hass, 'it', category, [DOMAIN])
    added = {}

    def add(entities, **kwargs):
        added.update({entity.unique_id.removeprefix(f'{vacuum.unique_id}-'): entity for entity in entities})

    device.entry.adders = dict.fromkeys(('button', 'number', 'select', 'sensor', 'switch', 'text', 'time'), add)
    for name in dir(vacuum):
        if re.fullmatch(r'_async_setup_\w+_(entities|sensors|toggles)', name):
            await getattr(vacuum, name)()
    return added


async def test_the_sub_entities_have_italian_names(italian, camera):
    english = json.loads(Path('custom_components/xiaomi_miot/translations/en.json').read_text())['entity']
    names = {key: entity.name for key, entity in italian.items()}

    assert len(names) > 40
    assert names['clean_room_1'] == 'Pulisci stanza: Living room'
    assert names['schedule_day_monday'] == 'Giorno programmato: lunedì'
    assert names['extra_cleaning_progress'] == 'Avanzamento pulizia'
    assert camera.name == 'Mappa'
    untranslated = set(names.values()) & {
        text['name'] for group in english.values() for text in group.values() if 'name' in text
    }
    assert untranslated == {'Area X1', 'Area Y1', 'Area X2', 'Area Y2'}  # the same word


async def test_a_zone_goes_to_the_robot_whatever_the_language(vacuum, italian):
    vacuum._async_write_zones = AsyncMock()
    zone_type = italian['zone_type']
    assert zone_type.translation_key == 'zone_type'
    zone_type._attr_current_option = 'wall'
    italian['zone_x2']._attr_native_value = 100

    for entity in italian.values():
        entity.async_write_ha_state = lambda: None
    await vacuum._async_add_zone()

    regions, walls = vacuum._async_write_zones.await_args.args
    assert (regions, walls) == ([], [{'wall_points': [0, 0, 100, 0]}])

    vacuum._zone_walls = walls
    to_remove = italian['zone_to_remove']
    assert to_remove.options == ['Muro virtuale #0']
    to_remove._attr_current_option = 'Muro virtuale #0'
    await vacuum._async_remove_zone()
    assert vacuum._async_write_zones.await_args.args == ([], [])


async def test_a_renamed_room_changes_the_name_of_its_entity(vacuum, italian):
    vacuum.async_call_action = AsyncMock(return_value=SimpleNamespace(is_success=True))
    text = italian['rename_room_1']
    text.async_write_ha_state = lambda: None

    await vacuum._make_rename_room_action(1, object())(text, 'Salotto')

    assert text.name == 'Rinomina stanza: Salotto'


async def test_a_refused_action_says_why_in_the_language_of_the_user(vacuum, italian):
    vacuum.async_call_action = AsyncMock(return_value=None)

    with pytest.raises(HomeAssistantError) as error:
        await vacuum._make_rename_room_action(1, object())(italian['rename_room_1'], 'Salotto')

    assert error.value.translation_key == 'room_rename_failed'
    assert error.value.translation_placeholders == {'reason': 'nessuna risposta'}
