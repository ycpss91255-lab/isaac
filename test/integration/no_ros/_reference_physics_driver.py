"""Observe the Cartpole's live joint state after the normal USD open and play."""

import hashlib
import json
from pathlib import Path

from isaac_devkit.driver import IsaacDriver


class CartpoleProbe(IsaacDriver):
    """Release a tilted pole and sample both joints for ten physics seconds."""

    def setup(self, stage):
        from isaacsim.core.experimental.prims import Articulation

        self.usd = Path(stage.GetRootLayer().realPath)
        self.root = str(stage.GetDefaultPrim().GetPath())
        self.cartpole = Articulation(f"{self.root}/Geometry/cart")

    def main(self):
        import numpy as np
        from isaacsim.core.simulation_manager import SimulationManager

        hinge = int(self.cartpole.get_dof_indices("hinge").numpy().item())
        self.cartpole.set_dof_positions([[0.2]], dof_indices=[hinge])
        initial = self.cartpole.get_dof_positions().numpy()[0, hinge].item()
        start_time = SimulationManager.get_simulation_time()
        start_step = SimulationManager.get_num_physics_steps()
        max_travel = 0.0
        nonfinite = 0
        for samples in range(1, 2401):
            self._app.update()
            positions = self.cartpole.get_dof_positions().numpy()
            velocities = self.cartpole.get_dof_velocities().numpy()
            if not (np.isfinite(positions).all() and np.isfinite(velocities).all()):
                nonfinite += 1
            max_travel = max(max_travel, abs(positions[0, hinge].item() - initial))
            elapsed = SimulationManager.get_simulation_time() - start_time
            if elapsed >= 10.0:
                break
        else:
            raise RuntimeError("Cartpole did not complete ten physics seconds")

        report = {
            "engine": SimulationManager.get_active_physics_engine(),
            "usd": str(self.usd),
            "sha256": hashlib.sha256(self.usd.read_bytes()).hexdigest(),
            "default_prim": self.root,
            "physics_steps": SimulationManager.get_num_physics_steps() - start_step,
            "simulation_seconds": elapsed,
            "samples": samples,
            "nonfinite_samples": nonfinite,
            "max_hinge_travel_rad": max_travel,
        }
        print("[REFERENCE_PHYSICS] " + json.dumps(report, allow_nan=False), flush=True)
