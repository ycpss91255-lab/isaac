"""Single output entry point for Python callbacks.

``setup_output`` resolves the mode and wires the matching path:

* ``python``: Isaac-side readers (:mod:`isaac_devkit.output_python`) feed
  an :class:`~isaac_devkit.output_hub.OutputHub`; consumers register
  callbacks and the caller invokes :meth:`Output.step` once per
  ``app.update()``.

Import safety (ADR-0017 section 8 / ADR-0023): no Isaac or ROS import at
module top; the Isaac-side readers are imported inside :func:`setup_output`.
"""

from collections import namedtuple

from isaac_devkit.output_hub import OutputHub
from isaac_devkit.output_mode import resolve_output_mode

CameraOutput = namedtuple(
    "CameraOutput", "name prim width height depth", defaults=(False,)
)
JointOutput = namedtuple("JointOutput", "prim")
ImuOutput = namedtuple("ImuOutput", "name prim")
Lidar3dOutput = namedtuple("Lidar3dOutput", "name prim")
Lidar2dOutput = namedtuple("Lidar2dOutput", "name prim")


def make_python_sources(cameras, joint, imu, lidars_3d=(), lidars_2d=()):
    """Create the Isaac-side readers; return ``[(name, kind, reader)]``."""
    from isaac_devkit import output_python

    return output_python.make_sources(cameras, joint, imu, lidars_3d, lidars_2d)


class Output:
    """Handle returned by :func:`setup_output`."""

    def __init__(self, mode, hub, sources):
        self.mode = mode
        self._hub = hub
        self._sources = sources

    def register(self, callback, kinds=None):
        """Register a callback for *kinds* (default: all)."""
        self._hub.register(callback, kinds)

    def unregister(self, callback):
        """Remove a previously registered callback."""
        self._hub.unregister(callback)

    def step(self, stamp=None, *, physics_step=None):
        """Read subscribed sensors after app.update(). Sensors supply the clock.

        Built-in readers ignore a caller's stamp. For custom untimed readers,
        pass both the readout simulation time and its physics_step.
        """
        self._hub.emit(stamp, self._sources, physics_step=physics_step)


def setup_output(
    environ=None, *, cameras=(), joint=None, imu=None, lidars_3d=(), lidars_2d=()
):
    """Wire the output path chosen by ``ISAAC_OUTPUT_MODE``.

    Args:
        environ: Mapping for the mode lookup (default ``os.environ``).
        cameras: Iterable of :class:`CameraOutput`.
        joint: Optional :class:`JointOutput` (articulation root prim).
        imu: Optional :class:`ImuOutput` (existing ``IsaacImuSensor`` prim).
        lidars_3d: Iterable of :class:`Lidar3dOutput` for RTX lidar point clouds.
        lidars_2d: Iterable of :class:`Lidar2dOutput` for planar RTX lidar scans.

    Raises:
        ValueError: ``ISAAC_OUTPUT_MODE`` holds an invalid value.
    """
    mode = resolve_output_mode(environ)
    cameras = tuple(cameras)
    lidars_3d = tuple(lidars_3d)
    lidars_2d = tuple(lidars_2d)
    if lidars_3d or lidars_2d:
        sources = make_python_sources(cameras, joint, imu, lidars_3d, lidars_2d)
    else:
        sources = make_python_sources(cameras, joint, imu)
    return Output(mode, OutputHub(), sources)
