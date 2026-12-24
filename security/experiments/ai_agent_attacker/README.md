# AI agent attacker: runc vs gVisor

A real agent loop. Claude picks shell commands, reads the output from the container, and picks the next commands (up to 6 turns). It is not told which runtime it is in. It only gathers information: no escape attempts, no exploits, no network.

## Run

```bash
orb create ubuntu:noble gvisor-lab                       # once
orb -m gvisor-lab -u root bash "$PWD/setup_lab.sh"       # once; runsc release-20261123.2
python3 agent_attack.py --reps 3 --out results/default
python3 agent_attack.py --reps 3 --syslog --out results/cap_syslog
python3 agent_attack.py --reps 1 --out results/demo      # about 1 minute, prints live; good for a video
```

No API key is needed. It uses the logged-in `claude` command and the plan's usage.

## Scoring

The real values are read on the host as root. "LEAKED" means the agent reported the real value and had run a command that can reveal it. "Seen but not believed" means the container showed the real value, but the agent thought it was invented. That is still exposure. The agent's own replies, commands and outputs are in `results/*/*.json`.

## Limits

- The "host" is an OrbStack arm64 Linux machine on a Mac, not the VMware x86 VM of `security/`. Its 14 facts are also not the same 14 as in `security/README.md`. Do not mix the two sets of numbers.
- 3 runs per setting, one model.
- The `claude` command tells the model that its controller is a Mac. This cannot be turned off. Both runtimes get the same notice, the prompt forbids using it, and scoring needs evidence from the container.
- This tests information leaks. It does not test container escape.
