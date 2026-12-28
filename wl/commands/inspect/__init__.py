"""Read-only inspection commands."""

from . import dirty, ds, env, files, history, news, patch, status, tips, worklog

COMMANDS = {
    "status": status,
    "dirty": dirty,
    "files": files,
    "ds": ds,
    "worklog": worklog,
    "history": history,
    "patch": patch,
    "news": news,
    "tips": tips,
    "env": env,
}
