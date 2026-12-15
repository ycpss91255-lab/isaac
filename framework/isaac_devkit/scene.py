import math
import os
import re
from functools import cache
from pathlib import Path
from typing import NamedTuple, Optional


class SpawnSpec(NamedTuple):
    prim_path: str
    kind: str
    kwargs: dict
    translation: tuple
    orientation: tuple
    mobility: Optional[str]


def load_scene(path, repo_root):
    import yaml

    p = Path(path).expanduser().resolve()
    if not p.exists():
        raise FileNotFoundError(f"scene config not found: {p}")
    with p.open() as f:
        scene = yaml.safe_load(f)
    _validate_scene(scene, source=str(p))
    return scene


def _reject_sensor_configs(scene):
    if (
        "sensors" in scene
        or "sensors" in scene.get("robot", {})
        or any("sensors" in obj for obj in scene.get("objects", []))
    ):
        raise ValueError(
            "sensors must come from USD. Define them in the model's TOML before conversion."
        )


def _validate_scene(scene, source):
    _reject_sensor_configs(scene)
    for key in scene:
        _reject_material_key(key)
    if "robot" not in scene:
        raise ValueError(f"{source}: missing 'robot' section")

    robot = scene["robot"]
    for key in robot:
        _reject_material_key(key)
    if "model" not in robot:
        raise ValueError(f"{source}: robot needs 'model'")
    if "pose" not in robot:
        raise ValueError(f"{source}: robot needs 'pose'")

    _spawn_options(robot.get("spawn_overrides", {}), "usd")
    environment = scene.get("environment") or {}
    for key in environment:
        _reject_material_key(key)
    _ground_options(environment)
    light = environment.get("light")
    if isinstance(light, dict):
        for key in light:
            _reject_material_key(key)
        _spawn_options(light.get("spawn_overrides", {}), "light")

    for i, obj in enumerate(scene.get("objects", [])):
        if "model" not in obj:
            raise ValueError(f"{source}: objects[{i}] needs 'model'")
        if "pose" not in obj:
            raise ValueError(f"{source}: objects[{i}] needs 'pose'")
        for key in obj:
            _reject_material_key(key)
        _spawn_options(obj.get("spawn_overrides", {}), "usd")


def _model_search_roots(repo_root):
    from isaac_devkit.config import load_config

    return load_config(repo_root=repo_root).model_roots(Path(repo_root))


def _resolve_package_uri(uri, roots):
    stripped = uri[len("package://"):]
    pkg, _, rel = stripped.partition("/")
    if not pkg or not rel:
        raise FileNotFoundError(
            f"malformed package URI: '{uri}' "
            "(expected package://<package>/<path>)"
        )

    for root in roots:
        pkg_dir = root / pkg
        if (pkg_dir / "package.xml").is_file():
            candidate = pkg_dir / rel
            if candidate.exists():
                return candidate

    searched = ", ".join(str(r) for r in roots)
    raise FileNotFoundError(
        f"model not found: package '{pkg}' (from '{uri}') not resolved "
        f"under any search root (searched: {searched})"
    )


def resolve_model_path(model_rel, repo_root):
    return _resolve_model_path(model_rel, lambda: _model_search_roots(repo_root))


def _resolve_model_path(model_rel, get_roots):
    model_rel = str(model_rel)
    if _is_remote_uri(model_rel):
        return model_rel

    if os.path.isabs(model_rel):
        p = Path(model_rel)
        if p.exists():
            return p
        raise FileNotFoundError(f"model not found: {p}")

    roots = get_roots()

    if model_rel.startswith("package://"):
        return _resolve_package_uri(model_rel, roots)

    for root in roots:
        candidate = root / model_rel
        if candidate.exists():
            return candidate

    searched = ", ".join(str(r) for r in roots)
    raise FileNotFoundError(
        f"model not found: '{model_rel}' not in any search root "
        f"(searched: {searched})"
    )


def generate_instances(entry):
    count = entry.get("count", 1)
    spacing = entry.get("spacing", [0, 0, 0])
    base_xyz = list(entry["pose"]["xyz"])
    rpy = entry["pose"]["rpy"]
    variant = entry.get("variant")
    model = entry["model"]

    instances = []
    for i in range(count):
        xyz = [
            base_xyz[0] + spacing[0] * i,
            base_xyz[1] + spacing[1] * i,
            base_xyz[2] + spacing[2] * i,
        ]
        inst = {
            "model": model,
            "pose": {"xyz": xyz, "rpy": list(rpy)},
        }
        if variant is not None:
            inst["variant"] = variant
        for key in ("mobility", "spawn_overrides"):
            if key in entry:
                inst[key] = entry[key]
        instances.append(inst)
    return instances


