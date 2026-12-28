from __future__ import annotations

import json
import re
from pathlib import Path

from tests.zh_strings import SOURCES, node_texts, sources

ROOT = Path(__file__).resolve().parents[1]
ZH = ROOT / "locales" / "zh"
SAME = {"ID", "JSON", "Lottie JSON", "A", "B"}


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _flat(d: dict, at: str = "") -> dict[str, str]:
    return {k: v for key, x in d.items() for k, v in (_flat(x, f"{at}{key}.") if isinstance(x, dict) else {f"{at}{key}": x}).items()}


def test_every_node_text_has_its_chinese():
    want, have = set(sources()), set(_flat(_read(ZH / "nodeDefs.json")))
    assert not sorted(want - have), "without a Chinese text"
    assert not sorted(have - want), "Chinese for something that is gone"


def test_the_chinese_was_written_for_the_english_of_today():
    then, now = _read(SOURCES), sources()
    assert sorted(k for k in now if then.get(k) != now[k]) == [], "the English changed after the Chinese was written"
    assert sorted(set(then) - set(now)) == []


def test_the_chinese_is_chinese_and_names_can_be_shown():
    for key, text in _flat(_read(ZH / "nodeDefs.json")).items():
        assert text in SAME or re.search(r"[\u4e00-\u9fff]", text), key
        if not key.endswith("tooltip"):
            assert not key.endswith("name") or not set("{}@|") & set(text), key


def test_a_unit_in_an_english_name_is_in_the_chinese_one():
    zh = _read(ZH / "nodeDefs.json")
    united = {(cls, key): name for cls, d in node_texts().items() for key, name in d["labels"].items() if name.endswith(")")}
    assert len(united) > 200
    assert not [at for at, name in united.items() if not zh[at[0]]["inputs"][at[1]]["name"].endswith("）")]


def test_every_category_has_its_chinese():
    named = _read(ZH / "main.json")["nodeCategories"]
    parts = {p for d in node_texts().values() for p in d["category"].split("/")} - {"Code2Video"}
    assert parts == set(named)
