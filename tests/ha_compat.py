"""Let the test plugin run on a Home Assistant newer than the one it was made for.

`pytest-homeassistant-custom-component` can lag behind Home Assistant by months.
pytest.ini loads this module before the plugin, which imports names that have
moved since. Each part does nothing once the plugin has caught up.
"""
from homeassistant.components import logger
from homeassistant.components.logger import helpers as logger_helpers
from homeassistant.helpers.restore_state import RestoreStateData

if not hasattr(logger, '_clear_logger_overwrites'):
    logger._clear_logger_overwrites = logger_helpers._clear_logger_overwrites

if hasattr(RestoreStateData, 'async_get_stored_state'):
    _get_stored_state = RestoreStateData.async_get_stored_state

    def _async_get_stored_state(self, entity_id):
        # The plugin's mock_restore_cache still fills `last_states`.
        return getattr(self, 'last_states', {}).get(entity_id) or _get_stored_state(self, entity_id)

    RestoreStateData.async_get_stored_state = _async_get_stored_state
