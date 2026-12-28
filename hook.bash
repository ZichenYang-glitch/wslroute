# shellcheck shell=bash
# Sourced as the last part of an interactive WSL Bash profile.
[[ $- == *i* && -z ${__wr_hook-} && ${BASH_VERSINFO[0]} -ge 5 ]] || return 0
[[ -r /proc/sys/kernel/osrelease ]] || return 0
case $(</proc/sys/kernel/osrelease) in *[Mm]icrosoft*) ;; *) return 0 ;; esac
__wr_dir=${BASH_SOURCE[0]%/*}
[[ -r "$__wr_dir/route.bash" && -r "$__wr_dir/probe.py" ]] || return 0
. "$__wr_dir/route.bash" || return 0
__wr_paused=0
__wr_hook=startup
__wr_armed=0
__wslroute_sync

# On a re-source, retire only the two wrappers installed by the earlier version.
if declare -F _aurora_wsl_cli_proxy >/dev/null; then
    for __wr_name in codex peri; do
        if [[ $(declare -f "$__wr_name") == *_aurora_wsl_cli_proxy* ]]; then
            unset -f "$__wr_name"
        fi
    done
    unset __wr_name
fi
function wslroute { __wslroute_cli "$@"; }
if [[ $(type -t codex) == file ]]; then
    function codex () (
        __wslroute_sync
        __wslroute_invoke codex "$@"
    )
fi

__wslroute_arm() {
    local previous=$?
    __wr_armed=1
    return "$previous"
}
__wslroute_prompt() {
    local previous=$?
    __wslroute_auto
    return "$previous"
}

# A command string like 'bash -ic ...' only needs the initial refresh.
if [[ -z ${BASH_EXECUTION_STRING-} ]]; then
    if [[ -n ${bash_preexec_imported-} || -n ${__bp_imported-} ]]; then
        preexec_functions+=(__wslroute_auto)
        __wr_hook=bash-preexec
    elif [[ $(declare -p PROMPT_COMMAND 2>/dev/null) == 'declare -'*r*' PROMPT_COMMAND'* ]]; then
        __wr_hook=startup
    elif [[ -z ${1-} && -z $(trap -p DEBUG) && $- != *T* && $- != *x* ]] && ! shopt -q extdebug; then
        # Arm once after each prompt. Checking before input execution covers an
        # idle prompt when the user switches network modes. Never chain via eval.
        if [[ -n ${PROMPT_COMMAND-} ]]; then
            PROMPT_COMMAND+=(__wslroute_arm)
        else
            PROMPT_COMMAND=__wslroute_arm
        fi
        trap 'if [[ ${__wr_armed-0} == 1 && $BASH_SUBSHELL == 0 ]]; then __wr_armed=0; __wslroute_auto; fi' DEBUG
        __wr_hook=preexec
    else
        # Leave an existing debugger, prompt plugin or VS Code trap intact.
        if [[ -n ${PROMPT_COMMAND-} ]]; then
            PROMPT_COMMAND+=(__wslroute_prompt)
        else
            PROMPT_COMMAND=__wslroute_prompt
        fi
        __wr_hook=prompt
    fi
fi
return 0
