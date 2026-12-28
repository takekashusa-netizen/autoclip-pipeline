"""Forces faster-whisper compute_type=float32 on Intel macOS (int8 MKL GEMM segfaults there).
Loaded at Python startup via autoclip_ct2_safe.pth. Override: AUTOCLIP_WHISPER_COMPUTE=<type> or =off."""
import os, sys, platform

FORCE = os.environ.get("AUTOCLIP_WHISPER_COMPUTE", "float32")
ACTIVE = sys.platform == "darwin" and platform.machine() == "x86_64" and FORCE.lower() != "off"

def _patch(mod):
    WM = getattr(mod, "WhisperModel", None)
    if WM is None or getattr(WM, "_ct2_safe", False):
        return
    orig = WM.__init__
    def __init__(self, *args, **kwargs):
        args = list(args)
        if len(args) >= 4:                      # (model, device, device_index, compute_type)
            old, args[3] = args[3], FORCE
        else:
            old = kwargs.get("compute_type", "default")
            kwargs["compute_type"] = FORCE
        if old != FORCE:
            sys.stderr.write("[ct2_safe] compute_type %r -> %r (int8 MKL GEMM crashes on Intel macOS)\n" % (old, FORCE))
        orig(self, *args, **kwargs)
    __init__.__wrapped__ = orig
    WM.__init__ = __init__
    WM._ct2_safe = True

if ACTIVE:
    import importlib.abc, importlib.util
    class _Hook(importlib.abc.MetaPathFinder):
        def find_spec(self, name, path=None, target=None):
            if name != "faster_whisper":
                return None
            try:
                sys.meta_path.remove(self)
            except ValueError:
                pass
            spec = importlib.util.find_spec(name)
            if spec is None or spec.loader is None:
                return None
            orig_exec = spec.loader.exec_module
            def exec_module(module):
                orig_exec(module)
                _patch(module)
            spec.loader.exec_module = exec_module
            return spec
    if "faster_whisper" in sys.modules:
        _patch(sys.modules["faster_whisper"])
    else:
        sys.meta_path.insert(0, _Hook())
