from dataclasses import dataclass
import os
import platform
import shutil
import subprocess


@dataclass(frozen=True)
class HardwareProfile:
    cpu_model: str
    cpu_cores: int
    ram_gb: float
    gpu_vendor: str
    gpu_model: str
    gpu_vram_gb: float
    architecture: str
    disk_free_gb: float


class HardwareDetector:
    def detect(self) -> HardwareProfile:
        return HardwareProfile(
            cpu_model=self._cpu_model(),
            cpu_cores=os.cpu_count() or 1,
            ram_gb=self._ram_gb(),
            gpu_vendor=self._gpu_vendor(),
            gpu_model=self._gpu_model(),
            gpu_vram_gb=self._gpu_vram_gb(),
            architecture=platform.machine(),
            disk_free_gb=self._disk_free_gb(),
        )

    @staticmethod
    def _cpu_model() -> str:
        try:
            if os.name == "nt":
                result = subprocess.run(
                    [
                        "wmic",
                        "cpu",
                        "get",
                        "Name",
                        "/value",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=3,
                )

                for line in result.stdout.splitlines():
                    if line.startswith("Name="):
                        value = line.split("=", 1)[1].strip()
                        if value:
                            return value
        except Exception:
            pass

        return platform.processor() or "Unknown CPU"

    @staticmethod
    def _ram_gb() -> float:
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
                    return round(
                        status.ullTotalPhys / (1024 ** 3),
                        2,
                    )
        except Exception:
            pass

        return 0.0

    @staticmethod
    def _gpu_vendor() -> str:
        try:
            result = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "Get-CimInstance Win32_VideoController | "
                    "Select-Object -ExpandProperty AdapterCompatibility",
                ],
                capture_output=True,
                text=True,
                timeout=5,
            )

            vendors = [
                line.strip()
                for line in result.stdout.splitlines()
                if line.strip()
            ]

            if vendors:
                return ", ".join(dict.fromkeys(vendors))
        except Exception:
            pass

        return "Unknown"

    @staticmethod
    def _gpu_model() -> str:
        try:
            result = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "Get-CimInstance Win32_VideoController | "
                    "Select-Object -ExpandProperty Name",
                ],
                capture_output=True,
                text=True,
                timeout=5,
            )

            models = [
                line.strip()
                for line in result.stdout.splitlines()
                if line.strip()
            ]

            if models:
                return ", ".join(dict.fromkeys(models))
        except Exception:
            pass

        return "Unknown GPU"

    @staticmethod
    def _gpu_vram_gb() -> float:
        try:
            result = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "Get-CimInstance Win32_VideoController | "
                    "Select-Object -ExpandProperty AdapterRAM",
                ],
                capture_output=True,
                text=True,
                timeout=5,
            )

            values = []

            for line in result.stdout.splitlines():
                line = line.strip()

                if line.isdigit():
                    value = int(line)

                    if value > 0:
                        values.append(value)

            if values:
                return round(
                    max(values) / (1024 ** 3),
                    2,
                )
        except Exception:
            pass

        return 0.0

    @staticmethod
    def _disk_free_gb() -> float:
        try:
            disk = shutil.disk_usage(os.getcwd())
            return round(
                disk.free / (1024 ** 3),
                2,
            )
        except Exception:
            return 0.0
