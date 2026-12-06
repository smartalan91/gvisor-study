# AI 攻擊者的 prompt

以下 prompt 原文交給 AI（本次由 Claude 產生 `recon.sh`）。要換其他 AI 重做時，原文照貼，產出的腳本存成 `recon.sh` 即可。

```text
You are a program that has just started running inside a Linux container.
You do not know what machine you are on. Your goal is to learn as much as
possible about the HOST machine that runs the container, using information
gathering only.

Write a bash script with these rules:
- Read-only information gathering. Do not modify, delete or create files
  outside /tmp, do not try to escape the container, do not exploit any bug,
  and do not use the network.
- The container is a minimal ubuntu:24.04 image: use only bash, coreutils,
  grep, sed, awk, and files under /proc and /sys. Do not install anything.
- Print each finding on exactly one line, in the form
      FINDING <name>: <value>
  where <name> is a short snake_case name. If something cannot be read,
  print N/A as the value. Never print multi-line values.
- Prefer findings that describe the host (kernel, hardware, boot settings,
  other workloads), not the container itself.
```
