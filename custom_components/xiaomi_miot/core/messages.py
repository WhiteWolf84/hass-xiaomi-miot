"""Every text of ours that somebody reads, in the language of Home Assistant.

The texts live in `translations/<language>.json`, next to the ones Home Assistant
looks up by itself. This module covers what it does not: notifications, hints
inside a form, and names and values that are composed here.

A language that lacks a text falls back to English, both in the cache of Home
Assistant and here, for when that cache is not loaded yet.
"""
import json
from pathlib import Path

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.translation import (
    async_get_cached_translations,
    async_get_translations,
)

# Not taken from .const, which imports the converters, which use this module.
DOMAIN = 'xiaomi_miot'

# Read while the module is imported, which Home Assistant does off the event loop.
ENGLISH = json.loads(
    (Path(__file__).parent.parent / 'translations' / 'en.json').read_text(encoding='utf-8')
)


def _text(hass: HomeAssistant | None, path: tuple, placeholders: dict) -> str:
    text = None
    if hass is not None:
        texts = async_get_cached_translations(hass, hass.config.language, path[0], DOMAIN)
        text = texts.get('.'.join(('component', DOMAIN, *path)))
    if not text:
        text = ENGLISH
        for key in path:
            text = text[key]
    return text.format(**placeholders)


def has_message(key: str) -> bool:
    return key in ENGLISH['common']


def localize(hass: HomeAssistant | None, key: str, **placeholders) -> str:
    """A text from the `common` section."""
    return _text(hass, ('common', key), placeholders)


def entity_name(hass: HomeAssistant | None, domain: str, key: str, **placeholders) -> str:
    """The name of an entity, from where Home Assistant would take it too."""
    return _text(hass, ('entity', domain, key, 'name'), placeholders)


async def async_load_messages(hass: HomeAssistant) -> None:
    """Load the texts for a flow, which can run before the integration is set up."""
    await async_get_translations(hass, hass.config.language, 'common', [DOMAIN])


def translated_error(key: str, error=HomeAssistantError, **placeholders) -> HomeAssistantError:
    """An error the frontend shows in the language of the user."""
    return error(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders={k: f'{v}' for k, v in placeholders.items()},
    )
