"""Update artifact kinds based on file extensions

Revision ID: 0003
Revises: 0002
Create Date: 2025-10-29

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Update artifact kinds based on file extensions."""
    # Update IDF files
    op.execute(
        """
        UPDATE artifacts
        SET kind = 'idf'
        WHERE filename LIKE '%.idf'
        """
    )

    # Update SQL files
    op.execute(
        """
        UPDATE artifacts
        SET kind = 'sql'
        WHERE filename LIKE '%.sql'
        """
    )

    # Update CSV files
    op.execute(
        """
        UPDATE artifacts
        SET kind = 'csv'
        WHERE filename LIKE '%.csv' OR filename LIKE '%.tsv'
        """
    )

    # Update HTML files
    op.execute(
        """
        UPDATE artifacts
        SET kind = 'html'
        WHERE filename LIKE '%.html' OR filename LIKE '%.htm'
        """
    )

    # Update log files
    op.execute(
        """
        UPDATE artifacts
        SET kind = 'log'
        WHERE filename LIKE '%.log' OR filename LIKE '%.err' OR filename LIKE '%.out'
        """
    )

    # Update remaining files to 'other'
    op.execute(
        """
        UPDATE artifacts
        SET kind = 'other'
        WHERE kind NOT IN ('idf', 'sql', 'csv', 'html', 'log')
        """
    )


def downgrade() -> None:
    """Revert artifact kinds to generic 'output' for non-IDF files."""
    op.execute(
        """
        UPDATE artifacts
        SET kind = 'output'
        WHERE kind IN ('sql', 'csv', 'html', 'log', 'other')
        """
    )
