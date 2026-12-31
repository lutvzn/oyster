_oyster_root=$ZDOTDIR
export ZDOTDIR=${OYSTER_ZDOTDIR:-$HOME}
[[ ! -r $ZDOTDIR/.zshrc ]] || source "$ZDOTDIR/.zshrc"
source "$_oyster_root/common"
autoload -Uz add-zsh-hook
zmodload zsh/datetime

_oyster_preexec() {
    if [[ -n $HISTFILE && $HISTFILE != /dev/null && $history[$HISTCMD] == "$1" ]]; then
        _oyster_record zsh "$PWD" "$1"
    fi
    _oyster_transient "$_oyster_raw" "$1"
    _oyster_start=$EPOCHREALTIME
}

_oyster_precmd() {
    local rc=$?
    local -i ms=0
    if [[ -n $_oyster_start ]]; then
        (( ms = (EPOCHREALTIME - _oyster_start) * 1000 ))
        unset _oyster_start
    fi
    _oyster_raw=$(_oyster_render "$rc" "$ms") || _oyster_raw='$ '
    _oyster_text=$(printf %s "${_oyster_raw//\%/%%}" | sed -E $'s/\033\\[[0-9;:]*m/%{&%}/g')
    if [[ -o promptsubst ]]; then
        PROMPT='${_oyster_text}'
    else
        PROMPT=$_oyster_text
    fi
}
add-zsh-hook preexec _oyster_preexec
add-zsh-hook precmd _oyster_precmd
