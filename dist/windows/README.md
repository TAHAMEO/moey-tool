# CLIPFORGE for Windows — installer

`ClipForge-Setup-0.8.6.exe` (latest) installs CLIPFORGE on Windows 10 (1809 or later) and Windows 11 as an
ordinary Windows app: **no Docker, no Linux, no WSL, no administrator rights, no sign-in**. Download
it, double-click it and follow the steps — see [docs/WINDOWS.md](../../docs/WINDOWS.md).

- Only the newest version is kept here. Installing it over an older one keeps your videos and settings.
- SHA-256: see `ClipForge-Setup-0.8.6.exe.sha256`. The same file is in [releases](../../releases/README.md).
- Not code-signed: Windows SmartScreen may show "Windows protected your PC" — choose
  *More info → Run anyway*. Signing it needs a code-signing certificate from the publisher.
- Rebuild after changing CLIPFORGE: `installer/windows/build.sh` (on Linux with `nsis` and Node.js 22).
- What is new and how it was tested: [docs/TEST_RESULTS.md](../../docs/TEST_RESULTS.md).
