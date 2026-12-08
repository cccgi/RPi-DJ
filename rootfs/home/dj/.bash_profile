# Start the appliance compositor only for the physical dj login on tty1.
if [[ "$(id -un 2>/dev/null)" == dj && "$(tty 2>/dev/null)" == /dev/tty1 && $EUID -ne 0 && -z ${WAYLAND_DISPLAY:-} && -z ${DISPLAY:-} ]]; then
    if [[ ! -d ${XDG_RUNTIME_DIR:-} || -L ${XDG_RUNTIME_DIR:-} || ! -O ${XDG_RUNTIME_DIR:-} || "$(stat -c '%a' -- "$XDG_RUNTIME_DIR" 2>/dev/null)" != 700 ]]; then
        printf '%s\n' 'rpi-dj: XDG_RUNTIME_DIR is missing or invalid; remaining at maintenance shell.' >&2
    else
        _rpi_dj_boot_id_file=/proc/sys/kernel/random/boot_id
        _rpi_dj_boot_marker=/var/lib/rpi-dj/compositor-boot-id
        if [[ ! -f $_rpi_dj_boot_id_file || -L $_rpi_dj_boot_id_file || ! -r $_rpi_dj_boot_id_file ]]; then
            printf '%s\n' 'rpi-dj: kernel boot ID is unavailable; compositor autostart blocked.' >&2
        else
            IFS= read -r _rpi_dj_boot_id < "$_rpi_dj_boot_id_file"
            if [[ ! $_rpi_dj_boot_id =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]]; then
                printf '%s\n' 'rpi-dj: kernel boot ID is malformed; compositor autostart blocked.' >&2
            elif [[ ! -d /var/lib/rpi-dj || -L /var/lib/rpi-dj || ! -O /var/lib/rpi-dj ]]; then
                printf '%s\n' 'rpi-dj: compositor state directory is unsafe; compositor autostart blocked.' >&2
            elif [[ -e $_rpi_dj_boot_marker || -L $_rpi_dj_boot_marker ]]; then
                if [[ ! -f $_rpi_dj_boot_marker || -L $_rpi_dj_boot_marker || ! -O $_rpi_dj_boot_marker || "$(wc -l < "$_rpi_dj_boot_marker" 2>/dev/null)" != 1 ]]; then
                    printf '%s\n' 'rpi-dj: compositor boot marker is unsafe or malformed; compositor autostart blocked.' >&2
                else
                    IFS= read -r _rpi_dj_marked_boot_id < "$_rpi_dj_boot_marker"
                    if [[ ! $_rpi_dj_marked_boot_id =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]]; then
                        printf '%s\n' 'rpi-dj: compositor boot marker is malformed; compositor autostart blocked.' >&2
                    elif [[ $_rpi_dj_marked_boot_id == "$_rpi_dj_boot_id" ]]; then
                        printf '%s\n' 'rpi-dj: compositor already exited during this boot; remaining at maintenance shell.' >&2
                    else
                        _rpi_dj_marker_tmp=$(mktemp /var/lib/rpi-dj/.compositor-boot-id.XXXXXX) || _rpi_dj_marker_tmp=
                        if [[ -z $_rpi_dj_marker_tmp ]] || ! printf '%s\n' "$_rpi_dj_boot_id" > "$_rpi_dj_marker_tmp" || ! mv -f -- "$_rpi_dj_marker_tmp" "$_rpi_dj_boot_marker"; then
                            [[ -z $_rpi_dj_marker_tmp ]] || rm -f -- "$_rpi_dj_marker_tmp"
                            printf '%s\n' 'rpi-dj: cannot atomically update compositor boot marker; autostart blocked.' >&2
                        else
                            exec /usr/bin/sway --config /etc/rpi-dj/sway.conf
                        fi
                    fi
                fi
            else
                _rpi_dj_marker_tmp=$(mktemp /var/lib/rpi-dj/.compositor-boot-id.XXXXXX) || _rpi_dj_marker_tmp=
                if [[ -z $_rpi_dj_marker_tmp ]] || ! printf '%s\n' "$_rpi_dj_boot_id" > "$_rpi_dj_marker_tmp" || ! mv -f -- "$_rpi_dj_marker_tmp" "$_rpi_dj_boot_marker"; then
                    [[ -z $_rpi_dj_marker_tmp ]] || rm -f -- "$_rpi_dj_marker_tmp"
                    printf '%s\n' 'rpi-dj: cannot atomically create compositor boot marker; autostart blocked.' >&2
                else
                    exec /usr/bin/sway --config /etc/rpi-dj/sway.conf
                fi
            fi
        fi
    fi
fi
