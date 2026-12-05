# SPDX-License-Identifier: MIT
# luci-theme-ap3000m —— AirPi AP3000M 专属现代极简玻璃 Bento 主题（明暗双模）

include $(TOPDIR)/rules.mk

PKG_NAME:=luci-theme-ap3000m
PKG_VERSION:=1.0.0
PKG_RELEASE:=1

PKG_LICENSE:=MIT
PKG_MAINTAINER:=AA9skillz-BN

include $(INCLUDE_DIR)/package.mk

define Package/$(PKG_NAME)
  SECTION:=luci
  CATEGORY:=LuCI
  SUBMENU:=4. Themes
  TITLE:=AirPi AP3000M Glass Bento 主题与 5G 仪表盘
  DEPENDS:=+luci-base +rpcd-mod-ucode
  PKGARCH:=all
endef

define Package/$(PKG_NAME)/description
  AirPi AP3000M 专属 LuCI 主题：现代极简玻璃 Bento 设计语言、明暗双模自适应、
  专属 5G CPE 登录页与侧边栏应用框架，零外链离线秒开。
endef

define Build/Prepare
	mkdir -p $(PKG_BUILD_DIR)
endef

define Build/Compile
endef

define Package/$(PKG_NAME)/conffiles
endef

define Package/$(PKG_NAME)/install
	$(INSTALL_DIR) $(1)/usr/share/ucode/luci/template/themes/ap3000m
	$(INSTALL_DATA) ./ucode/template/themes/ap3000m/header.ut \
		$(1)/usr/share/ucode/luci/template/themes/ap3000m/header.ut
	$(INSTALL_DATA) ./ucode/template/themes/ap3000m/footer.ut \
		$(1)/usr/share/ucode/luci/template/themes/ap3000m/footer.ut
	$(INSTALL_DATA) ./ucode/template/themes/ap3000m/sysauth.ut \
		$(1)/usr/share/ucode/luci/template/themes/ap3000m/sysauth.ut

	$(INSTALL_DIR) $(1)/www/luci-static/ap3000m
	$(INSTALL_DATA) ./htdocs/luci-static/ap3000m/cascade.css \
		$(1)/www/luci-static/ap3000m/cascade.css

	$(INSTALL_DIR) $(1)/www/luci-static/resources
	$(INSTALL_DATA) ./htdocs/luci-static/resources/menu-ap3000m.js \
		$(1)/www/luci-static/resources/menu-ap3000m.js

	$(INSTALL_DIR) $(1)/www/luci-static/resources/view/ap3000m-dash
	$(INSTALL_DATA) ./htdocs/luci-static/resources/view/ap3000m-dash/overview.js \
		$(1)/www/luci-static/resources/view/ap3000m-dash/overview.js
	$(INSTALL_DATA) ./htdocs/luci-static/resources/view/ap3000m-dash/overview.css \
		$(1)/www/luci-static/resources/view/ap3000m-dash/overview.css
	$(INSTALL_DATA) ./htdocs/luci-static/resources/view/ap3000m-dash/ap3000m-model.png \
		$(1)/www/luci-static/resources/view/ap3000m-dash/ap3000m-model.png

	$(INSTALL_DIR) $(1)/usr/share/luci/menu.d
	$(INSTALL_DATA) ./root/usr/share/luci/menu.d/luci-theme-ap3000m-dash.json \
		$(1)/usr/share/luci/menu.d/luci-theme-ap3000m-dash.json

	$(INSTALL_DIR) $(1)/usr/share/rpcd/acl.d
	$(INSTALL_DATA) ./root/usr/share/rpcd/acl.d/luci-theme-ap3000m-dash.json \
		$(1)/usr/share/rpcd/acl.d/luci-theme-ap3000m-dash.json

	$(INSTALL_DIR) $(1)/usr/share/rpcd/ucode
	$(INSTALL_DATA) ./root/usr/share/rpcd/ucode/ap3000m-dash.uc \
		$(1)/usr/share/rpcd/ucode/ap3000m-dash.uc

	$(INSTALL_DIR) $(1)/etc/uci-defaults
	$(INSTALL_BIN) ./root/etc/uci-defaults/30_luci-theme-ap3000m \
		$(1)/etc/uci-defaults/30_luci-theme-ap3000m
endef

define Package/$(PKG_NAME)/postinst
#!/bin/sh
[ -n "$${IPKG_INSTROOT}" ] && exit 0
( . /etc/uci-defaults/30_luci-theme-ap3000m ) && rm -f /etc/uci-defaults/30_luci-theme-ap3000m
rm -f /tmp/luci-indexcache* 2>/dev/null
rm -rf /tmp/luci-modulecache/* 2>/dev/null
/etc/init.d/rpcd reload >/dev/null 2>&1
exit 0
endef

$(eval $(call BuildPackage,$(PKG_NAME)))
