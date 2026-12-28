# CLIPFORGE for Windows — installer

`ClipForge-Setup-0.12.0.exe` (latest) installs CLIPFORGE on Windows 10 (1809 or later) and Windows 11 as an
ordinary Windows app: **no Docker, no Linux, no WSL, no administrator rights, no sign-in**. Download
it, double-click it and follow the steps — see [docs/WINDOWS.md](../../docs/WINDOWS.md).

- The five versions before it, `ClipForge-Setup-0.11.0.exe`, `ClipForge-Setup-0.10.0.exe`, `ClipForge-Setup-0.9.0.exe`, `ClipForge-Setup-0.8.8.exe` and `ClipForge-Setup-0.8.7.exe`, are kept next to it. Installing a newer one over an older one keeps your videos
  and settings. Going back to an older version is not tested: the newer one has changed the database.
- SHA-256: see the `.sha256` file next to each one. The same files are in [releases](../../releases/README.md).
- Not code-signed: Windows SmartScreen may show "Windows protected your PC" — choose
  *More info → Run anyway*. Signing it needs a code-signing certificate from the publisher.
- Rebuild after changing CLIPFORGE: `installer/windows/build.sh` (on Linux with `nsis` and Node.js 22).
- What is new and how it was tested: [docs/TEST_RESULTS.md](../../docs/TEST_RESULTS.md).
