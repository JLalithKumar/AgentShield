"""Offline operator tool. Run only against the explicitly selected intended database."""
import argparse
import getpass
import os


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    parser.add_argument("--reset-existing", action="store_true", help="Reset password and revoke all existing sessions for a verified account")
    args = parser.parse_args()
    url = os.getenv("DATABASE_URL", "").strip()
    if not url or ":memory:" in url or url == "sqlite://":
        parser.error("Explicit persistent DATABASE_URL required. Refusing default/in-memory database.")
    email = args.email.strip().lower()
    if "@" not in email or len(email) > 255:
        parser.error("Provide a valid verified email.")
    from backend.app.database.session import SessionLocal
    from backend.app.database.models import User, AuthSession, utcnow_naive
    from backend.app.core.security import hash_password
    from backend.app.services.approver_identity import approver_identity
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == email).first()
        if user and not args.reset_existing:
            parser.error("Account already exists. Verify ownership out of band and use --reset-existing.")
        if user and not user.is_active:
            parser.error("Account is inactive; investigate before granting privileges.")
        if input(f"Verified ownership and correct database for {email}? Type PROVISION: ") != "PROVISION":
            parser.error("Cancelled; no changes made.")
        password = getpass.getpass("New account password (16+ characters): ")
        if len(password) < 16 or password != getpass.getpass("Confirm password: "):
            parser.error("Password too short or confirmation mismatch.")
        if user is None:
            user = User(full_name="Release Approver", email=email, password_hash=hash_password(password), is_active=True)
            db.add(user)
        else:
            user.password_hash = hash_password(password)
            db.query(AuthSession).filter(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)).update({AuthSession.revoked_at: utcnow_naive()}, synchronize_session=False)
        db.flush()
        fingerprint = approver_identity(user)
        if not fingerprint:
            db.rollback()
            parser.error("Could not bind account identity; rolled back.")
        db.commit()
        print("Provisioned account. Add these values to server-side allowlists (preserve other verified entries):")
        print(f"AGENTSHIELD_RELEASE_APPROVERS={email}")
        print(f"AGENTSHIELD_RELEASE_APPROVER_IDENTITIES={fingerprint}")
        print("Existing sessions revoked if account was reset. Sign in again and replace CI token if applicable.")


if __name__ == "__main__":
    main()
