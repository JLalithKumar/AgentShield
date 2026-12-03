# Release approver provisioning

Email-only allowlists no longer grant release privileges. Both `AGENTSHIELD_RELEASE_APPROVERS` and `AGENTSHIELD_RELEASE_APPROVER_IDENTITIES` must contain the verified account's email and account fingerprint. Public registration of configured approver emails is denied. Fingerprints bind the database user ID, email, account creation time and password hash; resetting a password invalidates the old fingerprint.

## Migration

Before enabling privileged operations, stop release requests and drain in-flight evaluations. Verify ownership of every human or service account through a trusted channel. With a trusted operator shell, explicitly configure the intended persistent `DATABASE_URL` (never the pytest in-memory URL). Run `python -m scripts.provision_release_approver --email <verified-email>` for a new account. For existing accounts use `--reset-existing` only after confirming identity; it resets the password and revokes all existing sessions. The tool prompts for the new password securely. It does not create a token or automatically grant privileges.

Configure the emitted fingerprint and corresponding email in the backend's environment. For multiple accounts use comma-separated values in both variables. Restart/redeploy the backend with the new configuration. Reauthenticate human and CI users; rotate CI tokens via the authorized login workflow. Do not commit credentials or fingerprints. Test both a denied ordinary account and an allowed provisioned approver in the intended environment. An empty or malformed fingerprint configuration denies privileged access. The existing email-only configuration will fail closed until migrated.

No database schema change is required. Account ownership verification, operator access and maintenance-window enforcement are external operational responsibilities. This does not implement SSO/MFA or cancel already-running jobs upon revocation. Drain jobs before changing approvals. Local synthetic tests do not validate production identity provisioning or cluster configuration.
