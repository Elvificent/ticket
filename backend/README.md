# Ticket backend (Spring Boot)

## Required environment variables

Secrets have **no defaults** — the app will not start without them.
Set them in the environment / deployment secret store, never in git:

| Variable | Purpose |
|---|---|
| `DB_PASSWORD` | Database password (required) |
| `JWT_SECRET` | JWT signing secret, at least 32 random characters (required) |
| `MAIL_PASSWORD` | SMTP password / app password (required) |
| `DB_URL` | JDBC URL (default: local MySQL `ticket_system`) |
| `DB_USERNAME` | DB user (default: `root`) |
| `MAIL_USERNAME` | SMTP user (default: empty) |
| `APP_SEED_ENABLED` | `true` seeds demo accounts incl. admin — local dev only, never production (default: `false`) |
| `H2_CONSOLE_ENABLED` | H2 console, local dev only (default: `false`) |

> The previously committed DB/JWT/mail secrets must be treated as leaked:
> rotate all three, even though they are no longer in this file (git history).

## Notes

- Public `POST /api/auth/register` always creates a `CUSTOMER`; staff
  accounts are created by an admin via `/api/users`.
- jjwt is pinned at 0.11.5: the code uses `parserBuilder()` /
  `setSigningKey()` / `setClaims()`, which were removed in jjwt 0.12.
  Upgrading jjwt needs a code migration, not just a version bump.
