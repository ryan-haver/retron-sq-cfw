#!/bin/sh
# PID 1 in tests/smoke_sd.py. The only disk is a private sparse file.
[ "$$" = 1 ] && [ -f /sq-test/fixture ] || exit 1
export PATH=/usr/bin:/bin:/sbin:/usr/sbin HOME=/root LC_ALL=C XDG_RUNTIME_DIR=/run
mount -t devtmpfs devtmpfs /dev
exec </dev/console >/dev/console 2>&1
finish() {
    sync
    poweroff -f
}
failed() {
    echo "SQ SD failed: $*"
    cat /proc/mounts /proc/partitions /run/retron/storage.log 2>/dev/null
    dmesg | tail -8
    if [ -r /tmp/check.log ]; then
        grep -iE 'error|SRAM|saving|SQ check|menu|autoconf' /tmp/check.log | tail -16
    elif [ -r /tmp/menu.log ]; then
        grep -iE 'error|Loading dynamic|SQ check|Saved successfully|overrides found|gpSP' /tmp/menu.log | tail -20
    elif [ -r /tmp/game.log ]; then
        grep -iE 'gamepad|joypad|input|error|SRAM|saving|overrides|load' /tmp/game.log | tail -20
    fi
    finish
}
mount -t proc proc /proc || failed proc
mount -t sysfs sysfs /sys || failed sysfs
mount -t tmpfs tmpfs /tmp || failed tmp
mount -t tmpfs tmpfs /run || failed run
for file in /sq-test/*.ko; do
    insmod "$file" || failed modules
done
tries=0
until [ -b /dev/mmcblk0p6 ]; do
    tries=$((tries + 1))
    [ "$tries" -lt 50 ] || failed "no virtual mmc"
    sleep 0.1
done
echo "SQ SD before: $(cat /sys/class/block/mmcblk0p6/size)"
/etc/init.d/S21mountall.sh start || failed S21
. /etc/retron-storage.sh
userdata_ready || failed userdata
cat /run/retron/storage.log
# The guest has no display. Supply only an HDMI connection and the marker
# normally left by the finished draw. Use the card's BusyBox for the timer.
if grep -q 'splash.time' /etc/init.d/S12splash 2>/dev/null; then
    mkdir /tmp/test-hdmi
    echo connected > /tmp/test-hdmi/status
    sed 's|^hdmi=/sys/.*|hdmi=/tmp/test-hdmi|' /etc/init.d/S12splash > /tmp/timing
    read -r shown _ < /proc/uptime
    printf '%s 0\n' "$shown" > /run/retron/splash.time
    sh /tmp/timing handoff || failed "splash handoff"
    read -r finish_time _ < /proc/uptime
    awk -v a="$shown" -v b="$finish_time" 'BEGIN {exit !(b-a>=2.95 && b-a<8)}' ||
        failed "splash timing $shown to $finish_time"
    [ ! -e /run/retron/splash.time ] || failed "stale splash marker"
    grep -q '^SQ splash hold ' /run/retron/splash.log || failed "missing splash hold"
    echo "SQ splash handoff passed ($shown to $finish_time)"
fi
/usr/bin/sq-report READY || failed READY
if [ -x /usr/bin/sq-boot-copy ]; then
    /usr/bin/sq-boot-copy > /run/retron/boot-copy.log 2>&1 ||
        { cat /run/retron/boot-copy.log; failed "kernel backup"; }
    cat /run/retron/boot-copy.log
fi
/usr/bin/sq-report LATE || failed LATE
/usr/bin/sq-report EXIT || failed EXIT
for phase in START READY LATE EXIT; do
    f="/userdata/SQREPORT/B$(($(cat /run/retron/report.number)%4))$phase.TXT"
    if ! grep -qx "phase=$phase" "$f" || ! grep -qx '\[end\]' "$f"; then
        failed "missing $phase"
    fi
done
echo "SQ SD reports: $(cat /run/retron/report.number)"
if [ -x /sq-test/pad ]; then
    for name in hid hid-generic uhid; do insmod "/sq-test/hid/$name.ko" || failed hid; done
    mkdir -p /run/udev
    /sbin/udevd --daemon --children-max=3 || failed udev
    udevadm trigger --type=subsystems --action=add
    udevadm trigger --type=devices --action=add
    boot=$(cat /run/retron/report.number)
    if [ "$boot" = 1 ] && [ -f /sq-test/switch-cores ]; then
        touch /tmp/menu-test
        if [ -f /sq-test/history ]; then touch /tmp/menu-history; fi
    fi
    /sq-test/pad &
    pad_pid=$!
    sleep 1
    udevadm settle --timeout=5
    game="/userdata/rom/SQ Path.gba"
    roms_ready && game="/mnt/sdcard/Roms/Nintendo - Game Boy Advance/SQ Path.gba"
    # Keep the real input profiles and save directories, replace unavailable
    # physical A/V devices in a temporary copy of the release configuration.
    sed '/^video_driver =/d; /^audio_driver =/d; /^video_threaded =/d; /^video_vsync =/d; /^video_fullscreen =/d; /^audio_enable =/d; /^auto_overrides_enable =/d' \
        /userdata/retroarch/retroarch.cfg > /tmp/bench.cfg
    cat >>/tmp/bench.cfg <<'EOF'
video_driver = "null"
audio_driver = "null"
audio_enable = "false"
video_vsync = "false"
video_fullscreen = "false"
video_threaded = "false"
auto_overrides_enable = "false"
EOF
    if [ -f /tmp/menu-test ]; then
        # Keep real overrides. Starting each emulator in a fresh process
        # misses the menu's unload, reconfiguration and reinitialization.
        sed -i '/^rgui_browser_directory =/d; /^log_verbosity =/d; /^auto_overrides_enable =/d' /tmp/bench.cfg
        cat >>/tmp/bench.cfg <<'EOF'
auto_overrides_enable = "true"
log_verbosity = "true"
rgui_browser_directory = "/mnt/sdcard/Roms"
EOF
        HOME=/userdata XDG_CONFIG_HOME=/userdata /usr/bin/retroarch -v -c /tmp/bench.cfg \
            --menu > /tmp/menu.log 2>&1 &
        menu_pid=$!
        touch /tmp/menu-start
        count=0
        while kill -0 "$menu_pid" 2>/dev/null && [ ! -f /tmp/menu-done ] && [ "$count" -lt 100 ]; do
            sleep 1
            count=$((count+1))
        done
        [ -f /tmp/menu-done ] || failed "frontend stopped or missed menu input"
        expected='sqcheck mgba gpsp '
        if [ -f /tmp/menu-history ]; then
            # Check before sending TERM. Otherwise a stuck menu can pass
            # because the termination handler also writes the battery file.
            expected="${expected}gpsp "
            [ "$(grep -Fc 'Saved successfully to "/userdata/saves/SQ Path.srm"' /tmp/menu.log)" -ge 3 ] ||
                failed "History did not close using the first two Down presses"
            [ "$(grep -Fc 'Unloading game..' /tmp/menu.log)" -ge 4 ] ||
                failed "History game still loaded"
            # Confirm the playlist path ran once and the final save and
            # unload belong to that launch, not an earlier core switch.
            awk '
                index($0, "[Menu]: SQ playlist Quick Menu queued.") { runs++ }
                runs && index($0, "Saved successfully to \"/userdata/saves/SQ Path.srm\"") { saved=1 }
                saved && index($0, "Unloading game..") { closed=1 }
                END { exit !(runs==1 && closed) }
            ' /tmp/menu.log || failed "History launch, save or close missing"
            echo "SQ History close passed"
        fi
        kill -TERM "$menu_pid" || failed "frontend stopped before quit"
        wait "$menu_pid" || failed "frontend quit"
        loaded=$(sed -n 's|.*Loading dynamic libretro core from: "/usr/lib/libretro/\([a-z0-9]*\)_libretro\.so".*|\1|p' /tmp/menu.log | tr '\n' ' ')
        [ "$loaded" = "$expected" ] || failed "unexpected core order $loaded"
        grep -q 'SQ check input 002 ' /tmp/menu.log || failed "no Y in menu exercise"
        [ "$(grep -Fc 'Saved successfully to "/userdata/saves/SQ Path.srm"' /tmp/menu.log)" -ge 2 ] ||
            failed "two SQ Path save writes required"
        echo "SQ menu core switch passed ($loaded)"
        echo "SQ menu toggle passed"
        core=gpsp
    elif [ "$boot" = 1 ]; then
        touch /tmp/move
        core=mgba
    else
        core=gpsp
    fi
    if [ ! -f /tmp/menu-test ]; then
        HOME=/userdata XDG_CONFIG_HOME=/userdata /usr/bin/retroarch -v -c /tmp/bench.cfg \
            --max-frames=100 -L "/usr/lib/libretro/${core}_libretro.so" "$game" > /tmp/game.log 2>&1 ||
            failed "$core"
    fi
    save='/userdata/saves/SQ Path.srm'
    score=$(hexdump -s 4 -n 1 -e '1/1 "%u"' "$save")
    [ "$score" = 1 ] || failed "score $score on boot $boot"
    echo "SQ Path saved $score from $core on boot $boot"
    if [ -s /sq-test/motion ]; then
        # The virtual SQ pad cycles Right+A and neutral on boot one. It
        # stays neutral on boot two. The host checks the unmounted saves.
        frames=512
        if [ "$boot" = 2 ]; then frames=40; fi
        # Keep the old unpaced case as the control. With null audio and
        # video a fast guest can run many frames between 50 ms pad events.
        motion_cfg=/tmp/bench.cfg
        motion_mode=free
        if [ -f /sq-test/pace-motion ]; then
            motion_cfg=/tmp/motion.cfg
            sed '/^fastforward_ratio *=/d' /tmp/bench.cfg > "$motion_cfg" || failed "motion config"
            echo 'fastforward_ratio = "1.0"' >> "$motion_cfg" || failed "motion limit"
            motion_mode=paced
        fi
        while read -r player program; do
            read -r started _ < /proc/uptime
            HOME=/userdata XDG_CONFIG_HOME=/userdata /usr/bin/retroarch -v -c "$motion_cfg" \
                --max-frames="$frames" -L "/usr/lib/libretro/${player}_libretro.so" \
                "/sq-test/$program" </dev/null >/tmp/game.log 2>&1 || failed "$program"
            read -r stopped _ < /proc/uptime
            echo "SQ Motion run $motion_mode $frames $started $stopped $program"
            kill -0 "$pad_pid" 2>/dev/null || failed "pad exited during $program"
            [ -s "/userdata/saves/${program%.*}.srm" ] || failed "no save from $program"
        done < /sq-test/motion
    fi
    if [ "$boot" = 1 ] && [ ! -f /tmp/menu-test ]; then
        rm -f /tmp/move
        sleep 0.3
        touch /tmp/marker
        # With both A/V drivers disabled the frame rate is unbounded. Stop
        # after the final observed input, using the tested 1.16 exit handler.
        HOME=/userdata XDG_CONFIG_HOME=/userdata /usr/bin/retroarch -v -c /tmp/bench.cfg \
            --max-frames=100000 -L /usr/lib/libretro/sqcheck_libretro.so \
            "/userdata/rom/SQ Hardware Check.sqtest" > /tmp/check.log 2>&1 &
        check_pid=$!
        count=0
        while kill -0 "$check_pid" 2>/dev/null && [ "$count" -lt 75 ]; do
            grep -q 'SQ check input 200 ' /tmp/check.log && break
            count=$((count + 1))
            sleep 0.2
        done
        kill -TERM "$check_pid" 2>/dev/null || :
        wait "$check_pid" || failed "SQ Check"
        rm -f /tmp/marker
        grep 'SQ check input' /tmp/check.log | tail -12
        grep 'SQ check status ROMS .*LOG OK  KERNEL OK' /tmp/check.log ||
            failed "live report status unavailable"
        grep -q 'SQ check input 002 ' /tmp/check.log || failed "no Y"
        if grep -q 'SQ check input 010 ' /tmp/check.log; then failed "menu did not pause"; fi
        grep -q 'SQ check input 200 ' /tmp/check.log || failed "menu did not resume"
        echo "SQ menu toggle passed"
    elif [ "$boot" != 1 ]; then
        value=$(hexdump -s 4 -n 1 -e '1/1 "%u"' "/userdata/saves/SQ Hardware Check.srm")
        [ "$value" -ge 1 ] || failed "missing marker"
        echo "SQ check marker persisted"
    fi
    udevadm control --exit
fi
if roms_ready; then
    file="/mnt/sdcard/Roms/SQ Hardware Check.sqtest"
    grep -qx 'SQ self-test v1' "$file" || failed "long names"
    cmp "/mnt/sdcard/Roms/Nintendo - Game Boy Advance/SQ Path.gba" \
        "/userdata/rom/SQ Path.gba" || failed "GBA readback"
    # Exercise the real archive logic and BusyBox applets on a read-only FAT
    # fixture. This checks p6 against its own identity, never simulates the
    # unverified cartridge USB protocol or changes the shipped script.
    # Keep the reference literal until the temporary script runs.
    # shellcheck disable=SC2016
    sed 's|^\. /etc/retron-storage.sh$|. /etc/retron-storage.sh\nCART=$ROMS|' \
        /usr/bin/sq-archive > /tmp/archive-test
    source="/mnt/sdcard/Roms/Nintendo - Game Boy Advance/SQ Path.gba"
    dest=$(sh /tmp/archive-test mmcblk0p6 "$source" --launch) || failed "FAT copy"
    cmp "$source" "$dest" || failed "FAT archive mismatch"
    echo "SQ archive verified"
    if [ -f "$ROMS/.gba" ]; then
        # --untitled adds only this extra test file to the VM's FAT image.
        # Replace USB discovery with the already verified read-only p6.
        # Exercise the packed selection loop and archive in both modes.
        {
            cat <<'SCRIPT'
. /etc/retron-storage.sh
roms_ready || exit 2
CART=$ROMS
candidate=mmcblk0p6
reject() { echo "$*" >&2; exit 1; }
SCRIPT
            sed -n '/^game=$/,$p' /usr/bin/cartridge_mount.sh |
                sed 's|/usr/bin/sq-archive|sh /tmp/archive-test|g'
        } > /tmp/reader-test
        for mode in archive probe; do
            result=0
            sh /tmp/reader-test "$mode" > /tmp/selection 2>/tmp/reader-log || result=$?
            case "$mode:$result" in
                archive:0|probe:1) ;;
                *) cat /tmp/reader-log; failed "untitled $mode status $result" ;;
            esac
            if [ -s /tmp/selection ] ||
                ! grep -Fxq 'Verified untitled cartridge backup. Menu only.' /tmp/reader-log; then
                failed "untitled game selected or unverified"
            fi
        done
        if ! roms_ready || ! cmp "$source" "$ROMS/.gba"; then failed "untitled source changed"; fi
        echo "SQ untitled backup verified"
    fi
    for subdir in "Game Boy" "Game Boy Color" "Game Boy Advance" "Nintendo Entertainment System" "Super Nintendo Entertainment System"; do
        [ -d "/mnt/sdcard/Roms/Nintendo - $subdir" ] || failed "$subdir"
    done
    echo "SQ SD mounted read-only"
    # In the isolated guest only, use the already verified test FAT volume
    # to exercise the stock userspace's mountinfo, fdinfo and real umount.
    # Never change the firmware's physical USB identity policy.
    if command -v release_fat_mount >/dev/null; then
        (
            CART=$ROMS
            disk=$(block_id mmcblk0p6) || exit 1
            mid=$(mount_state "$CART" "$disk" vfat ro identify) || exit 1
            if release_fat_mount "$((mid + 1)):$disk"; then exit 1; fi
            roms_ready && release_fat_mount "$mid:$disk" || exit 1
            if release_fat_mount "$mid:$disk"; then exit 1; fi
            check_media mmcblk0p6 "$ROMS" vfat ro mount && roms_ready
        ) || failed "guarded reader release"
        echo "SQ reader release verified"
    fi
    umount /mnt/sdcard || failed "unmount ROMS"
else
    echo "SQ SD local only"
fi
if command -v release_userdata >/dev/null; then
    # Use the same guarded unmount and restart paths as Quit and Reset.
    release_userdata || failed "guarded Quit"
    [ -f /run/retron/userdata.unmounted ] || failed "missing unmount marker"
    if userdata_ready; then failed "Quit left userdata mounted"; fi
    if ! resume_userdata || ! userdata_ready; then failed "guarded restart"; fi
    [ ! -e /run/retron/userdata.unmounted ] || failed "unmount marker survived restart"
    grep -qx "phase=EXIT" "/userdata/SQREPORT/B$(($(cat /run/retron/report.number)%4))EXIT.TXT" ||
        failed "lost EXIT report after remount"
    release_userdata || failed "second guarded Quit"
    echo "SQ SD clean Quit and restart passed"
else
    umount /userdata || failed "unmount userdata"
fi
echo "SQ SD complete"
finish
