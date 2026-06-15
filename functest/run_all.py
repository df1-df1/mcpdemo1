"""一键运行全部 functest（需先启动 mcp-test-server）。

用法：
    cd functest && uv run python run_all.py
"""

import subprocess
import sys
from pathlib import Path

# 顺序：先快后慢；slow_progress 用 3 步缩短总耗时
TESTS = [
    ["test_ping_info.py"],                              # Ping 说明
    ["test_sync_only_echo.py"],                         # 同步基准
    ["test_protected_echo.py"],                         # Authorization
    ["test_slow_progress.py", "--steps", "3", "--mode", "client"],  # Progress
    ["test_cancellable_work.py"],                       # Cancellation
    ["test_background_task.py", "--duration", "3"],   # Tasks
]


def main() -> int:
    root = Path(__file__).parent
    failed: list[str] = []

    for args in TESTS:
        label = " ".join(args)
        print(f"\n=== {label} ===")
        result = subprocess.run(
            [sys.executable, *args],
            cwd=root,
            check=False,
        )
        if result.returncode != 0:
            failed.append(label)

    if failed:
        print("\nFAILED:")
        for name in failed:
            print(f"  - {name}")
        return 1

    print(f"\nAll {len(TESTS)} tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
