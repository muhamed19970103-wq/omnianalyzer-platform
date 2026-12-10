# Record the Windows reference machine

1. On the Windows laptop, save `scripts/record-reference-machine.ps1` in Downloads.
2. Open PowerShell. Run `cd "$HOME\Downloads"`, then run
   `powershell -NoProfile -ExecutionPolicy Bypass -File .\record-reference-machine.ps1`.
   This applies only to that PowerShell process, not the laptop's policy settings.
3. Send back `omni-reference-machine.json` from Downloads. It records hardware
   and OS, not passwords, usernames, device serial numbers, or personal files.

This does not run a benchmark. Until the same laptop runs the agreed workloads,
reference measurements remain `not measured`.
