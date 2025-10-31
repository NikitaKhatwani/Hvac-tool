from datetime import UTC, datetime, timedelta

from core.auth import create_access_token

payload = {
    "sub": "you@example.com",
    "tenant": "team-123",  # omit or change for admin users
    # "roles": ["admin"],  # include "admin" to bypass tenant scoping
    "iat": datetime.now(UTC),
}
token = create_access_token(payload, expires_delta=timedelta(hours=1))
print(token)