def rpy_to_quat(rpy_deg):
    roll, pitch, yaw = (math.radians(float(a)) for a in rpy_deg)
    cr, sr = math.cos(roll / 2.0), math.sin(roll / 2.0)
    cp, sp = math.cos(pitch / 2.0), math.sin(pitch / 2.0)
    cy, sy = math.cos(yaw / 2.0), math.sin(yaw / 2.0)

    w = cr * cp * cy + sr * sp * sy
    x = sr * cp * cy - cr * sp * sy
    y = cr * sp * cy + sr * cp * sy
    z = cr * cp * sy - sr * sp * cy
    return (w, x, y, z)


def _usd_spec(prim_path, entry, usd_abs, mobility=None):
    pose = entry["pose"]
    kwargs = {"usd_path": str(usd_abs)}

    variant = entry.get("variant")
    if variant is not None:
        if not isinstance(variant, dict) or not all(
            isinstance(name, str) and isinstance(selection, str)
            for name, selection in variant.items()
        ):
            raise ValueError(
                f"{prim_path}: YAML 'variant' must be a mapping of USD variant set names "
                "to selections (both strings)"
            )
        kwargs["variants"] = list(variant.items())

    kwargs.update(_spawn_options(entry.get("spawn_overrides", {}), "usd"))

    return SpawnSpec(
        prim_path=prim_path,
        kind="usd",
        kwargs=kwargs,
        translation=tuple(float(c) for c in pose["xyz"]),
        orientation=rpy_to_quat(pose["rpy"]),
        mobility=mobility,
    )


