#!/bin/bash
# Dependency Guard: real vulnerability audits for backend + extension.

set -euo pipefail

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

echo -e "${YELLOW}--- BugMind AI Dependency Guard Audit ---${NC}\n"
FAILED=0

echo -e "${YELLOW}[1/2] Auditing Backend Dependencies (pip-audit)...${NC}"
if command -v python3 >/dev/null 2>&1; then
  python3 -m pip install --quiet --upgrade pip-audit >/dev/null 2>&1 || true
  if python3 -m pip_audit -r backend/requirements.txt; then
    echo -e "${GREEN}✓ Backend pip-audit clean${NC}"
  else
    echo -e "${RED}[!] Backend pip-audit reported issues${NC}"
    FAILED=1
  fi
else
  echo -e "${RED}[!] python3 not found${NC}"
  FAILED=1
fi

echo ""
echo -e "${YELLOW}[2/2] Auditing Extension Dependencies (npm audit)...${NC}"
if command -v npm >/dev/null 2>&1; then
  if npm audit --prefix extension --audit-level=high; then
    echo -e "${GREEN}✓ Extension npm audit clean (high+)${NC}"
  else
    echo -e "${RED}[!] Extension npm audit reported high+ issues${NC}"
    FAILED=1
  fi
else
  echo -e "${RED}[!] npm not found${NC}"
  FAILED=1
fi

echo ""
if [ "$FAILED" -eq 0 ]; then
  echo -e "${GREEN}--- Audit Complete ---${NC}"
  exit 0
fi
echo -e "${RED}--- Audit Finished With Findings ---${NC}"
exit 1
