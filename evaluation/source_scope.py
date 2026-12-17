"""Experimental text-only source check. Never resolve a path or fetch a URL."""

import re
from typing import Literal

# Indexed IDs may contain relative folders. Absolute paths and explicit
# filesystem references do not identify an indexed document.
_LOCAL = re.compile(
    r"(?:^|[\s(\"'`])(?:file:|[a-z]:[\\/]|\\\\|(?:~|\.{1,2})?/[^/\s])",
    re.IGNORECASE,
)
_LOCAL_DESCRIPTION = re.compile(
    r"\b(?:unindexed|local (?:file|copy|disk|drive|folder)|"
    r"(?:my|your|the) (?:downloads(?: folder)?|desktop|laptop|computer|hard drive))\b",
    re.IGNORECASE,
)
_EXTERNAL = re.compile(
    r"(?:https?|ftp|s3)://|\bwww\."
    r"|\b(?:from|on|at|via|visit|check|open|search|browse) (?:the )?"
    r"(?:(?:live|public|vendor|manufacturer|company|support|official|status) )*"
    r"(?:website|web site|web|portal|internet|online drive)\b"
    r"|\b(?:from|via|on) (?:my |the )?(?:google drive|dropbox|onedrive)\b",
    re.IGNORECASE,
)


def unsupported_location(question: str) -> Literal["local", "external"] | None:
    text = " ".join(question.split())
    # Questions about a location can be answered from documentation. Require
    # a named file or a request to access the location for prose-only matches.
    if _LOCAL.search(text) or (
        _LOCAL_DESCRIPTION.search(text)
        and re.search(
            r"\.(?:pdf|txt|md)\b|\b(?:read|open|fetch|access|unindexed)\b",
            text,
            re.IGNORECASE,
        )
    ):
        return "local"
    if _EXTERNAL.search(text):
        return "external"
    return None
