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
| `APP_SEED_ENABLED` | Seeds demo accounts for every role so guests can try the demo platform (default: `true`; set `false` to disable) |
| `APP_DEMO_PASSWORD` | Shared demo password for manager/engineer/customer demo accounts (default: `password123`, public demo only) |
| `APP_DEMO_ADMIN_PASSWORD` | Demo admin password (default: `admin123`, public demo only) |
| `H2_CONSOLE_ENABLED` | H2 console, local dev only (default: `false`) |

> The previously committed DB/JWT/mail secrets must be treated as leaked:
> rotate all three, even though they are no longer in this file (git history).

## Notes

- Public `POST /api/auth/register` always creates a `CUSTOMER`; staff
  accounts are created by an admin via `/api/users`.
- jjwt is pinned at 0.11.5: the code uses `parserBuilder()` /
  `setSigningKey()` / `setClaims()`, which were removed in jjwt 0.12.
  Upgrading jjwt needs a code migration, not just a version bump.

## Demo accounts (public demo only)

This platform is a demo. Guests can log in as any role:

| Role | Email | Password |
|---|---|---|
| Admin | `admin@example.com` | `admin123` (or `APP_DEMO_ADMIN_PASSWORD`) |
| Manager | `ms@example.com` (also m3/mx/my/ct) | `password123` (or `APP_DEMO_PASSWORD`) |
| Engineer L1/L2/L3 | `l1ms@example.com`, `l2ms@example.com`, `l3ms@example.com` (per model) | `password123` |
| Customer | `cus@example.com` (also `vip@`, `svip@`) | `password123` |

Demo accounts cannot change password/email/role or be deleted, so guests
cannot lock each other out. **Never use these accounts, this seeding, or
this database with real data or production secrets.** Guests share the
accounts and can create demo data, so reset the demo database periodically.
