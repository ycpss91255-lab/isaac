from collections import namedtuple

from isaac_devkit.output_hub import OutputHub

CameraOutput = namedtuple(
    "CameraOutput", "name prim width height depth", defaults=(False,)
)
JointOutput = namedtuple("JointOutput", "prim")
ImuOutput = namedtuple("ImuOutput", "name prim")
Lidar3dOutput = namedtuple("Lidar3dOutput", "name prim")
Lidar2dOutput = namedtuple("Lidar2dOutput", "name prim")


def make_python_sources(cameras, joint, imu, lidars_3d=(), lidars_2d=()):
    from isaac_devkit import output_python

    return output_python.make_sources(cameras, joint, imu, lidars_3d, lidars_2d)


class Output:
    def __init__(self, hub, sources):
        self._hub = hub
        self._sources = sources

    def register(self, callback, kinds=None):
        self._hub.register(callback, kinds)

    def unregister(self, callback):
        self._hub.unregister(callback)

    def step(self, stamp=None, *, physics_step=None):
        self._hub.emit(stamp, self._sources, physics_step=physics_step)


def setup_output(*, cameras=(), joint=None, imu=None, lidars_3d=(), lidars_2d=()):
    cameras = tuple(cameras)
    lidars_3d = tuple(lidars_3d)
    lidars_2d = tuple(lidars_2d)
    if lidars_3d or lidars_2d:
        sources = make_python_sources(cameras, joint, imu, lidars_3d, lidars_2d)
    else:
        sources = make_python_sources(cameras, joint, imu)
    return Output(OutputHub(), sources)
