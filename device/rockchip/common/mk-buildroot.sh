#!/bin/bash

COMMON_DIR=$(cd `dirname $0`; pwd)
if [ -h $0 ]
then
        CMD=$(readlink $0)
        COMMON_DIR=$(dirname $CMD)
fi
cd $COMMON_DIR
cd ../../..
TOP_DIR=$(pwd)
BOARD_CONFIG=$1
source $BOARD_CONFIG
if [ -z $RK_CFG_BUILDROOT ]
then
        echo "RK_CFG_BUILDROOT is empty, skip building buildroot rootfs!"
        exit 0
fi
source $TOP_DIR/buildroot/build/envsetup.sh $RK_CFG_BUILDROOT

# Audit Buildroot configuration before initiating target compilation
LINTER_BIN="$TOP_DIR/check_buildroot_config.sh"
BR_CONFIG="$TARGET_OUTPUT_DIR/.config"

if [ -f "$LINTER_BIN" ] && [ -f "$BR_CONFIG" ]; then
    echo "==> Auditing Buildroot configurations against RK3128 specifications..."
    "$LINTER_BIN" "$BR_CONFIG"
    
    if [ $? -ne 0 ]; then
        echo "ERROR: Buildroot .config fails architectural requirements. Aborting compilation!"
        exit 1
    fi
fi

make
if [ $? -ne 0 ]; then
    exit 1
fi
echo "pack buildroot image at: $TOP_DIR/buildroot/output/$RK_CFG_BUILDROOT/images/rootfs.$RK_ROOTFS_TYPE"
