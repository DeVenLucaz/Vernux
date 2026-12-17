# Security Policy

## Supported Versions

| Version | Supported |
|---|---|
| v0.9.x (current) | ✅ Yes |
| v0.8.x and below | ❌ No — please update (`vernux update`) |

## Network & Privacy Model

VERNUX runs **100% offline** after installation. It does not run a background daemon, collect telemetry, or send analytics anywhere. Network access only happens when you explicitly run:
- `install.sh` (initial clone and `tldr-pages` offline library build)
- `vernux update` (fetching updates from `github.com/DeVenLucaz/Vernux` and refreshing `tldr-pages`)
- `tools/build_patterns_db.py` / `tools/build_library_tldr.py` (developer database builders)

## Reporting a Vulnerability

Because VERNUX translates everyday text into real shell commands and runs installers/updaters, security reports are taken seriously.

**Please do not open a public GitHub Issue for security vulnerabilities.**

Instead, use GitHub's private vulnerability reporting:
1. Go to the repository's **Security** tab (`https://github.com/DeVenLucaz/Vernux/security`)
2. Click **Report a vulnerability**
3. Include what you found, affected VERNUX version (`vernux --version`), and clear reproduction steps

You will receive a response within 7 days. Once verified, a fix will be released and you will be credited in the changelog unless you prefer to stay anonymous.

## What We Consider a Security Issue

- Shell / command injection from untrusted pattern definitions, recipes, or library data
- Bypasses of the safety classification system (`red` / `yellow` confirmation gates executed silently)
- Path traversal or arbitrary file overwrite during `vernux update`, archive handling, or `install.sh`
- Unexpected network connections or credential/data leakage without user action

## What Is Not a Security Issue

- Commands explicitly run via raw shell passthrough (`!command`) by the user
- Upstream OS, Android, or Termux package bugs unrelated to VERNUX
- Bugs that require prior physical or full shell access to an unlocked device
- General matching misses or crashes without security impact — please file those as regular [Issues](https://github.com/DeVenLucaz/Vernux/issues)
