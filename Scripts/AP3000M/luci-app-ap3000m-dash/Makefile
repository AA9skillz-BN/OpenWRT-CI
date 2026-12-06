# SPDX-License-Identifier: MIT
# luci-app-ap3000m-dash —— AirPi AP3000M 5G 硬件状态仪表盘（原生适配 Aurora 主题）
#
# 刻意不依赖 luci.mk（与 luci-app-ap3000m-ota 同样的自包含做法），只需要 luci-base +
# rpcd-mod-ucode；前端遵循官方 Aurora CSS 变量（兼顾明暗双模、自定义圆角与壁纸毛玻璃）。

include $(TOPDIR)/rules.mk

PKG_NAME:=luci-app-ap3000m-dash
PKG_VERSION:=1.0.0
PKG_RELEASE:=1

PKG_LICENSE:=MIT
PKG_MAINTAINER:=AA9skillz-BN

include $(INCLUDE_DIR)/package.mk

define Package/$(PKG_NAME)
  SECTION:=luci
  CATEGORY:=LuCI
  SUBMENU:=3. Applications
  TITLE:=AirPi AP3000M 5G 硬件仪表盘
  DEPENDS:=+luci-base +rpcd-mod-ucode
  PKGARCH:=all
endef

define Package/$(PKG_NAME)/description
  AirPi AP3000M 5G CPE 状态仪表盘：展示实拍硬件数字孪生、5G 射频遥测、
  物理网口链路、多点温控与风扇占空比、实时流量示波器及活跃终端，原生适配 Aurora 主题。
endef

define Build/Prepare
	mkdir -p $(PKG_BUILD_DIR)
endef

define Build/Compile
endef

define Package/$(PKG_NAME)/conffiles
endef

define Package/$(PKG_NAME)/install
	$(INSTALL_DIR) $(1)/www/luci-static/resources/view/ap3000m-dash
	$(INSTALL_DATA) ./htdocs/luci-static/resources/view/ap3000m-dash/overview.js \
		$(1)/www/luci-static/resources/view/ap3000m-dash/overview.js
	$(INSTALL_DATA) ./htdocs/luci-static/resources/view/ap3000m-dash/overview.css \
		$(1)/www/luci-static/resources/view/ap3000m-dash/overview.css
	$(INSTALL_DATA) ./htdocs/luci-static/resources/view/ap3000m-dash/ap3000m-model.png \
		$(1)/www/luci-static/resources/view/ap3000m-dash/ap3000m-model.png

	$(INSTALL_DIR) $(1)/usr/share/luci/menu.d
	$(INSTALL_DATA) ./root/usr/share/luci/menu.d/luci-app-ap3000m-dash.json \
		$(1)/usr/share/luci/menu.d/luci-app-ap3000m-dash.json

	$(INSTALL_DIR) $(1)/usr/share/rpcd/acl.d
	$(INSTALL_DATA) ./root/usr/share/rpcd/acl.d/luci-app-ap3000m-dash.json \
		$(1)/usr/share/rpcd/acl.d/luci-app-ap3000m-dash.json

	$(INSTALL_DIR) $(1)/usr/share/rpcd/ucode
	$(INSTALL_DATA) ./root/usr/share/rpcd/ucode/ap3000m-dash.uc \
		$(1)/usr/share/rpcd/ucode/ap3000m-dash.uc
endef

define Package/$(PKG_NAME)/postinst
#!/bin/sh
[ -n "$${IPKG_INSTROOT}" ] && exit 0
rm -f /tmp/luci-indexcache* 2>/dev/null
rm -rf /tmp/luci-modulecache/* 2>/dev/null
/etc/init.d/rpcd reload >/dev/null 2>&1
exit 0
endef

$(eval $(call BuildPackage,$(PKG_NAME)))
