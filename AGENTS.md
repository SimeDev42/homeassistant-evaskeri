# Workspace Rules

## Secret Handling (Strict)
- **NEVER** read, cat, grep, or inspect `.env` (or any `.env.*` file).
- **NEVER** print, log, echo, or include credentials, passwords, or session tokens in any output, error message, command output, or prompt.
- **NEVER** print or log full request URLs containing `Session=` or `password=` query parameters — always redact them.
