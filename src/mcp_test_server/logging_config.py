from copy import deepcopy
from typing import Any

from uvicorn.config import LOGGING_CONFIG

ACCESS_LOG_DATEFMT = "%Y-%m-%d %H:%M:%S"


def uvicorn_log_config() -> dict[str, Any]:
    """Uvicorn 日志配置：为 access / default 输出加上时间戳。"""
    config = deepcopy(LOGGING_CONFIG)
    for name in ("default", "access"):
        formatter = config["formatters"][name]
        formatter["fmt"] = f"%(asctime)s {formatter['fmt']}"
        formatter["datefmt"] = ACCESS_LOG_DATEFMT
    return config
