"""Shell completion script generation, derived from wl's commands and options."""

from . import refs
from .commands import COMMANDS

_BRANCH_SPECS = {
    "branch": "0 refs/heads:2 refs/remotes/origin:3",
    "up": "1 refs/remotes/origin:3",
    "close": "1 refs/heads:2 refs/remotes/origin:3",
}


def bash(value_flags, help_flags):
    all_cmds = " ".join(sorted([*COMMANDS, "commit-msg", "help"]))
    help_targets = " ".join(sorted([*COMMANDS, "commit-msg"]))
    value_patterns = []
    value_cases = []
    cmd_cases = []

    for name in sorted(COMMANDS):
        handler = COMMANDS[name]
        opts = " ".join(sorted(handler.OPTS | help_flags))
        for opt in sorted(handler.OPTS & value_flags.keys()):
            value_patterns.append(f"{name}:{opt}")
            _, choices = value_flags[opt]
            if choices:
                value_cases.append(
                    f'      {name}:{opt}) _wl_reply -W "{" ".join(choices)}" -- "$cur" ;;'
                )
            elif opt == "--prefix":
                value_cases.append(
                    f"      {name}:{opt}) compopt -o filenames 2>/dev/null || true; "
                    '_wl_reply -d -- "$cur" ;;'
                )
            else:
                value_cases.append(f"      {name}:{opt}) COMPREPLY=() ;;")

        if name in _BRANCH_SPECS:
            spec = _BRANCH_SPECS[name]
            cmd_cases.append(
                f"    {name})\n"
                f'      if [[ "$cur" == -* ]] || ((has_pos)); then\n'
                f'        _wl_reply -W "{opts}" -- "$cur"\n'
                f"      else\n"
                f'        _wl_branches "$cur" {spec}\n'
                f"      fi\n"
                f"      ;;"
            )
        elif hasattr(handler, "TARGET"):
            cmd_cases.append(
                f"    {name})\n"
                f"      if ((has_pos)); then\n"
                f"        COMPREPLY=()\n"
                f'      elif [[ "$cur" == -* ]]; then\n'
                f'        _wl_reply -W "{opts}" -- "$cur"\n'
                f"      else\n"
                f'        _wl_targets "$cur"\n'
                f"      fi\n"
                f"      ;;"
            )
        else:
            cmd_cases.append(f'    {name})\n      _wl_reply -W "{opts}" -- "$cur"\n      ;;')

    folds = " | ".join(f'"{prefix}"*' for prefix in refs.EXEMPT)
    help_opts = " ".join(sorted(help_flags))
    top_opts = " ".join(sorted(help_flags | {"--version"}))
    return "\n".join(
        [
            "# bash completion for wl",
            "",
            "# Branches of the namespaces starting with cur, matched here: compgen -W would expand",
            "# a ref name such as $(cmd).",
            "_wl_branches() {",
            '  local cur="$1" drop_main="$2" ns b',
            "  shift 2",
            "  COMPREPLY=()",
            "  while IFS= read -r b; do",
            '    case "$b" in',
            '      "" | HEAD | archive/*) continue ;;',
            '      main) [[ "$drop_main" == 1 ]] && continue ;;',
            "    esac",
            '    [[ "$b" == "$cur"* ]] && COMPREPLY+=("$b")',
            '  done < <(for ns in "$@"; do',
            '    git for-each-ref --format="%(refname:lstrip=${ns##*:})" "${ns%%:*}" 2>/dev/null',
            "  done | sort -u)",
            "}",
            "",
            "# Commits over origin/main, but folds and repeated subjects, oldest first, as",
            "# <sha>  # <subject>: a comment if inserted whole. Just <sha> once one is left.",
            "_wl_targets() {",
            '  local line subject cur="${1,,}"',
            "  local -A seen",
            "  COMPREPLY=()",
            "  while IFS= read -r line; do",
            '    subject="${line#*  # }"',
            '    case "$subject" in',
            f"      {folds}) continue ;;",
            "    esac",
            '    [[ -n "${seen[$subject]}" ]] && continue',
            "    seen[$subject]=1",
            '    [[ "$line" == "$cur"* ]] && COMPREPLY+=("$line")',
            (
                '  done < <(git -c log.showSignature=false log --reverse --format="%h  # %s" '
                "refs/remotes/origin/main..HEAD 2>/dev/null)"
            ),
            "  if ((${#COMPREPLY[@]} == 1)); then",
            '    COMPREPLY=("${COMPREPLY[0]%% *}")',
            "  else",
            "    compopt -o nosort 2>/dev/null || true",
            "  fi",
            "}",
            "",
            "_wl_reply() {",
            "  local line",
            "  COMPREPLY=()",
            "  while IFS= read -r line; do",
            '    COMPREPLY+=("$line")',
            '  done < <(compgen "$@")',
            "}",
            "",
            "_wl() {",
            "  COMPREPLY=()",
            '  local cur="${COMP_WORDS[COMP_CWORD]}"',
            '  local cword="$COMP_CWORD"',
            "",
            "  if ((cword == 1)); then",
            '    if [[ "$cur" == -* ]]; then',
            f'      _wl_reply -W "{top_opts}" -- "$cur"',
            "    else",
            f'      _wl_reply -W "{all_cmds}" -- "$cur"',
            "    fi",
            "    return",
            "  fi",
            "",
            '  local cmd="${COMP_WORDS[1]}"',
            '  local i w expect_val="" has_pos=0',
            "  for ((i = 2; i < cword; i++)); do",
            '    w="${COMP_WORDS[i]}"',
            '    if [[ -n "$expect_val" ]]; then',
            '      expect_val=""',
            "      continue",
            "    fi",
            '    case "$cmd:$w" in',
            f"      {' | '.join(value_patterns)})",
            '        expect_val="$w"',
            "        ;;",
            "      *:*)",
            '        [[ "$w" != -* ]] && has_pos=1',
            "        ;;",
            "    esac",
            "  done",
            "",
            '  if [[ -n "$expect_val" ]]; then',
            '    case "$cmd:$expect_val" in',
            *value_cases,
            "    esac",
            "    return",
            "  fi",
            "",
            '  case "$cmd" in',
            "    help)",
            '      if [[ "$cur" == -* ]]; then',
            f'        _wl_reply -W "{help_opts}" -- "$cur"',
            "      elif ((!has_pos)); then",
            f'        _wl_reply -W "{help_targets}" -- "$cur"',
            "      fi",
            "      ;;",
            "    completion)",
            '      if [[ "$cur" == -* ]]; then',
            f'        _wl_reply -W "{help_opts}" -- "$cur"',
            "      elif ((!has_pos)); then",
            '        _wl_reply -W "bash" -- "$cur"',
            "      fi",
            "      ;;",
            "    commit-msg)",
            '      if [[ "$cur" == -* ]]; then',
            f'        _wl_reply -W "{help_opts}" -- "$cur"',
            "      elif ((!has_pos)); then",
            "        compopt -o filenames 2>/dev/null || true",
            '        _wl_reply -f -- "$cur"',
            "      fi",
            "      ;;",
            *cmd_cases,
            "  esac",
            "}",
            "",
            "complete -F _wl wl",
        ]
    )
