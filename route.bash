# Shared by the interactive Bash hook and the standalone wslroute command.
# shellcheck shell=bash

__wslroute_read() {
    local result mode port rest
    __wr_mode=unknown
    __wr_url=
    result=$(/usr/bin/python3 -IS "$__wr_dir/probe.py" 2>/dev/null) || return 0
    IFS=' ' read -r mode port rest <<< "$result" || return 0
    case $mode in tun|proxy|waiting|unknown) ;; *) return 0 ;; esac
    [[ $port =~ ^[1-9][0-9]{0,4}$ && $port -le 65535 && -z $rest ]] || return 0
    __wr_mode=$mode
    __wr_url="http://127.0.0.1:$port"
}

__wslroute_manual() {
    local key value
    [[ -z ${ALL_PROXY-}${all_proxy-} ]] || return 0
    for key in http_proxy https_proxy HTTP_PROXY HTTPS_PROXY; do
        value=${!key-}
        [[ -z $value || ${value%/} == "$__wr_url" ]] || return 0
    done
    return 1
}

__wslroute_apply() {
    local key value attr
    __wr_policy=keep
    [[ ${__wr_paused-0} != 1 ]] || { __wr_policy=paused; return 0; }
    [[ $__wr_mode == tun || $__wr_mode == proxy ]] || return 0
    # Readonly or indirect proxy variables belong to the user's own shell policy.
    for key in http_proxy https_proxy HTTP_PROXY HTTPS_PROXY; do
        attr=
        if [[ -v $key ]]; then attr=${!key@a}; fi
        if [[ $attr == *r* || $attr == *a* || $attr == *A* || -R $key ]]; then
            __wr_policy=manual
            return 0
        fi
    done
    if __wslroute_manual; then
        __wr_policy=manual
    elif [[ $__wr_mode == proxy ]]; then
        export http_proxy="$__wr_url" https_proxy="$__wr_url"
        export HTTP_PROXY="$__wr_url" HTTPS_PROXY="$__wr_url"
        # Keep Windows and manually configured exclusions exactly as inherited.
        if [[ ! -v NO_PROXY && ! -v no_proxy ]]; then
            export NO_PROXY='localhost,127.0.0.1,::1' no_proxy='localhost,127.0.0.1,::1'
            __wr_added_bypass=1
        fi
        __wr_policy=proxy
        return 0
    else
        __wr_policy=tun
    fi
    # On TUN or a manual override, remove only the known endpoint, never custom ones.
    for key in http_proxy https_proxy HTTP_PROXY HTTPS_PROXY; do
        value=${!key-}
        if [[ ${value%/} == "$__wr_url" ]]; then unset "$key"; fi
    done
    if [[ ${__wr_added_bypass-0} == 1 ]]; then
        for key in no_proxy NO_PROXY; do
            if [[ ${!key-} == 'localhost,127.0.0.1,::1' ]]; then unset "$key"; fi
        done
        __wr_added_bypass=0
    fi
    return 0
}

__wslroute_sync() {
    __wr_routes=
    if [[ -r /proc/net/route ]]; then __wr_routes=$(</proc/net/route); fi
    __wslroute_read
    __wslroute_apply
    __wr_last=${EPOCHREALTIME//[.,]/}
}

__wslroute_auto() {
    local now=${EPOCHREALTIME//[.,]/} ttl=350000
    [[ ${__wr_paused-0} != 1 ]] || return 0
    # A changed routing table always invalidates the cache. The fast path uses
    # Bash builtins and no subprocess. Never cache an indeterminate state for long.
    if [[ ${__wr_mode-} == proxy || ${__wr_mode-} == tun ]]; then ttl=3000000; fi
    if [[ $now =~ ^[0-9]+$ && ${__wr_last-} =~ ^[0-9]+$ && -n ${__wr_routes-} ]] &&
        (( now >= __wr_last && now - __wr_last < ttl )) &&
        [[ -r /proc/net/route && $(</proc/net/route) == "$__wr_routes" ]]; then
        __wslroute_apply
        return 0
    fi
    __wslroute_sync
}

__wslroute_status() {
    local key value active=0 scope=none
    __wslroute_read
    for key in http_proxy https_proxy HTTP_PROXY HTTPS_PROXY; do
        value=${!key-}
        if [[ -n $value && ${value%/} == "$__wr_url" ]]; then (( ++active )); fi
    done
    if __wslroute_manual; then scope=manual
    elif (( active == 4 )); then scope=proxy
    elif (( active )); then scope=partial; fi
    printf 'mode=%s  environment=%s  hook=%s  paused=%s\n' \
        "$__wr_mode" "$scope" "${__wr_hook-standalone}" "${__wr_paused-0}"
    printf 'configured_endpoint=%s  matched_http_vars=%s/4\n' "${__wr_url:-unknown}" "$active"
    if [[ $__wr_mode == waiting || $__wr_mode == unknown ]]; then
        printf 'No verified route choice. Existing variables are preserved.\n'
    fi
}

__wslroute_invoke() {
    local arg
    # Only ordinary interactive Codex and execution commands need daemon isolation.
    if [[ ${1##*/} == codex && $__wr_policy == proxy ]]; then
        local program=$1
        shift
        case ${1-} in app-server|mcp-server|mcp|remote-control|login|logout|completion|features|doctor|debug|--help|-h|-V|--version)
            command -- "$program" "$@"; return $? ;;
        esac
        for arg in "$@"; do
            [[ $arg != -- ]] || break
            case $arg in --no-daemon|--remote|--remote=*|app-server|mcp-server)
                command -- "$program" "$@"; return $? ;; esac
        done
        command -- "$program" --no-daemon "$@"
    else
        command -- "$@"
    fi
}

__wslroute_cli() {
    case ${1:-status} in
        status) __wslroute_status ;;
        doctor)
            __wslroute_status
            /usr/bin/python3 -IS "$__wr_dir/probe.py" check-config || return 1
            /usr/sbin/ip -4 route show default
            /usr/bin/awk '$1=="nameserver"{print "resolver=" $2}' /etc/resolv.conf
            /usr/bin/systemctl --no-pager show -p Id -p ActiveState aurora-wsl-tun-mtu.service aurora-wsl-tun-dns.service 2>/dev/null || :
            ;;
        refresh|pause|resume)
            if [[ -z ${__wr_hook-} ]]; then
                printf 'Use this command in a Bash session with the hook installed.\n' >&2
                return 2
            fi
            case $1 in
                pause) __wr_paused=1 ;;
                resume) __wr_paused=0; __wslroute_sync ;;
                refresh) __wslroute_sync ;;
            esac
            __wslroute_status ;;
        run)
            shift
            if [[ ${1-} == -- ]]; then shift; fi
            if (( ! $# )); then printf 'Usage: wslroute run -- COMMAND [ARG ...]\n' >&2; return 2; fi
            ( __wslroute_sync; __wslroute_invoke "$@" ) ;;
        uninstall)
            /usr/bin/python3 -IS "$__wr_dir/manage.py" uninstall ;;
        -h|--help|help)
            printf '%s\n' 'wslroute status | doctor | refresh | pause | resume | run -- COMMAND [ARG ...] | uninstall' ;;
        *) printf 'Unknown command. Try wslroute help.\n' >&2; return 2 ;;
    esac
}
