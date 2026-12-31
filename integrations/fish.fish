set -g _oyster_common (path dirname (status filename))/common

function _oyster_preexec --on-event fish_preexec
    set -g _oyster_cwd "$PWD"
    set -g _oyster_line "$argv[1]"
end

function _oyster_history --on-event fish_prompt
    set -q _oyster_line; or return
    set -l line "$_oyster_line"
    set -e _oyster_line
    if set -q fish_private_mode
        return
    end
    if set -q fish_history; and test -z "$fish_history"
        return
    end
    if test "$history[1]" = "$line"
        printf %s "$line" | bash "$_oyster_common" history fish "$_oyster_cwd"
    end
end

if test "$OYSTER_TRANSIENT" = 1
    set -g fish_transient_prompt 1
end

function fish_prompt
    set -l rc $status
    if contains -- --final-rendering $argv
        printf '› '
        return
    end
    bash "$_oyster_common" prompt $rc "$CMD_DURATION"; or printf '> '
end
