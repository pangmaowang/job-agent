"""Optional interactive helper for the user's Mac. Does not start during demo."""

import argparse
import os
from pathlib import Path

from .services import SCOPE


def main():
    from google_auth_oauthlib.flow import InstalledAppFlow

    parser = argparse.ArgumentParser()
    parser.add_argument("client", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    if args.destination.exists():
        raise SystemExit("请选择新的令牌路径")
    flow = InstalledAppFlow.from_client_secrets_file(str(args.client), [SCOPE])
    creds = flow.run_local_server(
        host="127.0.0.1",
        port=0,
        access_type="offline",
        prompt="consent",
        authorization_prompt_message="请在本机浏览器打开下面的链接完成只读授权（浏览器没自动打开就手动复制）：\n{url}\n",
    )
    if not creds.refresh_token or set(creds.granted_scopes or creds.scopes) != {SCOPE}:
        raise SystemExit("授权范围不符或未获得刷新令牌")
    with os.fdopen(os.open(args.destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as file:
        file.write(creds.to_json())


if __name__ == "__main__":
    main()
