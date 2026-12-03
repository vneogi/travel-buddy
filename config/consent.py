"""SPEC-43 Gap 7: consent notice version and grant lifetime (code constants).

The optional purpose set lives in services/consent.py (OPTIONAL_PURPOSES).
The owner bumps NOTICE_VERSION when the notice text changes; a grant made
under an older version stops counting. Not environment variables: the
deploy command never changes.
"""

NOTICE_VERSION = "2026-12-02-1"
GRANT_TTL_DAYS = 365
