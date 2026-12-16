#!/bin/sh
#
# /userdata/test_hotplug.sh
# Embedded USB Hotplug & libinput Diagnostic Utility for RetroN SQ (v3.8.48)
# Designed to monitor controller registrations, udev properties, and Weston bindings.
#

export PATH=/usr/local/bin:/usr/bin:/bin:/usr/local/sbin:/usr/sbin:/sbin

WESTON_LOG="/tmp/weston.log"
INPUT_DIR="/dev/input"

# Terminal coloring
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

clear
echo -e "${CYAN}=====================================================================${NC}"
echo -e "${YELLOW}       RetroN SQ USB Hotplug & libinput Diagnostic Monitor${NC}"
echo -e "${CYAN}=====================================================================${NC}"
echo -e "System: $(uname -a 2>/dev/null || echo 'Linux RK3128 Target')"
echo -e "Watching: ${BLUE}${INPUT_DIR}${NC} for device node changes..."
echo -e "Watching: ${BLUE}${WESTON_LOG}${NC} for Weston/libinput events..."
echo -e "${CYAN}=====================================================================${NC}"

# Function to print device capabilities and udev metadata
inspect_device_node() {
    local node="$1"
    if [ ! -e "$node" ]; then
        return
    fi

    echo -e "\n${GREEN}[+] New Input Node Detected: ${node}${NC}"
    echo -e "------------------------------------------------------------"
    
    # Query udev database for this specific device
    if [ -x /bin/udevadm ] || [ -x /usr/bin/udevadm ]; then
        local name=$(udevadm info -q property -n "$node" 2>/dev/null | grep -E 'ID_MODEL=|ID_NAME=' | head -n 1 | cut -d= -f2)
        local vid=$(udevadm info -q property -n "$node" 2>/dev/null | grep 'ID_VENDOR_ID=' | cut -d= -f2)
        local pid=$(udevadm info -q property -n "$node" 2>/dev/null | grep 'ID_MODEL_ID=' | cut -d= -f2)
        local is_js=$(udevadm info -q property -n "$node" 2>/dev/null | grep 'ID_INPUT_JOYSTICK=' | cut -d= -f2)
        local is_key=$(udevadm info -q property -n "$node" 2>/dev/null | grep 'ID_INPUT_KEY=' | cut -d= -f2)

        [ -n "$name" ] && echo -e "  ${BLUE}Product Name:${NC}  $name"
        [ -n "$vid" ] && [ -n "$pid" ] && echo -e "  ${BLUE}USB Hardware:${NC}  Vendor=0x$vid, Product=0x$pid"
        
        echo -n -e "  ${BLUE}Device Type :${NC}  "
        if [ "$is_js" = "1" ]; then
            echo -e "${GREEN}JOYSTICK/GAMEPAD${NC}"
        elif [ "$is_key" = "1" ]; then
            echo -e "KEYBOARD/BUTTONS"
        else
            echo -e "UNKNOWN"
        fi
        
        # Display raw parent properties
        echo -e "  ${BLUE}Udev Properties:${NC}"
        udevadm info -q property -n "$node" 2>/dev/null | grep -E 'ID_INPUT|ID_BUS|ID_PATH' | sed 's/^/    /'
    else
        # Fallback if udevadm is missing
        local sysname=$(basename "$node")
        local syspath="/sys/class/input/$sysname/device"
        if [ -d "$syspath" ]; then
            local name=$(cat "$syspath/name" 2>/dev/null)
            local vid=$(cat "$syspath/id/vendor" 2>/dev/null)
            local pid=$(cat "$syspath/id/product" 2>/dev/null)
            [ -n "$name" ] && echo -e "  ${BLUE}Product Name:${NC}  $name"
            [ -n "$vid" ] && [ -n "$pid" ] && echo -e "  ${BLUE}USB Hardware:${NC}  Vendor=0x$vid, Product=0x$pid"
        else
            echo -e "  ${RED}[!] udevadm and sysfs info not accessible for this node.${NC}"
        fi
    fi
    echo -e "------------------------------------------------------------"
}

