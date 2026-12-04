#!/bin/sh
# SPDX-License-Identifier: MIT
# Shared FM350-GL (MTK T750) hardware identity, AT port lookup, and carrier APN helpers.
# Installed to /usr/share/ap3000m/fm350-common.sh and sourced by AP3000M runtime scripts.

FM350_USB_DEVICES_DIR="${FM350_USB_DEVICES_DIR:-/sys/bus/usb/devices}"
FM350_USB3_PORT_CANONICAL="/sys/devices/platform/soc/11200000.usb/usb2/2-0:1.0/usb2-port1"

fm350_is_reviewed_vid_pid() {
	case "${1:-}:${2:-}" in
		0e8d:7126|0e8d:7127) return 0 ;;
		*) return 1 ;;
	esac
}

fm350_dev_is_reviewed() {
	local dev="$1" v p
	[ -f "$dev/idVendor" ] && [ -f "$dev/idProduct" ] || return 1
	v=$(cat "$dev/idVendor" 2>/dev/null)
	p=$(cat "$dev/idProduct" 2>/dev/null)
	fm350_is_reviewed_vid_pid "$v" "$p"
}

fm350_is_ifc() {
	local interface parent
	# sysfs bus entries are symlinks to interfaces under their USB device.
	interface=$(readlink -f "$1" 2>/dev/null) || return 1
	parent="${interface%/*}"
	fm350_dev_is_reviewed "$parent"
}

fm350_usb_present() {
	local dev
	for dev in "${1:-$FM350_USB_DEVICES_DIR}"/*; do
		fm350_dev_is_reviewed "$dev" && return 0
	done
	return 1
}

fm350_find_at_port() {
	local root="${1:-$FM350_USB_DEVICES_DIR}" ifc node
	for ifc in "$root"/*:1.6 "$root"/*:1.2; do
		[ -d "$ifc" ] && fm350_is_ifc "$ifc" || continue
		for node in "$ifc"/ttyUSB*; do
			[ -e "$node" ] || continue
			printf '/dev/%s' "${node##*/}"
			return 0
		done
	done
	return 1
}

fm350_usb3_port_is_reviewed() {
	case "$(readlink -f "$1" 2>/dev/null)" in
		"$FM350_USB3_PORT_CANONICAL") return 0 ;;
		*) return 1 ;;
	esac
}

fm350_is_default_apn() {
	case "${1:-}" in
		""|ctnet|CTNET|cmnet|CMNET|3gnet|3GNET|cbnet|CBNET|ims|IMS) return 0 ;;
		*) return 1 ;;
	esac
}

fm350_apn_for_imsi() {
	case "${1:-}" in
		46000*|46002*|46004*|46007*|46008*|46020*) printf 'CMNET' ;;
		46003*|46005*|46011*|46012*|46013*) printf 'CTNET' ;;
		46001*|46006*|46009*|46010*) printf '3GNET' ;;
		46015*) printf 'CBNET' ;;
		*) return 1 ;;
	esac
}
