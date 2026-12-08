# ADR-0007 — Custom streaming Kit experience

The custom experience worked around startup failures in an earlier Kit release. The [Isaac driver](../../../framework/isaac_devkit/driver.py) now starts NVIDIA’s `isaacsim.exp.full.streaming.kit` for WebRTC. For startup and connection instructions, see the [streaming guide](../../../README.md#connecting-to-the-webrtc-livestream). The comparison runs are recorded in [isaac#484](https://github.com/ycpss91255-lab/isaac/issues/484).

[Full historical decision](https://github.com/ycpss91255-lab/isaac/blob/cc745b51220b9447c8ffa099a5fb9792cb9ff16e/src/doc/adr/0007-custom-streaming-experience-for-simulationapp.md)
