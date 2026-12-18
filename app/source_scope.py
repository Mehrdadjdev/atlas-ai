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


# Only relax the location check for explicitly illustrative, delimited literals.
_EXAMPLE_LITERAL = re.compile(
    r"""\b(?:such as|like|for example)\s*,?\s*(?P<quote>[`"'])(?P<value>[^\r\n]+?)(?P=quote)""",
    re.IGNORECASE,
)
_ACCESS = re.compile(
    r"\b(?:access|open|read|fetch|download|visit|browse|load|retrieve|inspect|"
    r"connect|upload|send|run|execute|compare|verify|test|check|follow)\b",
    re.IGNORECASE,
)


# Narrow exceptions for documentation phrases. A second action elsewhere
# in the question still prevents masking.
_DESCRIPTIVE = re.compile(
    r"\bdoes (?:the )?(?:upload )?service check\b"
    r"|(?<![\w.-])(?:[\w.-]+/)*[\w.-]+\.(?:md|pdf|txt)\b"
    r"|\bupload (?:(?:file |size )?limits?|service|policy|settings|quota)\b"
    r"|\b(?:checks|jobs|tasks) run\b",
    re.IGNORECASE,
)


def mask_location_examples(
    question: str,
    *,
    keep_type: bool = False,
    contextual_verbs: bool = False,
    extended: bool = False,
) -> str:
    """Replace example locations before routing. Leave ambiguous requests for the scope check."""

    def replace(match: re.Match[str]) -> str:
        value = match["value"]
        if _LOCAL.match(value):
            marker = "[example path]"
        elif _EXTERNAL.match(value):
            marker = "[example URL]"
        else:
            return match.group()
        if keep_type:
            # Only emit known type tokens, never arbitrary pieces of the literal.
            scheme = value.partition("://")[0].lower()
            suffix = value.split("?", 1)[0].split("#", 1)[0].rpartition(".")[2].lower()
            if "://" in value and scheme in {"http", "https", "ftp", "s3", "file"}:
                marker = f"[{scheme.upper()} example]"
            elif suffix in {"pdf", "txt", "md", "csv", "png", "zip"} or (
                extended and suffix in {"yaml", "yml", "toml", "json", "xml"}
            ):
                marker = f"[example .{suffix} file]"
        return match.group()[: match.start("quote") - match.start()] + marker

    masked = _EXAMPLE_LITERAL.sub(replace, question)
    scan = _DESCRIPTIVE.sub("", masked) if contextual_verbs else question
    return question if _ACCESS.search(scan) else masked
