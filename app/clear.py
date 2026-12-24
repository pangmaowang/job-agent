"""Explicit local-only purge. Stop the relevant service first."""

import argparse

from .store import ROOT


def main():
    cli = argparse.ArgumentParser(description="停止服务后清除指定模式的本地数据库")
    cli.add_argument("mode", choices=["demo", "rules", "local"])
    mode = cli.parse_args().mode
    if input(f"永久清除 {mode} 的邮件、资料、简历、任务和缓存？请输入 {mode} 确认：") != mode:
        return
    for suffix in ("", "-journal", "-wal", "-shm"):
        (ROOT / "data" / (mode + ".sqlite" + suffix)).unlink(missing_ok=True)
    (ROOT / "data" / (mode + ".resume.pdf")).unlink(missing_ok=True)
    print("已清除本地数据。OAuth 文件、导出文件和 Gmail 不受影响。")


if __name__ == "__main__":
    main()