# Function to dump current active inputs on startup
dump_current_devices() {
    echo -e "\n${YELLOW}[*] Scanning current active input devices...${NC}"
    for dev in "${INPUT_DIR}"/event* "${INPUT_DIR}"/js*; do
        if [ -e "$dev" ]; then
            inspect_device_node "$dev"
        fi
    done
}

# Call dump on start
dump_current_devices

# Start Weston log tailer in background
if [ -f "$WESTON_LOG" ]; then
    echo -e "\n${YELLOW}[*] Spawning Weston Log Watcher (Tailing ${WESTON_LOG})...${NC}"
    # Start a background process that filters weston.log for libinput device logs
    tail -n 0 -F "$WESTON_LOG" 2>/dev/null | grep --line-buffered -E 'libinput|input device|configuring' | while read -r line; do
        if echo "$line" | grep -q -i 'remove'; then
            echo -e "${RED}[Weston Event]${NC} $line"
        else
            echo -e "${GREEN}[Weston Event]${NC} $line"
        fi
    done &
    TAIL_PID=$!
else
    # Background monitor if file is created later
    (
        while [ ! -f "$WESTON_LOG" ]; do
            sleep 2
        done
        echo -e "\n${YELLOW}[*] Weston log detected. Spawning Log Watcher...${NC}"
        tail -n 0 -F "$WESTON_LOG" 2>/dev/null | grep --line-buffered -E 'libinput|input device|configuring' | while read -r line; do
            if echo "$line" | grep -q -i 'remove'; then
                echo -e "${RED}[Weston Event]${NC} $line"
            else
                echo -e "${GREEN}[Weston Event]${NC} $line"
            fi
        done
    ) &
    TAIL_PID=$!
fi

# Cleanup on exit
cleanup() {
    echo -e "\n\n${YELLOW}[*] Terminating Diagnostic Monitor...${NC}"
    [ -n "$TAIL_PID" ] && kill "$TAIL_PID" 2>/dev/null
    exit 0
}
trap cleanup INT TERM

# Main Event Loop using inotifywait if available, otherwise falling back to stat polling
if [ -x /usr/bin/inotifywait ] || [ -x /bin/inotifywait ] || which inotifywait >/dev/null 2>&1; then
    echo -e "\n${GREEN}[*] inotifywait detected. Running real-time filesystem monitor...${NC}"
    echo -e "${CYAN}=====================================================================${NC}"
    
    # Watch /dev/input for creation/deletion of device nodes
    inotifywait -m -e create -e delete --format "%e %f" "$INPUT_DIR" 2>/dev/null | while read -r event file; do
        # We only care about event* and js* nodes
        case "$file" in
            event*|js*)
                if [ "$event" = "CREATE" ]; then
                    # Wait brief moment for udev rules to populate device properties
                    sleep 0.5
                    inspect_device_node "${INPUT_DIR}/$file"
                elif [ "$event" = "DELETE" ]; then
                    echo -e "\n${RED}[-] Device Node Removed: ${INPUT_DIR}/$file${NC}"
                    echo -e "------------------------------------------------------------"
                fi
                ;;
        esac
    done
else
    echo -e "\n${YELLOW}[!] inotifywait not found. Falling back to low-overhead stat-based polling...${NC}"
    echo -e "${CYAN}=====================================================================${NC}"
    
    # Polling fallback: count and compare files every 1 second
    PREV_LIST=""
    while true; do
        CURR_LIST=$(ls -1 "$INPUT_DIR" 2>/dev/null | grep -E '^event|^js')
        
        # Check for additions
        for item in $CURR_LIST; do
            if ! echo "$PREV_LIST" | grep -q -w "$item"; then
                if [ -n "$PREV_LIST" ]; then
                    sleep 0.5
                    inspect_device_node "${INPUT_DIR}/$item"
                fi
            fi
        done
        
        # Check for removals
        for item in $PREV_LIST; do
            if ! echo "$CURR_LIST" | grep -q -w "$item"; then
                echo -e "\n${RED}[-] Device Node Removed: ${INPUT_DIR}/$item${NC}"
                echo -e "------------------------------------------------------------"
            fi
        done
        
        PREV_LIST="$CURR_LIST"
        sleep 1
    done
fi
