# DigiNorth security remediation

## Immediate manual action

A database credential was committed in an earlier repository revision. The working tree now contains only a redacted example, but deleting the current file does **not** remove the value from Git history.

1. Rotate the affected MySQL password in the database provider immediately.
2. Update the production secret store and restart the application using the new value.
3. Audit database authentication logs and privileges for unexpected access.
4. Coordinate a Git-history purge with every collaborator. Use `git filter-repo` or the hosting provider's secret-removal process, then force-push only during an agreed maintenance window.
5. Invalidate old clones and deployment caches after the coordinated purge.

Do not paste the retired credential into an issue, commit, chat, or log.

## Production configuration checklist

- Set a long, randomly generated `SECRET_KEY`; production now refuses to start without it.
- Confirm the reverse proxy sets `X-Forwarded-Proto` correctly before enabling redirects.
- Start HSTS with the documented short duration, monitor, then increase deliberately.
- Do not enable HSTS preload until every subdomain is permanently HTTPS-ready.
- Keep `DEBUG=False`, configure exact allowed hosts and trusted origins, and store MySQL/S3 keys in the deployment secret manager.
- Review staff permissions quarterly and remove inactive accounts.
