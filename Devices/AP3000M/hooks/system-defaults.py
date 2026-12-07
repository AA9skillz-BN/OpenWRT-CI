#!/usr/bin/env python3
"""Configure AP3000M fresh-install system and Dnsmasq defaults without touching saved upgrades."""
import argparse
from pathlib import Path
import re

CONFIG_GENERATE = Path("package/base-files/files/bin/config_generate")
DHCP_CONF = Path("package/network/services/dnsmasq/files/dhcp.conf")

TZ_OLD = (
    "\t\tset system.@system[-1].timezone='GMT0'\n"
    "\t\tset system.@system[-1].zonename='UTC'\n"
)
TZ_NEW = (
    "\t\tset system.@system[-1].timezone='CST-8'\n"
    "\t\tset system.@system[-1].zonename='Asia/Shanghai'\n"
    "\t\tset system.@system[-1].cronloglevel='9'\n"
)
LOG_SIZE_OLD = "\t\tset system.@system[-1].log_size='128'\n"
LOG_SIZE_NEW = "\t\tset system.@system[-1].log_size='256'\n"
NET_GLOBALS_OLD = "\t\tset network.globals='globals'\n"
NET_GLOBALS_NEW = (
    "\t\tset network.globals='globals'\n"
    "\t\tset network.globals.packet_steering='1'\n"
)

NTP_SERVERS = (
    "ntp.aliyun.com",
    "ntp.tencent.com",
    "cn.pool.ntp.org",
    "time.cloudflare.com",
)
NTP_NEW = (
    "\t\tset system.ntp.enable_server='0'\n"
    + "".join(f"\t\tadd_list system.ntp.server='{srv}'\n" for srv in NTP_SERVERS)
)
NTP_PATTERN = re.compile(
    r"^\t\tset system\.ntp\.enable_server='0'\n(?:\t\tadd_list system\.ntp\.server='[^']+'\n)+",
    re.MULTILINE,
)


def patch_config_generate(source):
    # config_generate only runs when /etc/config/system is absent (fresh flash
    # or factory reset), so config-preserving sysupgrades keep user settings.
    text = source
    if TZ_NEW not in text:
        if text.count(TZ_OLD) != 1:
            raise ValueError("config_generate timezone anchors changed; review upstream")
        text = text.replace(TZ_OLD, TZ_NEW, 1)

    if LOG_SIZE_NEW not in text:
        if text.count(LOG_SIZE_OLD) != 1:
            raise ValueError("config_generate log_size anchor changed; review upstream")
        text = text.replace(LOG_SIZE_OLD, LOG_SIZE_NEW, 1)

    if NET_GLOBALS_NEW not in text:
        if text.count(NET_GLOBALS_OLD) != 1:
            raise ValueError("config_generate network.globals anchor changed; review upstream")
        text = text.replace(NET_GLOBALS_OLD, NET_GLOBALS_NEW, 1)

    matches = NTP_PATTERN.findall(text)
    if len(matches) != 1:
        raise ValueError("config_generate NTP server block changed; review upstream")
    text = NTP_PATTERN.sub(NTP_NEW, text, count=1)
    return text


DNS_UPSTREAMS = (
    "223.5.5.5",
    "119.29.29.29",
    "2400:3200::1",
)


def patch_dhcp_conf(source):
    # ImmortalWrt sets min_cache_ttl=3600, locking short-TTL CDN/DDNS records
    # for an hour; OpenWrt mainline omits min_cache_ttl. Normalize to 300s.
    text = source
    if not re.search(r"^\toption min_cache_ttl\t300[ \t]*$", text, re.MULTILINE):
        immortal_matches = re.findall(r"^\toption min_cache_ttl\t3600[ \t]*$", text, re.MULTILINE)
        if len(immortal_matches) == 1:
            text = re.sub(
                r"^\toption min_cache_ttl\t3600[ \t]*$",
                "\toption min_cache_ttl\t300",
                text,
                count=1,
                flags=re.MULTILINE,
            )
        else:
            cachesize_matches = re.findall(r"^\toption cachesize\t[0-9]+[ \t]*$", text, re.MULTILINE)
            if len(cachesize_matches) == 1 and "min_cache_ttl" not in text:
                text = re.sub(
                    r"^(\toption cachesize\t[0-9]+)[ \t]*$",
                    r"\1\n\toption min_cache_ttl\t300",
                    text,
                    count=1,
                    flags=re.MULTILINE,
                )
            else:
                raise ValueError("dhcp.conf cache anchors changed; review upstream")

    # Normalize cachesize to 8000 (OpenWrt mainline defaults to 1000) and raise
    # dnsforwardmax to 1000 alongside concurrent upstream querying and public DNS
    # (fresh install only; upgrades preserve user config).
    cachesize_matches = re.findall(r"^\toption cachesize\t[0-9]+[ \t]*$", text, re.MULTILINE)
    if len(cachesize_matches) != 1:
        raise ValueError("dhcp.conf cachesize anchor changed; review upstream")
    text = re.sub(
        r"^\toption cachesize\t[0-9]+[ \t]*$",
        "\toption cachesize\t8000",
        text,
        count=1,
        flags=re.MULTILINE,
    )

    additions = []
    if not re.search(r"^\toption dnsforwardmax\t1000[ \t]*$", text, re.MULTILINE):
        additions.append("\toption dnsforwardmax\t1000")
    if not re.search(r"^\toption allservers\t1[ \t]*$", text, re.MULTILINE):
        additions.append("\toption allservers\t1")
    for server in DNS_UPSTREAMS:
        if not re.search(
            rf"^\tlist server\t'?{re.escape(server)}'?(?:[ \t]*)$",
            text,
            re.MULTILINE,
        ):
            additions.append(f"\tlist server\t'{server}'")
    if additions:
        block = "\n".join(additions)
        text = re.sub(
            r"^(\toption min_cache_ttl\t300)[ \t]*$",
            rf"\1\n{block}",
            text,
            count=1,
            flags=re.MULTILINE,
        )
    return text


def configure(tree):
    cg_path = tree / CONFIG_GENERATE
    dhcp_path = tree / DHCP_CONF
    cg_patched = patch_config_generate(cg_path.read_text(encoding="utf-8"))
    dhcp_patched = patch_dhcp_conf(dhcp_path.read_text(encoding="utf-8"))
    cg_path.write_text(cg_patched, encoding="utf-8", newline="\n")
    dhcp_path.write_text(dhcp_patched, encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tree", type=Path, default=Path.cwd())
    args = parser.parse_args()
    configure(args.tree)
    print("AP3000M fresh-install defaults: CST-8/Asia/Shanghai, domestic NTP, cronloglevel=9, min_cache_ttl=300")


if __name__ == "__main__":
    main()
