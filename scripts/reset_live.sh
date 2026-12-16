#!/bin/sh
# Restore the live demo data (re-dated to today). Usage: sh scripts_reset_live.sh [base-url]
B=${1:-https://jeazmrexdxjnbiwpftaq.supabase.co/functions/v1/api}
P=$(curl -s -m 60 -X POST $B/auth/login -H "Content-Type: application/json" -d '{"login":"MD-001","password":"Glass#2026"}' | python3 -c "import sys,json;print(json.load(sys.stdin)['token'])")
C=$(curl -s -m 60 -X POST $B/auth/second-step/code/send -H "Authorization: Bearer $P")
CODE=$(echo "$C" | python3 -c "import sys,json;print(json.load(sys.stdin)['demo_code'])"); CH=$(echo "$C" | python3 -c "import sys,json;print(json.load(sys.stdin)['challenge_token'])")
F=$(curl -s -m 60 -X POST $B/auth/second-step/code/verify -H "Authorization: Bearer $P" -H "Content-Type: application/json" -d "{\"code\":\"$CODE\",\"challenge_token\":\"$CH\"}" | python3 -c "import sys,json;print(json.load(sys.stdin)['token'])")
curl -s -m 180 -D /tmp/rh -o /tmp/rb -w "reset HTTP %{http_code} in %{time_total}s\n" -X POST $B/admin/reset-demo -H "Authorization: Bearer $F"; grep -i x-vercel-id /tmp/rh; head -c 300 /tmp/rb; echo
