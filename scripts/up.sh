#!/bin/zsh
# 启动本地 Qwen 版 Job Agent：确认模型服务在运行（没有就启动）→ 启动网页。
# 模型服务是独立的（~/llm/serve），别的程序也可能在用，所以退出网页不会停掉它；要停用 make model-stop。
set -u
LLM=${LLM:-$HOME/llm}
cd "${0:A:h}/.."

if [[ ! -x $LLM/serve ]]; then
  echo "找不到 $LLM/serve：模型和 oMLX 应在 ~/llm，或用 LLM= 指定其他位置。" >&2
  exit 1
fi
# 本机配置（邮箱账号、授权文件位置），没有就跳过
if [[ -f .env ]]; then set -a; source ./.env; set +a; fi
$LLM/serve start || exit 1

echo "Job Agent: http://127.0.0.1:${PORT:-8765}"
trap 'echo; echo "网页已退出，模型服务仍在运行；不用时执行 make model-stop。"' EXIT
make local PORT=${PORT:-8765}
