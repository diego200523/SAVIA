"""Inspector PDF ejecutado en un proceso separado, con límites de recursos."""

import os
import sys

from url_policy import web_url

MAX_PAGES = 500
MAX_OBJECTS = 30000
MAX_VISITS = 120000
MAX_STREAM_BYTES = 64 * 1024 * 1024
MAX_DECODED_BYTES = 256 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
MEMORY_LIMIT = 384 * 1024 * 1024
BLOCKED_KEYS = {
    "/AA",
    "/JS",
    "/JavaScript",
    "/EmbeddedFiles",
    "/EF",
    "/XFA",
    "/RichMediaContent",
    "/RichMediaSettings",
    "/Collection",
}
BLOCKED_SUBTYPES = {
    "/FileAttachment",
    "/RichMedia",
    "/3D",
    "/Movie",
    "/Sound",
    "/Screen",
}
BLOCKED_ACTIONS = {
    "/JavaScript",
    "/Launch",
    "/GoToR",
    "/GoToE",
    "/SubmitForm",
    "/ImportData",
    "/Rendition",
    "/Sound",
    "/Movie",
    "/Thread",
    "/Hide",
    "/Named",
    "/SetOCGState",
    "/ResetForm",
    "/Trans",
    "/GoTo3DView",
}


class UnsafePDF(Exception):
    pass


def limit_memory():
    if os.name != "nt":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT, MEMORY_LIMIT))
        resource.setrlimit(resource.RLIMIT_CPU, (20, 20))
        return None

    import ctypes
    from ctypes import wintypes

    class BasicLimits(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_longlong),
            ("PerJobUserTimeLimit", ctypes.c_longlong),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class IOCounters(ctypes.Structure):
        _fields_ = [
            (name, ctypes.c_ulonglong)
            for name in (
                "ReadOperationCount",
                "WriteOperationCount",
                "OtherOperationCount",
                "ReadTransferCount",
                "WriteTransferCount",
                "OtherTransferCount",
            )
        ]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", BasicLimits),
            ("IoInfo", IOCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    kernel.SetInformationJobObject.restype = wintypes.BOOL
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.AssignProcessToJobObject.restype = wintypes.BOOL
    job = kernel.CreateJobObjectW(None, None)
    limits = ExtendedLimits()
    limits.BasicLimitInformation.LimitFlags = 0x100  # JOB_OBJECT_LIMIT_PROCESS_MEMORY
    limits.ProcessMemoryLimit = MEMORY_LIMIT
    if not job or not kernel.SetInformationJobObject(
        job, 9, ctypes.byref(limits), ctypes.sizeof(limits)
    ):
        raise OSError("No se pudo limitar la memoria del inspector.")
    if not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess()):
        raise OSError("No se pudo aislar la memoria del inspector.")
    return job


def inspect(path):
    import pikepdf
    import pikepdf.settings

    pikepdf.settings.set_qpdf_limits(
        flate_max_memory=MAX_STREAM_BYTES,
        dct_max_memory=MAX_STREAM_BYTES,
        png_max_memory=MAX_STREAM_BYTES,
        run_length_max_memory=MAX_STREAM_BYTES,
        tiff_max_memory=MAX_STREAM_BYTES,
    )
    with pikepdf.Pdf.open(path, attempt_recovery=False, suppress_warnings=True) as pdf:
        if (
            pdf.is_encrypted
            or not 1 <= len(pdf.pages) <= MAX_PAGES
            or len(pdf.objects) > MAX_OBJECTS
        ):
            raise UnsafePDF()
        if pdf.attachments:
            raise UnsafePDF()
        pending = list(pdf.objects)
        pending.append(pdf.Root)
        seen = set()
        visits = 0
        decoded_bytes = 0
        while pending:
            obj = pending.pop()
            visits += 1
            if visits > MAX_VISITS:
                raise UnsafePDF()
            if not isinstance(obj, (pikepdf.Dictionary, pikepdf.Stream, pikepdf.Array)):
                continue
            if obj.is_indirect:
                if obj.objgen in seen:
                    continue
                seen.add(obj.objgen)
            if isinstance(obj, pikepdf.Array):
                pending.extend(obj)
                continue
            if BLOCKED_KEYS.intersection(str(key) for key in obj.keys()):
                raise UnsafePDF()
            if isinstance(obj, pikepdf.Stream):
                if str(obj.get("/Subtype", "")) == "/Image":
                    width, height = (
                        int(obj.get("/Width", 0)),
                        int(obj.get("/Height", 0)),
                    )
                    if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
                        raise UnsafePDF()
                    decoded_bytes += width * height * 4
                else:
                    size = len(
                        obj.read_bytes(
                            decode_level=pikepdf.StreamDecodeLevel.specialized
                        )
                    )
                    if size > MAX_STREAM_BYTES:
                        raise UnsafePDF()
                    decoded_bytes += size
                if decoded_bytes > MAX_DECODED_BYTES:
                    raise UnsafePDF()
            action = str(obj.get("/S", ""))
            if (
                str(obj.get("/Subtype", "")) in BLOCKED_SUBTYPES
                or action in BLOCKED_ACTIONS
            ):
                raise UnsafePDF()
            if action == "/URI" and not web_url(str(obj.get("/URI", ""))):
                raise UnsafePDF()
            if str(obj.get("/Type", "")) == "/Action" and action not in (
                "/GoTo",
                "/URI",
            ):
                raise UnsafePDF()
            opening = obj.get("/OpenAction")
            if (
                isinstance(opening, pikepdf.Dictionary)
                and str(opening.get("/S", "")) != "/GoTo"
            ):
                raise UnsafePDF()
            pending.extend(value for _, value in obj.items())
        if pdf.check_pdf_syntax():
            raise UnsafePDF()


def main():
    try:
        job = limit_memory()
    except (OSError, ValueError):
        return 3
    try:
        inspect(sys.argv[1])
    except Exception:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
