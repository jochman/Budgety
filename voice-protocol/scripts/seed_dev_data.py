#!/usr/bin/env python
"""Create a development account so you can sign in without registering.

    make seed              # inside the compose stack
    python scripts/seed_dev_data.py --email me@example.com --password hunter2

Refuses to run against ENVIRONMENT=production: the credentials it writes are
intentionally guessable.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "apps" / "api"))

from app.core.config import settings  # noqa: E402
from app.db.session import get_async_session_factory  # noqa: E402
from app.services.accounts import get_user_by_email, register_user  # noqa: E402


async def seed(email: str, password: str, name: str, workspace: str) -> int:
    if settings.is_production:
        print("Refusing to seed a production database.", file=sys.stderr)
        return 2

    session_factory = get_async_session_factory()
    async with session_factory() as session:
        existing = await get_user_by_email(session, email)
        if existing is not None:
            print(f"User {email} already exists (id={existing.id}); nothing to do.")
            return 0

        user, created_workspace = await register_user(
            session,
            email=email,
            password=password,
            name=name,
            workspace_name=workspace,
        )
        await session.commit()

    print("Seeded development account:")
    print(f"  email:     {email}")
    print(f"  password:  {password}")
    print(f"  user id:   {user.id}")
    print(f"  workspace: {created_workspace.name} ({created_workspace.id})")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", default="dev@voice-protocol.local")
    parser.add_argument("--password", default="devpassword123")
    parser.add_argument("--name", default="Dev User")
    parser.add_argument("--workspace", default="Development")
    args = parser.parse_args()
    return asyncio.run(seed(args.email, args.password, args.name, args.workspace))


if __name__ == "__main__":
    raise SystemExit(main())
