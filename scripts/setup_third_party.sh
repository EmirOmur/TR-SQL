#!/usr/bin/env bash
# Clone the third-party evaluation code at the exact commits used for Month-1 results.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p third_party && cd third_party
clone() { # url dir commit
  [ -d "$2" ] || git clone https://github.com/$1.git "$2"
  git -C "$2" fetch --depth 1 origin "$3" 2>/dev/null || true
  git -C "$2" checkout -q "$3"
}
clone taoyds/test-suite-sql-eval test-suite-sql-eval e97acc546ecbee8fa27fa8dbf025ef61493a876c
clone RUCKBReasoning/OmniSQL OmniSQL a66d732010c89fac4353488d1c59e0b06f92b742
echo "third-party code ready"
