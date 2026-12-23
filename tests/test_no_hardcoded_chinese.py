"""Chinese belongs in the translations, not in what everybody gets to read."""
import ast
import re
from pathlib import Path

from custom_components.xiaomi_miot.core.translation_languages import TRANSLATION_LANGUAGES

ROOT = Path(__file__).parent.parent
COMPONENT = ROOT / 'custom_components' / 'xiaomi_miot'
HAN = re.compile(r'[\u3000-\u303f\u3400-\u9fff\uff00-\uffef]')
DICTIONARIES = {
    code: dic for code, dic in TRANSLATION_LANGUAGES.items()
    if len(code) == 2 and isinstance(dic, dict)
}

# What the XiaoAI speaker is told to do. It is spoken to in Chinese, and
# translating these would stop the commands from working.
VOICE_COMMANDS = {'播放', '播放音乐', '播放视频', '跟我说 ', '亮屏', '打开', '熄屏'}


def _strings(dic):
    for value in dic.values():
        if isinstance(value, dict):
            yield from _strings(value)
        elif isinstance(value, str):
            yield value


def test_the_code_only_speaks_chinese_to_the_speaker():
    found = {
        node.value
        for path in COMPONENT.rglob('*.py')
        if path.name != 'translation_languages.py'
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8')))
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and HAN.search(node.value)
    }
    assert found == VOICE_COMMANDS


def test_the_other_files_have_no_chinese():
    files = [
        COMPONENT / 'services.yaml', ROOT / 'README.md', ROOT / 'install.sh',
        *(ROOT / 'blueprints').rglob('*.yaml'),
    ]
    assert not [path.name for path in files if HAN.search(path.read_text(encoding='utf-8'))]


def test_only_the_chinese_dictionary_translates_to_chinese():
    assert {'it', 'en', 'zh', 'de'} <= set(DICTIONARIES)
    assert not {
        code: found for code, dic in DICTIONARIES.items()
        if code != 'zh' and (found := [text for text in _strings(dic) if HAN.search(text)])
    }


def test_italian_covers_the_chinese_values_devices_send():
    """A device may describe its values in Chinese; without a translation that
    is what the user reads."""
    italian = DICTIONARIES['it']
    missing = {
        (group, text)
        for group, entries in DICTIONARIES['en'].items()
        for text in entries
        if text not in italian.get(group, {})
    }
    assert not missing
