package main

import (
	"compress/gzip"
	"encoding/json"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
)

func TestConfig(t *testing.T) {
	c, err := parse(strings.NewReader("CONFIG_TUN=y\n# CONFIG_ATH10K is not set\nCONFIG_CFG80211=m\nCONFIG_OTHER=y\n"))
	if err != nil || c["TUN"] != "y" || c["ATH10K"] != "n" || c["CFG80211"] != "m" || c["IPV6"] != "unknown" || c["OTHER"] != "" {
		t.Fatal(c, err)
	}
	if _, err = parse(strings.NewReader("CONFIG_CFG80211=y\nCONFIG_CFG80211=m\n")); err == nil {
		t.Fatal("ambiguous defconfig accepted")
	}
	if _, err = parse(strings.NewReader("invalid")); err == nil {
		t.Fatal("empty config accepted")
	}
}

func TestRuntime(t *testing.T) {
	root := t.TempDir()
	if state(root+"/missing", os.ModeDevice) != "absent" {
		t.Fatal("absent node")
	}
	if count(root+"/missing", "phy*") != -1 {
		t.Fatal("missing class")
	}
	dir := filepath.Join(root, "sys/class/ieee80211/phy0/device")
	if err := os.MkdirAll(dir, 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink("/sys/bus/sdio/drivers/example", dir+"/driver"); err != nil {
		t.Fatal(err)
	}
	if rows := radios(root); len(rows) != 1 || rows[0].Driver != "example" {
		t.Fatal(rows)
	}
	f, err := os.Create(root + "/config.gz")
	if err != nil {
		t.Fatal(err)
	}
	z := gzip.NewWriter(f)
	z.Write([]byte("CONFIG_TUN=y\n"))
	z.Close()
	f.Close()
	if c, e := config(root + "/config.gz"); e != nil || c["TUN"] != "y" {
		t.Fatal(c, e)
	}
	if state(root+"/config.gz", os.ModeDevice) != "wrong-type" {
		t.Fatal("regular file is not a TUN device")
	}
}

func TestSDIOWithoutPHY(t *testing.T) {
	root := t.TempDir()
	d := root + "/sys/bus/sdio/devices/mmc0:0001:1"
	if err := os.MkdirAll(d, 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink("/sys/bus/sdio/drivers/example", d+"/driver"); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(d+"/vendor", []byte("0x1234\n"), 0600); err != nil {
		t.Fatal(err)
	}
	got := sdio(root)
	if radios(root) != nil || len(got) != 1 || got[0].Vendor != "0x1234" || got[0].Device != "unknown" || got[0].Driver != "example" {
		t.Fatal(got)
	}
}

func TestSDIOBinding(t *testing.T) {
	root := t.TempDir()
	device := root + "/sys/bus/sdio/devices/mmc0:0001:1"
	driver := root + "/sys/bus/sdio/drivers/example"
	for _, dir := range []string{device, driver, root + "/sys/module/sdd", root + "/sys/module/wlan", root + "/sys/module/sdhci_milbeaut"} {
		if err := os.MkdirAll(dir, 0700); err != nil {
			t.Fatal(err)
		}
	}
	check := func(wantDriver, wantModule string) {
		t.Helper()
		report := collectRuntime(root, "")
		got := report["sdio_functions"].([]function)
		if len(got) != 1 || got[0].Driver != wantDriver || got[0].Module != wantModule {
			t.Fatalf("got %+v, want driver %s and module %s", got, wantDriver, wantModule)
		}
		for _, name := range []string{"sdd", "wlan", "sdhci_milbeaut"} {
			if report["sys_module_"+name] != "present" {
				t.Fatalf("missing independent sysfs state for %s", name)
			}
		}
	}

	// A loaded module is not proof of a binding. A driver may also be built in.
	check("unknown", "unknown")
	if err := os.Symlink("../../drivers/example", device+"/driver"); err != nil {
		t.Fatal(err)
	}
	check("example", "unknown")
	if err := os.Symlink("../../../../module/wlan", driver+"/module"); err != nil {
		t.Fatal(err)
	}
	check("example", "wlan")
	if err := os.Remove(driver + "/module"); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink("../../../../module/missing", driver+"/module"); err != nil {
		t.Fatal(err)
	}
	check("example", "unknown")
	// Matching basenames alone must not establish module ownership.
	if err := os.Remove(driver + "/module"); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(driver+"/wlan", 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink("wlan", driver+"/module"); err != nil {
		t.Fatal(err)
	}
	check("example", "unknown")
}

func TestBoard(t *testing.T) {
	root := t.TempDir()
	if got := board(root); got != "unknown" {
		t.Fatal(got)
	}
	d := root + "/sys/firmware/devicetree/base/"
	if err := os.MkdirAll(d, 0700); err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct{ model, compat, want string }{
		{"Socionext pvc04v MC8223X", "socionext,pvc04v-MC8223X-2ND\x00socionext,sc2006", "MC8223X"},
		{"Socionext pvc04v MC8259", "socionext,pvc04v-MC8259-2ND\x00socionext,sc2006", "MC8259"},
		{"Socionext pvc04v MC8223X", "socionext,sc2006", "other"},
		{"Socionext pvc04v MC8223X", "socionext,pvc04v-MC8223X-2ND-extra", "other"},
		{"PRIVATE", "socionext,pvc04v-MC8223X-2ND", "other"},
		{"linux,dummy-virt", "linux,dummy-virt", "virt"},
	} {
		for file, v := range map[string]string{"model": tc.model, "compatible": tc.compat} {
			if err := os.WriteFile(d+file, []byte(v+"\x00"), 0600); err != nil {
				t.Fatal(err)
			}
		}
		if got := board(root); got != tc.want {
			t.Errorf("got %q, want %q", got, tc.want)
		}
	}
}

func TestNetInterfaces(t *testing.T) {
	root := t.TempDir()
	if got := netInterfaces(root); got != nil {
		t.Fatalf("missing /sys/class/net: got %v, want nil", got)
	}

	netDir := filepath.Join(root, "sys/class/net")
	if err := os.MkdirAll(netDir, 0700); err != nil {
		t.Fatal(err)
	}
	if got := netInterfaces(root); got == nil || len(got) != 0 {
		t.Fatalf("empty /sys/class/net: got %#v, want empty slice", got)
	}

	// Regular files like bonding_masters must be ignored.
	if err := os.WriteFile(filepath.Join(netDir, "bonding_masters"), []byte("\n"), 0600); err != nil {
		t.Fatal(err)
	}

	// Virtual loopback interface (no device/driver, not wireless).
	loTarget := filepath.Join(root, "sys/devices/virtual/net/lo")
	if err := os.MkdirAll(loTarget, 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(loTarget, "operstate"), []byte("unknown\n"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(loTarget, filepath.Join(netDir, "lo")); err != nil {
		t.Fatal(err)
	}

	// Wireless interface backed by QCA wlan driver with phy80211 symlink.
	wlanTarget := filepath.Join(root, "sys/devices/sdio/net/wlan0")
	if err := os.MkdirAll(filepath.Join(wlanTarget, "device"), 0700); err != nil {
		t.Fatal(err)
	}
	phyDir := filepath.Join(root, "sys/class/ieee80211/phy0")
	if err := os.MkdirAll(phyDir, 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(phyDir, filepath.Join(wlanTarget, "phy80211")); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink("/sys/bus/sdio/drivers/wlan", filepath.Join(wlanTarget, "device/driver")); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(wlanTarget, "operstate"), []byte("up\n"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(wlanTarget, filepath.Join(netDir, "wlan0")); err != nil {
		t.Fatal(err)
	}

	// Wireless interface detected via legacy wireless/ dir.
	wextDir := filepath.Join(netDir, "wext0")
	if err := os.MkdirAll(filepath.Join(wextDir, "wireless"), 0700); err != nil {
		t.Fatal(err)
	}

	got := netInterfaces(root)
	want := []netInterface{
		{Name: "lo", Driver: "unknown", OperState: "unknown", Wireless: false},
		{Name: "wext0", Driver: "unknown", OperState: "unknown", Wireless: true},
		{Name: "wlan0", Driver: "wlan", OperState: "up", Wireless: true},
	}
	if !slices.Equal(got, want) {
		t.Fatalf("got %+v, want %+v", got, want)
	}
}

func TestTTYUSINodes(t *testing.T) {
	root := t.TempDir()
	if got := ttyUSINodes(root); got != nil {
		t.Fatalf("missing /dev: got %v, want nil", got)
	}
	devDir := filepath.Join(root, "dev")
	if err := os.MkdirAll(devDir, 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(devDir, "ttyAMA0"), nil, 0600); err != nil {
		t.Fatal(err)
	}
	if got := ttyUSINodes(root); got == nil || len(got) != 0 {
		t.Fatalf("no ttyUSI*: got %#v, want empty slice", got)
	}
	// Regular files cannot impersonate character devices.
	for _, n := range []string{"ttyUSI0", "ttyUSI1"} {
		if err := os.WriteFile(filepath.Join(devDir, n), nil, 0600); err != nil {
			t.Fatal(err)
		}
	}
	got := ttyUSINodes(root)
	want := []devNode{
		{Name: "ttyUSI0", State: "wrong-type"},
		{Name: "ttyUSI1", State: "wrong-type"},
	}
	if !slices.Equal(got, want) {
		t.Fatalf("got %+v, want %+v", got, want)
	}
	// Real Linux char device sanity check via symlink inside temp /dev.
	if st, err := os.Stat("/dev/null"); err == nil && st.Mode()&(os.ModeDevice|os.ModeCharDevice) == os.ModeDevice|os.ModeCharDevice {
		if err := os.Symlink("/dev/null", filepath.Join(devDir, "ttyUSI2")); err != nil {
			t.Fatal(err)
		}
		got = ttyUSINodes(root)
		if len(got) != 3 || got[2] != (devNode{Name: "ttyUSI2", State: "present"}) {
			t.Fatalf("char device symlink check failed: %+v", got)
		}
	}
}

func TestFirmwarePresence(t *testing.T) {
	root := t.TempDir()
	if got := names(root+"/lib/firmware", "wlan*"); got != nil {
		t.Fatalf("missing /lib/firmware: got %v, want nil", got)
	}
	if got := state(root+"/lib/firmware/ar3k", 0); got != "absent" {
		t.Fatalf("missing ar3k: got %q", got)
	}
	fw := filepath.Join(root, "lib/firmware")
	if err := os.MkdirAll(filepath.Join(fw, "wlan/qca_cld"), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(fw, "wlan_fw.bin"), nil, 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(fw, "other.bin"), nil, 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(filepath.Join(fw, "ar3k"), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(fw, "ar3k/rampatch_tlv_3.2.tlv"), nil, 0600); err != nil {
		t.Fatal(err)
	}
	gotWlan := names(root+"/lib/firmware", "wlan*")
	if !slices.Equal(gotWlan, []string{"wlan", "wlan_fw.bin"}) {
		t.Fatalf("firmware_wlan: got %v", gotWlan)
	}
	if got := state(root+"/lib/firmware/ar3k", 0); got != "present" {
		t.Fatalf("firmware_ar3k: got %q", got)
	}
	if got := count(root+"/lib/firmware/ar3k", "*"); got != 1 {
		t.Fatalf("firmware_ar3k_count: got %d", got)
	}
}

func TestWirelessModules(t *testing.T) {
	root := t.TempDir()
	if got := wirelessModules(root); got != nil {
		t.Fatalf("missing /lib/modules: got %v, want nil", got)
	}

	// Simulate usr-merged symlinked /lib/modules -> /usr/lib/modules.
	realMods := filepath.Join(root, "usr/lib/modules")
	if err := os.MkdirAll(filepath.Join(root, "lib"), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(realMods, filepath.Join(root, "lib/modules")); err != nil {
		t.Fatal(err)
	}

	files := []string{
		"wlan.ko",
		"4.19.124/kernel/net/wireless/cfg80211.ko",
		"4.19.124/kernel/net/mac80211/mac80211.ko.xz",
		"4.19.124/kernel/drivers/bluetooth/btqca.ko.gz",
		"4.19.124/kernel/drivers/bluetooth/hci_uart.ko.zst",
		"4.19.124/kernel/drivers/net/tun.ko",
		"4.19.124/build/wlan.ko",
		"4.19.124/source/cfg80211.ko",
	}
	for _, rel := range files {
		p := filepath.Join(realMods, rel)
		if err := os.MkdirAll(filepath.Dir(p), 0700); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(p, nil, 0600); err != nil {
			t.Fatal(err)
		}
	}

	got := wirelessModules(root)
	want := map[string][]string{
		"wlan.ko":     {"wlan.ko"},
		"cfg80211.ko": {"4.19.124/kernel/net/wireless/cfg80211.ko"},
		"mac80211.ko": {"4.19.124/kernel/net/mac80211/mac80211.ko.xz"},
		"btqca.ko":    {"4.19.124/kernel/drivers/bluetooth/btqca.ko.gz"},
		"hci_uart.ko": {"4.19.124/kernel/drivers/bluetooth/hci_uart.ko.zst"},
	}
	for k, w := range want {
		if !slices.Equal(got[k], w) {
			t.Errorf("module %s: got %v, want %v", k, got[k], w)
		}
	}
	if len(got) != len(want) {
		t.Fatalf("unexpected extra keys: %v", got)
	}

	// Empty modules directory should return empty slices for all 5 keys.
	emptyRoot := t.TempDir()
	if err := os.MkdirAll(filepath.Join(emptyRoot, "lib/modules"), 0700); err != nil {
		t.Fatal(err)
	}
	emptyGot := wirelessModules(emptyRoot)
	for _, k := range wirelessModuleTargets {
		if emptyGot[k] == nil || len(emptyGot[k]) != 0 {
			t.Errorf("empty %s: got %#v, want non-nil empty slice", k, emptyGot[k])
		}
	}
}

func TestToolsOnPath(t *testing.T) {
	bin1 := t.TempDir()
	bin2 := t.TempDir()

	// Real executable in bin1.
	if err := os.WriteFile(filepath.Join(bin1, "ip"), []byte("#!/bin/sh\n"), 0755); err != nil {
		t.Fatal(err)
	}
	// Symlink to executable in bin2.
	target := filepath.Join(bin2, "busybox")
	if err := os.WriteFile(target, []byte("#!/bin/sh\n"), 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(target, filepath.Join(bin2, "iw")); err != nil {
		t.Fatal(err)
	}
	// Non-executable file named bluetoothd must report absent.
	if err := os.WriteFile(filepath.Join(bin1, "bluetoothd"), []byte("not exec"), 0644); err != nil {
		t.Fatal(err)
	}
	// Some NAS directories inherit execute bits on creation. Enforce the fixture mode.
	if err := os.Chmod(filepath.Join(bin1, "bluetoothd"), 0644); err != nil {
		t.Fatal(err)
	}
	// Directory named btattach with +x must report absent.
	if err := os.Mkdir(filepath.Join(bin1, "btattach"), 0755); err != nil {
		t.Fatal(err)
	}

	got := toolsOnPath(bin1 + string(os.PathListSeparator) + bin2)
	want := map[string]string{
		"iw":         "present",
		"ip":         "present",
		"bluetoothd": "absent",
		"btattach":   "absent",
	}
	for k, w := range want {
		if got[k] != w {
			t.Errorf("tool %s: got %q, want %q", k, got[k], w)
		}
	}

	empty := toolsOnPath("")
	for _, k := range gate0Tools {
		if empty[k] != "absent" {
			t.Errorf("empty PATH tool %s: got %q, want absent", k, empty[k])
		}
	}
}

func TestCollectRuntimeJSON(t *testing.T) {
	root := t.TempDir()
	bin := t.TempDir()
	if err := os.WriteFile(filepath.Join(bin, "btattach"), []byte("#!/bin/sh\n"), 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(filepath.Join(root, "sys/module/btqca"), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(filepath.Join(root, "lib/firmware/ar3k"), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(filepath.Join(root, "lib/modules/4.19.124"), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(root, "lib/modules/4.19.124/wlan.ko"), nil, 0600); err != nil {
		t.Fatal(err)
	}

	raw, err := json.Marshal(collectRuntime(root, bin))
	if err != nil {
		t.Fatal(err)
	}
	var decoded map[string]any
	if err := json.Unmarshal(raw, &decoded); err != nil {
		t.Fatal(err)
	}
	for _, key := range []string{
		"source", "board_hint", "arch", "page_bytes",
		"net_interfaces", "tty_usi_nodes",
		"firmware_wlan", "firmware_ar3k", "firmware_ar3k_count",
		"wireless_modules", "path_tools",
		"sys_module_cfg80211", "sys_module_mac80211", "sys_module_wlan",
		"sys_module_tun", "sys_module_btqca", "sys_module_hci_uart",
	} {
		if _, ok := decoded[key]; !ok {
			t.Errorf("missing JSON key %q in %s", key, string(raw))
		}
	}
	if decoded["firmware_ar3k"] != "present" || decoded["sys_module_btqca"] != "present" || decoded["sys_module_hci_uart"] != "absent" {
		t.Fatalf("unexpected values: %s", string(raw))
	}
}
