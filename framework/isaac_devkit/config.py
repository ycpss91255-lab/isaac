import ipaddress
import keyword
import os
import re
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    sys.path.append(str(Path(__file__).resolve().parents[1] / "vendor" / "tomli"))
    import tomli as tomllib


REPO_ROOT = Path(__file__).resolve().parents[2]
ENGINES = ("newton", "physx")


def _string_list(value):
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def valid_io_plugin(value):
    if not isinstance(value, str):
        return False
    if value == "":
        return True
    module, separator, function = value.partition(":")
    return bool(separator) and all(
        part.isidentifier() and not keyword.iskeyword(part)
        for path in (module, function) for part in path.split(".")
    )


def _public_ip(value):
    if not isinstance(value, str):
        return False
    if re.fullmatch(r"[0-9.]+", value):
        try:
            ipaddress.IPv4Address(value)
        except ValueError:
            return False
        return True
    if value.lower() == "auto" and value != "auto":
        return False
    host = value.removesuffix(".")
    return len(host) <= 253 and all(
        re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
        for label in host.split(".")
    )


_PORT = ("an integer in 1..65535", lambda value: type(value) is int and 1 <= value <= 65535)
_SCHEMA = {
    "stream": {
        "public_ip": ("auto (lowercase), IPv4 or hostname", _public_ip),
        "serve_port": _PORT,
        "signal_port": _PORT,
        "media_port": _PORT,
        "ui": ("one of ui, scene", lambda value: value in ("ui", "scene")),
        "startup_timeout_s": ("a positive integer", lambda value: type(value) is int and value > 0),
    },
    "physics": {"engine": ("one of " + ", ".join(ENGINES), lambda value: value in ENGINES)},
    "models": {"search_path": ("a list of non-empty strings", lambda value: _string_list(value) and all(value))},
    "io": {"plugin": ("an empty string or module:function", valid_io_plugin)},
    "kit": {"extra_args": ("a list of strings", _string_list)},
}


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Settings:
    stream_public_ip: str
    stream_signal_port: int
    stream_media_port: int
    stream_serve_port: int
    stream_ui: str
    stream_startup_timeout_s: int
    physics_engine: str
    models_search_path: list[str]
    io_plugin: str
    io_source: str
    kit_extra_args: list[str]
    models_source: str

    def validate_model_paths(self, root=REPO_ROOT):
        for entry in self.models_search_path:
            if not (root / entry).is_dir():
                raise _invalid(self.models_source, "models.search_path", self.models_search_path,
                               f"existing directories (missing {entry!r})")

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


def _syntax_error(path, source, exc):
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
    field_rule = _SCHEMA.get(group, {}).get(name)
    rule = "valid TOML with unique keys"
    if field_rule:
        rule += f" ({field_rule[0]})"
    entry = "\n".join(lines[start:end]).strip()
    return _invalid(path, field, entry, f"{rule}: {exc}")


def _read_layer(path, *, defaults):
    try:
        source = path.read_text(encoding="utf-8")
        data = tomllib.loads(source)
    except tomllib.TOMLDecodeError as exc:
        raise _syntax_error(path, source, exc) from exc
    except (OSError, UnicodeError) as exc:
        raise ConfigError(f"{path}: expected a readable UTF-8 TOML file: {exc}") from exc

    layer = {}
    for section, entries in data.items():
        if section not in _SCHEMA:
            raise _invalid(path, section, entries, "a section named " + ", ".join(_SCHEMA))
        if not isinstance(entries, dict):
            raise _invalid(path, section, entries, f"a [{section}] table")
        fields = _SCHEMA[section]
        for key, value in entries.items():
            field = f"{section}.{key}"
            if key not in fields:
                raise _invalid(path, field, value, "a key named " + ", ".join(fields))
            expected, accepts = fields[key]
            if not accepts(value):
                raise _invalid(path, field, value, expected)
            layer[field] = value
    if defaults:
        for section, fields in _SCHEMA.items():
            for key, (expected, _) in fields.items():
                field = f"{section}.{key}"
                if field not in layer:
                    raise _invalid(path, field, "<missing>", expected)
    return layer


def _select_override(selected, env, root):
    if selected is not None:
        return selected
    if "ISAAC_CONFIG" in env:
        return env["ISAAC_CONFIG"]
    slots = {}
    for name in ("setup.toml", "setup.local.toml"):
        path = root / name
        if not path.exists():
            continue
        print(f"[config] read: {path}", file=sys.stderr)
        try:
            setup = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
            raise ConfigError(f"{path}: expected readable UTF-8 setup TOML: {exc}") from exc
        environment = setup.get("environment", {})
        if not isinstance(environment, dict):
            raise _invalid(path, "environment", environment, "an environment table")
        for slot, entry in environment.items():
            if re.fullmatch(r"env_\d+", slot):
                slots.pop(slot, None)
                slots[slot] = entry
    for entry in reversed(slots.values()):
        if isinstance(entry, str) and entry.startswith("ISAAC_CONFIG="):
            return entry.partition("=")[2]
    return None


def load_config(argv=None, environ=None, repo_root=None, *, check_model_paths=True) -> Settings:
    root = REPO_ROOT if repo_root is None else Path(repo_root).resolve()
    legacy = root / "config/host.yaml"
    if legacy.exists() or legacy.is_symlink():
        raise ConfigError(
            f"{legacy}: migrate settings to config/config.local.toml. "
            "Move top-level physics_engine to [physics] engine. The default engine is physx. "
            'Set engine = "newton" to use Newton. '
            "Under [stream], move network.public_ip to public_ip and livestream.ports.serve/signal/media "
            "to serve_port/signal_port/media_port. Move livestream.ui to ui. "
            "Set startup_timeout_s here to change the viewer timeout. "
            "livestream.ports.api was dropped. Move the legacy file aside after migration."
        )
    env = os.environ if environ is None else environ
    selected, _ = parse_config_arg(sys.argv[1:] if argv is None else argv)
    override = _select_override(selected, env, root)
    directory = root / "config"
    defaults = directory / "config.toml"
    local = directory / "config.local.toml"
    if override is not None:
        local = root / override
        if not local.is_file():
            raise _invalid(local, "--config/ISAAC_CONFIG", str(override), "an existing TOML file")

    values = _read_layer(defaults, defaults=True)
    io_source = models_source = defaults
    files = [defaults]
    if override is not None or local.exists() or local.is_symlink():
        layer = _read_layer(local, defaults=False)
        values.update(layer)
        files.append(local)
        if "io.plugin" in layer:
            io_source = local
        if "models.search_path" in layer:
            models_source = local
    print("[config] read: " + ", ".join(map(str, files)), file=sys.stderr)
    settings = Settings(**{key.replace(".", "_"): value for key, value in values.items()},
                        models_source=str(models_source), io_source=str(io_source))
    if check_model_paths:
        settings.validate_model_paths(root)
    return settings


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        _, rest = parse_config_arg(argv)
        if len(rest) != 2 or rest[0] != "get":
            raise ConfigError("usage: python -m isaac_devkit.config get <section.key> [--config FILE]")
        key = rest[1]
        section, _, name = key.partition(".")
        if name not in _SCHEMA.get(section, {}):
            allowed = [f"{s}.{k}" for s, fields in _SCHEMA.items() for k in fields]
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
