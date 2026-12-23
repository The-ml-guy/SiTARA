"""Read the Windows default capture endpoint without changing privacy or volume settings."""
import ctypes
import logging
import sys
import uuid

logger = logging.getLogger("MicUtils")


def _guid(value):
    return ctypes.create_string_buffer(uuid.UUID(value).bytes_le)


def _method(interface, slot, result, *args):
    table = ctypes.cast(interface, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    prototype = ctypes.WINFUNCTYPE(result, ctypes.c_void_p, *(type(arg) for arg in args))
    return prototype(table[slot])(interface, *args)


def _windows_mute():
    # Explicit lifetimes avoid the comtypes pointer finalizer crash on Python 3.14.
    ole = ctypes.windll.ole32
    hr = ole.CoInitializeEx(None, 0)
    if hr not in (0, 1, -2147417850):  # RPC_E_CHANGED_MODE means COM is already initialized.
        raise OSError(hr, "CoInitializeEx failed")
    enum, device, volume = (ctypes.c_void_p() for _ in range(3))
    try:
        hr_create = ole.CoCreateInstance(
            _guid("BCDE0395-E52F-467C-8E3D-C4579291692E"), None, 23,
            _guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), ctypes.byref(enum),
        )
        if hr_create < 0:
            raise OSError(hr_create, "Cannot open Windows audio devices")
        # IMMDeviceEnumerator.GetDefaultAudioEndpoint(eCapture, eMultimedia)
        _method(enum, 4, ctypes.HRESULT, ctypes.c_int(1), ctypes.c_int(1), ctypes.pointer(device))
        # IMMDevice.Activate(IAudioEndpointVolume)
        _method(device, 3, ctypes.HRESULT, _guid("5CDF2C82-841E-4546-9722-0CF74078229A"),
                ctypes.c_int(23), ctypes.c_void_p(), ctypes.pointer(volume))
        muted = ctypes.c_int()  # Windows BOOL is four bytes.
        _method(volume, 15, ctypes.HRESULT, ctypes.pointer(muted))  # GetMute
        return bool(muted.value)
    finally:
        for interface in (volume, device, enum):
            if interface:
                _method(interface, 2, ctypes.c_ulong)  # IUnknown.Release
        if hr in (0, 1):
            ole.CoUninitialize()


def microphone_muted(device_index=None) -> bool | None:
    """Return None if the active input cannot be checked reliably."""
    if sys.platform != "win32":
        return None
    try:
        if device_index is not None:
            import sounddevice as sd
            if device_index != int(sd.default.device[0]):
                return None
        return _windows_mute()
    except Exception as exc:
        logger.warning("Could not check the default microphone mute state: %s", exc)
        return None
