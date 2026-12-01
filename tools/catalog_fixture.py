"""Read actual catalog values for source-real tests, independent of wording."""
from functools import lru_cache
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=1)
def catalog():
    return json.loads(subprocess.check_output(
        ["php", "-n", "-r", "require 'messages/loader.php';echo json_encode(achbotMessageCatalog(),JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);"],
        cwd=ROOT))


def message(name, **values):
    topic, key = name.split(".", 1)
    entry = catalog()[topic][key]
    if isinstance(entry, str):
        if values:
            raise ValueError("unexpected template values: " + name)
        return entry
    if set(values) != set(entry["parameters"]):
        raise ValueError("template values differ: " + name)
    import re
    return re.sub(r"\{([A-Za-z_0-9]+)\}", lambda m: str(values[m[1]]) if m[1] in values else m[0],
                  entry["text"])
