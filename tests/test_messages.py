"""No text of ours is written in the code: all of them come from translations/*.json."""
import ast
import json
import re
from pathlib import Path
from string import Formatter
from unittest.mock import AsyncMock, Mock, patch

import pytest
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.translation import async_get_translations

from custom_components.xiaomi_miot import DOMAIN, config_flow
from custom_components.xiaomi_miot.config_flow import XiaomiMiotFlowHandler
from custom_components.xiaomi_miot.core.const import CLOUD_SERVERS
from custom_components.xiaomi_miot.core.converters import base_station_label, fault_label
from custom_components.xiaomi_miot.core.messages import (
    async_load_messages,
    entity_name,
    localize,
    translated_error,
)

ROOT = Path('custom_components/xiaomi_miot')
EN, IT = (
    json.loads((ROOT / f'translations/{lang}.json').read_text(encoding='utf-8')) for lang in ('en', 'it')
)
TREES = {path: ast.parse(path.read_text(encoding='utf-8')) for path in ROOT.rglob('*.py')}
CALLS = [node for tree in TREES.values() for node in ast.walk(tree) if isinstance(node, ast.Call)]


def _name(call):
    return getattr(call.func, 'id', None) or getattr(call.func, 'attr', None)


def _literals(names, position):
    return {
        call.args[position].value: {kw.arg for kw in call.keywords}
        for call in CALLS
        if _name(call) in names
        and len(call.args) > position
        and isinstance(call.args[position], ast.Constant)
    }


def _fields(text):
    return {field for _, field, _, _ in Formatter().parse(text) if field}


def test_every_message_in_the_code_exists_with_its_placeholders():
    used = _literals({'localize'}, 1)
    assert len(used) > 15
    for key, given in used.items():
        assert _fields(EN['common'][key]) == given, key


def test_every_error_in_the_code_exists_with_its_placeholders():
    used = _literals({'translated_error'}, 0)
    failed = {key: given | {'reason'} for key, given in _literals({'_failed'}, 0).items()}
    assert set(used) | set(failed) == set(EN['exceptions'])
    for key, given in (used | failed).items():
        assert _fields(EN['exceptions'][key]['message']) == given, key


def test_no_error_shown_to_the_user_is_written_in_the_code():
    raw = [
        ast.unparse(call)
        for call in CALLS
        if _name(call) in {'HomeAssistantError', 'ServiceValidationError'} and call.args
    ]
    assert not raw


@pytest.mark.parametrize('section', ['common', 'exceptions', 'entity', 'selector'])
def test_italian_keeps_the_placeholders(section):
    def flat(data, path=()):
        for key, value in data.items():
            if isinstance(value, dict):
                yield from flat(value, (*path, key))
            else:
                yield (*path, key), _fields(value)

    assert dict(flat(IT[section])) == dict(flat(EN[section]))


def test_every_choice_of_the_flow_has_a_label():
    options = {key: set(value['options']) for key, value in EN['selector'].items()}
    assert options['server_country'] == set(CLOUD_SERVERS)
    assert options['conn_mode'] == set(config_flow.CONN_MODES)

    source = (ROOT / 'config_flow.py').read_text(encoding='utf-8')
    lists = re.findall(r'bool2selects(?: = |\.extend\()\[(.*?)\]', source, re.S)
    assert options['bool2selects'] == {name for found in lists for name in re.findall(r"'(\w+)'", found)}

    fields = set(re.findall(r"'(\w+)': cv\.", source))
    assert not fields - set(EN['config']['step']['customizing']['data'])


async def test_messages_follow_the_language_of_home_assistant(hass):
    hass.config.language = 'it'
    await async_load_messages(hass)

    assert localize(hass, 'offline_title') == 'Dispositivi non raggiungibili'
    assert fault_label(hass, 0) == 'Nessun guasto'
    assert fault_label(hass, 7) == 'Guasto sconosciuto (codice 7)'
    assert base_station_label(hass, 3) == 'Lavaggio panni'
    assert base_station_label(hass, 9) == 'Modalità sconosciuta (9)'


async def test_a_language_without_the_messages_shows_english(hass):
    hass.config.language = 'pl'
    assert localize(hass, 'offline_title') == 'Devices offline'  # not loaded yet
    await async_load_messages(hass)
    assert localize(hass, 'offline_title') == 'Devices offline'
    assert entity_name(None, 'camera', 'map') == 'Map'


async def test_errors_carry_what_the_frontend_needs(hass):
    error = translated_error('number_not_step', ServiceValidationError, step=0.5)
    assert isinstance(error, ServiceValidationError)
    assert (error.translation_domain, error.translation_key) == (DOMAIN, 'number_not_step')
    assert error.translation_placeholders == {'step': '0.5'}
    hass.config.components.add(DOMAIN)
    await async_get_translations(hass, 'en', 'exceptions', [DOMAIN])
    assert str(error) == 'Number value does not match the native step (0.5)'


async def test_the_customizing_form_is_italian_and_stores_the_same_options(hass):
    hass.config.language = 'it'
    config_flow.init_integration_data(hass)
    flow = XiaomiMiotFlowHandler()
    flow.hass = hass
    flow.context = {'customizing_via': 'customizing_device'}
    flow.async_set_unique_id = AsyncMock(return_value=None)
    flow.async_create_entry = Mock(side_effect=lambda **kwargs: kwargs)

    with patch.object(config_flow, 'get_customize_via_model', return_value={'miot_local': True}):
        form = await flow.async_step_customizing({'model': 'test.plug.v1'})
    assert 'Serve aiuto?' in form['description_placeholders']['tip']
    submitted = form['data_schema']({'bool2selects': ['miot_cloud', 'reverse_state']})

    await flow.async_step_customizing(submitted)
    data = flow.async_create_entry.call_args.kwargs['data']
    assert flow.async_create_entry.call_args.kwargs['title'] == 'Xiaomi: Personalizzazioni'
    assert data['customizing_device']['test.plug.v1'] == {'miot_cloud': True, 'reverse_state': True}
