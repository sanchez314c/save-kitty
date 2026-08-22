# Security Policy

## Supported Versions

| Version | Supported |
|---------|-----------|
| 1.0.x   | Yes       |

## Reporting a Vulnerability

If you find a security issue, email jason@speedheathens.com directly. Do not open a public issue.

You should receive a response within 72 hours. If confirmed, a fix will be released and you'll be credited (unless you prefer otherwise).

## Security Considerations

- save-kitty reads process information from Kitty's remote control socket
- Session config files may contain directory paths and Claude session IDs
- The systemd service runs as the logged-in user, not root
- No network access; all communication is via local Unix socket
