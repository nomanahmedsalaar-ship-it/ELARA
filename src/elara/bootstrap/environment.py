from pathlib import Path
from dataclasses import dataclass
import os
import platform
import shutil
import socket
import sys


@dataclass(frozen=True)
class EnvironmentProfile:
    os_name: str
    os_version: str
    architecture: str
    python_version: str
    cpu_count: int
    memory_gb: float
    disk_free_gb: float
    hostname: str
    network_available: bool


class EnvironmentDetector:
    def detect(self) -> EnvironmentProfile:
        memory_gb = 0.0

        try:
            if os.name == "nt":
                import ctypes

                class MEMORYSTATUSEX(ctypes.Structure):
                    _fields_ = [
                        ("dwLength", ctypes.c_ulong),
                        ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                    ]

                status = MEMORYSTATUSEX()
                status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)

                if ctypes.windll.kernel32.GlobalMemoryStatusEx(
                    ctypes.byref(status)
                ):
                    memory_gb = round(
                        status.ullTotalPhys / (1024 ** 3),
                        2,
                    )
        except Exception:
            memory_gb = 0.0

        disk = shutil.disk_usage(Path.cwd())

        return EnvironmentProfile(
            os_name=platform.system(),
            os_version=platform.version(),
            architecture=platform.machine(),
            python_version=platform.python_version(),
            cpu_count=os.cpu_count() or 1,
            memory_gb=memory_gb,
            disk_free_gb=round(
                disk.free / (1024 ** 3),
                2,
            ),
            hostname=socket.gethostname(),
            network_available=self._network_available(),
        )

    @staticmethod
    def _network_available() -> bool:
        try:
            socket.create_connection(
                ("8.8.8.8", 53),
                timeout=1,
            )
            return True
        except OSError:
            return False



