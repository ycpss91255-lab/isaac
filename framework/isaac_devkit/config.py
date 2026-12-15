import os
import re
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib


REPO_ROOT = Path(__file__).resolve().parents[2]
ENGINES = ("newton", "physx")


def _string_list(value):
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


_SCHEMAS = {
    "isaac": {
        "physics": {"engine": ("one of " + ", ".join(ENGINES), lambda value: value in ENGINES)},
        "models": {"search_path": ("a list of non-empty strings", lambda value: _string_list(value) and all(value))},
        "kit": {"extra_args": ("a list of strings", _string_list)},
    },
}


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Settings:
    physics_engine: str
    models_search_path: list[str]
    kit_extra_args: list[str]

    def model_roots(self, repo_root: Path = REPO_ROOT) -> list[Path]:
        root = repo_root.resolve()
        return [root / entry for entry in self.models_search_path]


def parse_config_arg(args) -> tuple[Path | None, list[str]]:
    selected = None
    rest = []
    tokens = iter(args)
    for token in tokens:
        if token == "--config":
            value = next(tokens, "")
        elif token.startswith("--config="):
            value = token.partition("=")[2]
        else:
            rest.append(token)
            continue
        if not value:
            raise ConfigError("--config requires a file path")
        selected = Path(value)
    return selected, rest


@contextmanager
def launch_arguments(argv=None):
    selected, rest = parse_config_arg(sys.argv[1:] if argv is None else argv)
    if selected is None:
        yield rest
        return
    previous = os.environ.get("ISAAC_CONFIG")
    original = sys.argv
    sys.argv = [original[0], *rest]
    os.environ["ISAAC_CONFIG"] = str(selected)
    try:
        yield rest
    finally:
        sys.argv = original
        if previous is None:
            os.environ.pop("ISAAC_CONFIG", None)
        else:
            os.environ["ISAAC_CONFIG"] = previous


def _invalid(path, key, value, expected):
    return ConfigError(f"{path}: {key} received {value!r}, expected {expected}")


def _syntax_error(path, source, exc, schema):
    lines = source.splitlines()
    match = re.search(r"at line (\d+)", str(exc))
    end = int(match[1]) if match else len(lines)
    section = ""
    key = ""
    start = 0
    for index, line in enumerate(lines[:end]):
        header = re.fullmatch(r"\s*\[([\w.-]+)\]\s*(?:#.*)?", line)
        assignment = re.match(r"\s*([\w.-]+)\s*=", line)
        if header:
            section, key, start = header[1], "", index
        elif assignment:
            key, start = assignment[1], index

    field = ".".join(filter(None, (section, key))) or "TOML"
    group, _, name = field.partition(".")
    field_rule = schema.get(group, {}).get(name)
    rule = "valid TOML with unique keys"
    if field_rule:
        rule += f" ({field_rule[0]})"
    entry = "\n".join(lines[start:end]).strip()
    return _invalid(path, field, entry, f"{rule}: {exc}")


def _read_layer(path, schema):
    try:
        source = path.read_text(encoding="utf-8")
        data = tomllib.loads(source)
    except tomllib.TOMLDecodeError as exc:
        raise _syntax_error(path, source, exc, schema) from exc
    except (OSError, UnicodeError) as exc:
        raise ConfigError(f"{path}: expected a readable UTF-8 TOML file: {exc}") from exc

    layer = {}
    for section, entries in data.items():
        if section not in schema:
            raise _invalid(path, section, entries, "a section named " + ", ".join(schema))
        if not isinstance(entries, dict):
            raise _invalid(path, section, entries, f"a [{section}] table")
        fields = schema[section]
        for key, value in entries.items():
            field = f"{section}.{key}"
            if key not in fields:
                raise _invalid(path, field, value, "a key named " + ", ".join(fields))
            expected, accepts = fields[key]
            if not accepts(value):
                raise _invalid(path, field, value, expected)
            layer[field] = value
    return layer


def _load_component(root, component, override):
    schema = _SCHEMAS[component]
    directory = root / "config" / component
    files = [directory / "config.toml"]
    local = directory / "config.local.toml"
    if override is not None:
        files.append(root / override)
    elif local.exists() or local.is_symlink():
        files.append(local)
    print("[config] read:", ", ".join(map(str, files)), file=sys.stderr)
    values = {}
    for path in files:
        values.update(_read_layer(path, schema))
    for section, fields in schema.items():
        for key, (expected, _) in fields.items():
            field = f"{section}.{key}"
            if field not in values:
                raise _invalid(", ".join(map(str, files)), field, "<missing>", expected)
    return values


def load_config(argv=None, environ=None, repo_root=None) -> Settings:
    root = REPO_ROOT if repo_root is None else Path(repo_root).resolve()
    env = os.environ if environ is None else environ
    selected, _ = parse_config_arg(sys.argv[1:] if argv is None else argv)
    values = _load_component(root, "isaac", selected if selected is not None else env.get("ISAAC_CONFIG"))
    for entry in values["models.search_path"]:
        if not (root / entry).exists():
            print(f"[config] warning: models.search_path entry {entry} does not exist", file=sys.stderr)
    return Settings(
        physics_engine=values["physics.engine"],
        models_search_path=values["models.search_path"],
        kit_extra_args=values["kit.extra_args"],
    )


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        _, rest = parse_config_arg(argv)
        if len(rest) != 2 or rest[0] != "get":
            raise ConfigError("usage: python -m isaac_devkit.config get <section.key> [--config FILE]")
        key = rest[1]
        section, _, name = key.partition(".")
        schema = _SCHEMAS["isaac"]
        if name not in schema.get(section, {}):
            allowed = [f"{s}.{k}" for s, fields in schema.items() for k in fields]
            raise ConfigError(f"unknown key {key!r}, expected one of {', '.join(allowed)}")
        value = getattr(load_config(argv), f"{section}_{name}")
        for item in value if isinstance(value, list) else [value]:
            print(item)
    except ConfigError as exc:
        print(f"ConfigError: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