def _is_remote_uri(value):
    return not value.startswith("package://") and bool(re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", value))


def to_spawn_specs(scene, repo_root):
    @cache
    def get_roots():
        return _model_search_roots(repo_root)

    specs = []

    environment = scene.get("environment", {}) or {}
    ground_kwargs = _ground_options(environment)
    if environment.get("ground_plane"):
        usd_path = ground_kwargs["usd_path"]
        ground_kwargs["usd_path"] = str(_resolve_model_path(usd_path, get_roots))
        specs.append(
            SpawnSpec(
                prim_path="/World/ground",
                kind="ground_plane",
                kwargs=ground_kwargs,
                translation=(0.0, 0.0, 0.0),
                orientation=(1.0, 0.0, 0.0, 0.0),
                mobility=None,
            )
        )

    light = environment.get("light")
    light_kwargs = {}
    if isinstance(light, dict):
        for key in ("intensity", "color", "angle"):
            if key in light:
                light_kwargs[key] = light[key]
        light_kwargs.update(_spawn_options(light.get("spawn_overrides", {}), "light"))
    else:
        light_kwargs = {"intensity": 3000.0}
    specs.append(
        SpawnSpec(
            prim_path="/World/light",
            kind="distant_light",
            kwargs=light_kwargs,
            translation=(0.0, 0.0, 10.0),
            orientation=(1.0, 0.0, 0.0, 0.0),
            mobility=None,
        )
    )

    robot = scene["robot"]
    robot_usd = _resolve_model_path(robot["model"], get_roots)
    specs.append(_usd_spec("/World/Robot", robot, robot_usd))

    for idx, obj_entry in enumerate(scene.get("objects", [])):
        instances = generate_instances(obj_entry)
        for inst_idx, inst in enumerate(instances):
            obj_usd = _resolve_model_path(inst["model"], get_roots)
            prim_name = re.sub(r"[^A-Za-z0-9_]", "_", Path(inst["model"]).stem)
            if prim_name[:1].isdigit():
                prim_name = f"_{prim_name}"
            prim_path = f"/World/Objects/{prim_name}_{idx}_{inst_idx}"
            specs.append(
                _usd_spec(
                    prim_path,
                    inst,
                    obj_usd,
                    mobility=inst.get("mobility"),
                )
            )

    return specs


_SHARED_SPAWN_OPTIONS = {"visible", "labels", "taxonomy"}
_SPAWN_OPTIONS = {
    "usd": {"scales"},
    "light": {"angles", "colors", "intensities"},
    "ground": {"usd_path"},
}


def _ground_options(environment):
    options = environment.get("ground_overrides", {})
    if environment.get("ground_plane") and isinstance(options, dict):
        path = options.get("usd_path")
        if not isinstance(path, str) or not path.strip():
            raise ValueError(
                "environment.ground_overrides.usd_path must point to a ground USD, "
                "for example one converted from the model source's env/room/ground"
            )
    return _spawn_options(options, "ground")


def _reject_material_key(key):
    if isinstance(key, str) and key.startswith(("material", "visual_material")):
        raise ValueError(
            f"{key}: configure materials in the robot asset's URDF before converting it to USD"
        )


def _spawn_options(options, kind):
    if not isinstance(options, dict):
        raise ValueError(f"{kind} spawn overrides must be a mapping")
    for key in options:
        if key in {"rigid_props", "mass_props", "collision_props"} or (
            isinstance(key, str) and key.startswith("physics_material")
        ):
            raise ValueError(
                f"{key}: configure physics in the model source before converting it to USD"
            )
        _reject_material_key(key)
        if key not in _SHARED_SPAWN_OPTIONS and key not in _SPAWN_OPTIONS[kind]:
            raise ValueError(f"Unsupported {kind} spawn override: {key}")
    return dict(options)


def build_scene(scene, stage, repo_root):
    _reject_sensor_configs(scene)
    specs = to_spawn_specs(scene, repo_root)

    from isaacsim.core.experimental.utils import backend, stage as stage_utils

    if stage is None:
        stage = stage_utils.get_current_stage(backend="usd")
    with stage_utils.use_stage(stage), backend.use_backend("usd"):
        for spec in specs:
            _spawn(spec)


def _spawn(spec):
    from isaacsim.core.experimental.objects import DistantLight
    from isaacsim.core.experimental.prims import XformPrim
    from isaacsim.core.experimental.utils import semantics, stage

    path = spec.prim_path
    options = dict(spec.kwargs)
    visible = options.pop("visible", None)
    labels = options.pop("labels", None)
    taxonomy = options.pop("taxonomy", "class")
    pose = {"translations": spec.translation, "orientations": spec.orientation}
    if spec.kind == "distant_light":
        prim = DistantLight(path, angles=options.get("angles", options.get("angle", 0.53)), **pose)
        prim.set_intensities(options.get("intensities", options.get("intensity", 1.0)))
        prim.set_colors(options.get("colors", options.get("color", (1.0, 1.0, 1.0))))
    else:
        variants = options.get("variants")
        try:
            stage.add_reference_to_stage(options["usd_path"], path, variants=variants)
        except ValueError as exc:
            if not variants:
                raise
            raise ValueError(
                f"{path}: YAML 'variant' sets and selections must be defined in the USD asset. {exc}"
            ) from exc
        prim = XformPrim(
            path, reset_xform_op_properties=True, scales=options.get("scales"), **pose
        )
        if spec.mobility in {"dynamic", "static"}:
            _apply_mobility(path, dynamic=spec.mobility == "dynamic")
    if visible is not None:
        prim.set_visibilities(visible)
    if labels is not None:
        semantics.add_labels(prim.prims[0], labels=labels, taxonomy=taxonomy)


def _disable_rigid_bodies(prim):
    from pxr import Usd, UsdPhysics

    for body in Usd.PrimRange(prim):
        if body.HasAPI(UsdPhysics.RigidBodyAPI):
            UsdPhysics.RigidBodyAPI(body).GetRigidBodyEnabledAttr().Set(False)


def _apply_mobility(path, *, dynamic):
    from isaacsim.core.experimental.prims import GeomPrim, RigidPrim

    geom = GeomPrim(path)
    prim = geom.prims[0]
    existing = set(prim.GetAppliedSchemas())
    if dynamic:
        RigidPrim(path)
    else:
        _disable_rigid_bodies(prim)
    geom.apply_collision_apis()

    for schema in ("PhysxRigidBodyAPI", "PhysicsMeshCollisionAPI", "PhysxCollisionAPI"):
        if schema not in existing and schema in prim.GetAppliedSchemas():
            prim.RemoveAppliedSchema(schema)
