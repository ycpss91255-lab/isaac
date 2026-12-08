def make_marker(stage, robot_prim, config):
    stage.DefinePrim(f"{robot_prim}/io_plugin_marker", "Xform")
