"""Read-only inspection commands."""

from . import dirty, ds, files, news, patch, status, tips, worklog

COMMANDS = {
    "status": status,
    "dirty": dirty,
    "files": files,
    "ds": ds,
    "worklog": worklog,
    "patch": patch,
    "news": news,
    "tips": tips,
}
