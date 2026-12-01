#!/bin/sh
set -eu

user=${1:-${SUDO_USER:-}}
if [ "$(id -u)" -ne 0 ] || [ "$#" -gt 1 ] || [ -z "$user" ]; then
    echo "Usage: sudo sh deploy/install.sh LOGIN_USER" >&2
    exit 2
fi
case "$user" in
    *[!a-zA-Z0-9_-]*)
        echo "Invalid login user." >&2
        exit 2
        ;;
esac
if [ "$(id -u "$user")" -lt 1000 ]; then
    echo "Select an existing regular login user." >&2
    exit 2
fi

source_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$source_dir"
apt-get update
apt-get install -y python3-venv python3-tk fonts-nanum tzdata \
    xserver-xorg x11-xserver-utils xinput iw dbus polkitd libpam-systemd lightdm lightdm-gtk-greeter
systemctl unmask dbus.service systemd-logind.service
systemctl start dbus.service systemd-logind.service

app=/opt/pi-timetable
install -d -m 0755 "$app/dashboard" /usr/share/xsessions /etc/lightdm/lightdm.conf.d
install -m 0644 dashboard/*.py "$app/dashboard"
install -m 0644 requirements.txt "$app/requirements.txt"
python3 -m venv "$app/.venv"
"$app/.venv/bin/python" -m pip install -r "$app/requirements.txt"
"$app/.venv/bin/python" -m pip check
install -m 0755 deploy/session.sh /usr/local/bin/pi-timetable-session
install -m 0644 deploy/pi-timetable.desktop /usr/share/xsessions/pi-timetable.desktop
usermod -aG dialout "$user"
install -d -m 0755 /etc/udev/rules.d
cat > /etc/udev/rules.d/90-pi-timetable-backlight.rules <<EOF
ACTION=="add", SUBSYSTEM=="backlight", KERNEL=="10-0045", RUN+="/usr/bin/chown $user /sys%p/brightness"
EOF
udevadm control --reload-rules
backlight=/sys/class/backlight/10-0045/brightness
if [ -e "$backlight" ]; then
    chown "$user" "$backlight"
fi
install -m 0644 deploy/pi-timetable-parser-update.service \
    deploy/pi-timetable-parser-update.timer /etc/systemd/system/
install -d -m 0755 /etc/systemd/system/pi-timetable-parser-update.service.d
printf '[Service]\nUser=%s\n' "$user" \
    > /etc/systemd/system/pi-timetable-parser-update.service.d/account.conf

cat > /etc/polkit-1/rules.d/49-pi-timetable.rules <<EOF
polkit.addRule(function(action, subject) {
    if (subject.user === "$user" && subject.local && subject.active &&
        (action.id === "org.freedesktop.login1.power-off" ||
         action.id === "org.freedesktop.login1.power-off-multiple-sessions")) {
        return polkit.Result.YES;
    }
});
EOF

cat > /etc/lightdm/lightdm.conf.d/90-pi-timetable.conf <<EOF
[Seat:*]
user-session=pi-timetable
autologin-user=$user
autologin-user-timeout=0
autologin-session=pi-timetable
EOF

systemctl daemon-reload
systemctl enable --now pi-timetable-parser-update.timer
systemctl enable lightdm
systemctl set-default graphical.target
echo "Pi Timetable is configured for the next boot."
