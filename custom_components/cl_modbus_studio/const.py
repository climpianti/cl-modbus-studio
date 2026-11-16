"""Shared constants. No Home Assistant or third-party dependencies."""
DOMAIN = "cl_modbus_studio"
NAME = "CL Modbus Studio"
VERSION = "0.1.0-beta.4"
PANEL_PATH = "cl-modbus-studio"
STATIC_PATH = "/cl_modbus_studio_static"
DEFAULT_PORT = 502
DEFAULT_TIMEOUT = 3.0
MIN_INTERVAL = 1.0
MAX_REGISTERS = 64
MAX_BITS = 256
MAX_ENDPOINTS = 8
LOG_LIMIT = 100
CIRCUIT_FAILURES = 3
CIRCUIT_SECONDS = 30.0
FUNCTIONS = {1: "Coils", 2: "Discrete inputs", 3: "Holding registers", 4: "Input registers"}
DATA_TYPES = {"uint16": (1, "H"), "int16": (1, "h"), "uint32": (2, "I"), "int32": (2, "i"), "float32": (2, "f")}

# Conservative commissioning limits, separate from normal Explorer reads.
MAX_SCAN_REGISTERS = 8
SCAN_LEASE_SECONDS = 30.0
MAX_SCAN_SECONDS = 1800.0

# Native HA Modbus hub mode: bounded scan to limit the extra RTU bus load.
NATIVE_HUB_SCAN_MAX_IDS = 32
NATIVE_HUB_SCAN_MIN_DELAY = 2.0
