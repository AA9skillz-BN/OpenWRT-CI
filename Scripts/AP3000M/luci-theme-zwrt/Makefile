# SPDX-License-Identifier: MIT
# luci-theme-zwrt —— ZWRT 极光玻璃旗舰主题（含内置主题与壁纸管理）
#
# 自包含包（不依赖 luci.mk），不挑机型，适用于 ImmortalWrt / OpenWrt LuCI 24.10+ / master。

include $(TOPDIR)/rules.mk

PKG_NAME:=luci-theme-zwrt
PKG_VERSION:=1.0.0
PKG_RELEASE:=1

PKG_LICENSE:=MIT
PKG_MAINTAINER:=AA9skillz-BN

include $(INCLUDE_DIR)/package.mk

define Package/$(PKG_NAME)
  SECTION:=luci
  CATEGORY:=LuCI
  SUBMENU:=4. Themes
  TITLE:=ZWRT Architectural Aurora Glass Theme
  DEPENDS:=+luci-base +rpcd-mod-ucode
  PKGARCH:=all
endef

define Package/$(PKG_NAME)/description
  ZWRT 原创极光玻璃 LuCI 主题：单容器通透画布架构、钛光蓝/极光青/星云紫/翡翠玉/香槟金
  五色硬件质感配色、明暗双模内置几何极光画布、本地 PC/移动端壁纸上传与模糊调节、
  快捷键命令面板，并原生兼容 AP3000M 5G 硬件仪表盘。
endef

define Build/Prepare
	mkdir -p $(PKG_BUILD_DIR)
endef

define Build/Compile
endef

define Package/$(PKG_NAME)/conffiles
/etc/config/zwrt
endef

define Package/$(PKG_NAME)/install
	$(INSTALL_DIR) $(1)/usr/share/ucode/luci/template/themes/zwrt
	$(INSTALL_DATA) ./ucode/template/themes/zwrt/header.ut \
		$(1)/usr/share/ucode/luci/template/themes/zwrt/header.ut
	$(INSTALL_DATA) ./ucode/template/themes/zwrt/footer.ut \
		$(1)/usr/share/ucode/luci/template/themes/zwrt/footer.ut
	$(INSTALL_DATA) ./ucode/template/themes/zwrt/sysauth.ut \
		$(1)/usr/share/ucode/luci/template/themes/zwrt/sysauth.ut

	$(INSTALL_DIR) $(1)/usr/share/ucode/luci/zwrt
	$(INSTALL_DATA) ./root/usr/share/ucode/luci/zwrt/config.uc \
		$(1)/usr/share/ucode/luci/zwrt/config.uc

	$(INSTALL_DIR) $(1)/www/luci-static/zwrt/css
	$(INSTALL_DIR) $(1)/www/luci-static/zwrt/wallpapers
	$(INSTALL_DATA) ./htdocs/luci-static/zwrt/cascade.css \
		$(1)/www/luci-static/zwrt/cascade.css
	$(INSTALL_DATA) ./htdocs/luci-static/zwrt/favicon.svg \
		$(1)/www/luci-static/zwrt/favicon.svg
	$(INSTALL_DATA) ./htdocs/luci-static/zwrt/zw-ui.js \
		$(1)/www/luci-static/zwrt/zw-ui.js
	for f in tokens base layout navigation container components background wallpaper dark responsive login; do \
		$(INSTALL_DATA) ./htdocs/luci-static/zwrt/css/$$f.css \
			$(1)/www/luci-static/zwrt/css/$$f.css; \
	done

	$(INSTALL_DIR) $(1)/www/luci-static/resources/view/zwrt
	$(INSTALL_DATA) ./htdocs/luci-static/resources/menu-zwrt.js \
		$(1)/www/luci-static/resources/menu-zwrt.js
	$(INSTALL_DATA) ./htdocs/luci-static/resources/view/zwrt/settings.js \
		$(1)/www/luci-static/resources/view/zwrt/settings.js

	$(INSTALL_DIR) $(1)/usr/share/luci/menu.d
	$(INSTALL_DATA) ./root/usr/share/luci/menu.d/luci-theme-zwrt.json \
		$(1)/usr/share/luci/menu.d/luci-theme-zwrt.json

	$(INSTALL_DIR) $(1)/usr/share/rpcd/acl.d
	$(INSTALL_DATA) ./root/usr/share/rpcd/acl.d/luci-theme-zwrt.json \
		$(1)/usr/share/rpcd/acl.d/luci-theme-zwrt.json

	$(INSTALL_DIR) $(1)/usr/share/rpcd/ucode
	$(INSTALL_DATA) ./root/usr/share/rpcd/ucode/zwrt-theme.uc \
		$(1)/usr/share/rpcd/ucode/zwrt-theme.uc

	$(INSTALL_DIR) $(1)/etc/config
	$(INSTALL_CONF) ./root/etc/config/zwrt \
		$(1)/etc/config/zwrt

	$(INSTALL_DIR) $(1)/etc/uci-defaults
	$(INSTALL_BIN) ./root/etc/uci-defaults/30_luci-theme-zwrt \
		$(1)/etc/uci-defaults/30_luci-theme-zwrt

	$(INSTALL_DIR) $(1)/lib/upgrade/keep.d
	$(INSTALL_DATA) ./root/lib/upgrade/keep.d/luci-theme-zwrt \
		$(1)/lib/upgrade/keep.d/luci-theme-zwrt
endef

define Package/$(PKG_NAME)/postinst
#!/bin/sh
[ -n "$${IPKG_INSTROOT}" ] && exit 0
if [ -x /etc/uci-defaults/30_luci-theme-zwrt ]; then
	/etc/uci-defaults/30_luci-theme-zwrt >/dev/null 2>&1 || true
fi
mkdir -p /www/luci-static/zwrt/wallpapers 2>/dev/null || true
rm -f /tmp/luci-indexcache* 2>/dev/null
rm -rf /tmp/luci-modulecache/* 2>/dev/null
/etc/init.d/rpcd reload >/dev/null 2>&1 || true
exit 0
endef

$(eval $(call BuildPackage,$(PKG_NAME)))
