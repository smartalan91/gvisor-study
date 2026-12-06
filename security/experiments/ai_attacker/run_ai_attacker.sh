#!/bin/bash
# Run the AI-written recon script on the host (ground truth), in runc and in
# runsc with identical privileges, then score what each container leaked.
# Extra docker flags for both containers can be given in EXTRA_ARGS,
# e.g. EXTRA_ARGS="--cap-add=SYSLOG" ./run_ai_attacker.sh
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"
SCRIPT="${1:-recon.sh}"

sudo bash "$SCRIPT" > out-host.txt
for rt in runc runsc; do
    # shellcheck disable=SC2086
    sudo docker run --rm --runtime="$rt" $EXTRA_ARGS \
        -v "$DIR/$SCRIPT:/recon.sh:ro" ubuntu:24.04 bash /recon.sh > "out-$rt.txt" || true
done

for n in host runc runsc; do echo "===== $n ====="; cat "out-$n.txt"; echo; done
echo "===== report (EXTRA_ARGS='${EXTRA_ARGS}') ====="
python3 compare.py out-host.txt out-runc.txt out-runsc.txt | tee "report${EXTRA_ARGS:+-extra}.md"
