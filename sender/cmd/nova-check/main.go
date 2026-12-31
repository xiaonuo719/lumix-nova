// nova-check inspects local kernel metadata without opening radios or photo files.
package main

import (
	"bufio"
	"compress/gzip"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"runtime"
	"slices"
	"strings"
)

const keys = "ARM64 ARM64_4K_PAGES BINFMT_ELF EPOLL FUTEX UNIX INET IPV6 PACKET TUN VETH CFG80211 MAC80211 ATH10K MMC BT BT_LE BT_HCIUART IKCONFIG_PROC DEVTMPFS DEVTMPFS_MOUNT"

func parse(r io.Reader) (map[string]string, error) {
	c := map[string]string{}
	for _, k := range strings.Fields(keys) {
		c[k] = "unknown"
	}
	found := false
	s := bufio.NewScanner(r)
	for s.Scan() {
		l := s.Text()
		var k, v string
		if strings.HasPrefix(l, "# CONFIG_") && strings.HasSuffix(l, " is not set") {
			k = strings.TrimSuffix(strings.TrimPrefix(l, "# CONFIG_"), " is not set")
			v = "n"
		} else if strings.HasPrefix(l, "CONFIG_") {
			k, v, _ = strings.Cut(strings.TrimPrefix(l, "CONFIG_"), "=")
		}
		if old, ok := c[k]; ok {
			if old != "unknown" || (v != "y" && v != "m" && v != "n") {
				return nil, fmt.Errorf("expected resolved .config, check CONFIG_%s", k)
			}
			c[k] = v
			found = true
		}
	}
	if err := s.Err(); err != nil {
		return nil, err
	}
	if !found {
		return nil, errors.New("no recognized kernel options")
	}
	return c, nil
}

func config(path string) (map[string]string, error) {
	f, e := os.Open(path)
	if e != nil {
		return nil, e
	}
	defer f.Close()
	r := bufio.NewReader(f)
	if b, _ := r.Peek(2); string(b) == "\x1f\x8b" {
		z, e := gzip.NewReader(r)
		if e != nil {
			return nil, e
		}
		defer z.Close()
		return parse(z)
	}
	return parse(r)
}

func state(path string, want os.FileMode) string {
	st, e := os.Stat(path)
	if os.IsNotExist(e) {
		return "absent"
	}
	if e != nil {
		return "unknown"
	}
	if st.Mode()&want != want {
		return "wrong-type"
	}
	return "present"
}

func names(dir, pattern string) []string {
	entries, e := os.ReadDir(dir)
	if e != nil {
		return nil
	}
	out := []string{}
	for _, ent := range entries {
		if ok, _ := filepath.Match(pattern, ent.Name()); ok {
			out = append(out, ent.Name())
		}
	}
	return out
}

func count(dir, pattern string) int {
	n := names(dir, pattern)
	if n == nil {
		return -1
	}
	return len(n)
}

type radio struct{ Driver, Bus string }

func link(path string) string {
	s, e := os.Readlink(path)
	if e != nil {
		return "unknown"
	}
	return filepath.Base(s)
}

func radios(root string) []radio {
	dir := root + "/sys/class/ieee80211"
	phys := names(dir, "phy*")
	if phys == nil {
		return nil
	}
	out := []radio{}
	for _, p := range phys {
		d := dir + "/" + p + "/device/"
		out = append(out, radio{link(d + "driver"), link(d + "subsystem")})
	}
	return out
}

func readTrim(path string) string {
	b, e := os.ReadFile(path)
	if e != nil {
		return "unknown"
	}
	return strings.TrimSpace(string(b))
}

type function struct{ Vendor, Device, Driver, Module string }

// A driver can have a different name from its module, or be built in.
// Only attribute a module through this function's live sysfs binding.
func sdioBinding(root, device string) (string, string) {
	driver := link(device + "driver")
	if driver == "unknown" {
		return driver, "unknown"
	}
	path := device + "driver/module"
	module := link(path)
	if module == "unknown" {
		return driver, "unknown"
	}
	target, err := os.Stat(path)
	expected, lookupErr := os.Stat(root + "/sys/module/" + module)
	if link(device+"driver") != driver {
		return "unknown", "unknown"
	}
	if err != nil || lookupErr != nil || !target.IsDir() || !os.SameFile(target, expected) {
		return driver, "unknown"
	}
	return driver, module
}

func sdio(root string) []function {
	dir := root + "/sys/bus/sdio/devices"
	ids := names(dir, "*")
	if ids == nil {
		return nil
	}
	out := []function{}
	for _, id := range ids {
		d := dir + "/" + id + "/"
		driver, module := sdioBinding(root, d)
		out = append(out, function{
			Vendor: readTrim(d + "vendor"), Device: readTrim(d + "device"),
			Driver: driver, Module: module,
		})
	}
	return out
}

type netInterface struct {
	Name      string `json:"name"`
	Driver    string `json:"driver"`
	OperState string `json:"operstate"`
	Wireless  bool   `json:"wireless"`
}

func netInterfaces(root string) []netInterface {
	dir := root + "/sys/class/net"
	entries, e := os.ReadDir(dir)
	if e != nil {
		return nil
	}
	out := []netInterface{}
	for _, ent := range entries {
		d := filepath.Join(dir, ent.Name())
		st, err := os.Stat(d)
		if err != nil || !st.IsDir() {
			continue
		}
		wireless := state(filepath.Join(d, "phy80211"), os.ModeDir) == "present" ||
			state(filepath.Join(d, "wireless"), os.ModeDir) == "present"
		out = append(out, netInterface{
			Name:      ent.Name(),
			Driver:    link(filepath.Join(d, "device", "driver")),
			OperState: readTrim(filepath.Join(d, "operstate")),
			Wireless:  wireless,
		})
	}
	return out
}

type devNode struct {
	Name  string `json:"name"`
	State string `json:"state"`
}

func ttyUSINodes(root string) []devNode {
	dir := root + "/dev"
	matches := names(dir, "ttyUSI*")
	if matches == nil {
		return nil
	}
	out := []devNode{}
	for _, n := range matches {
		out = append(out, devNode{
			Name:  n,
			State: state(filepath.Join(dir, n), os.ModeDevice|os.ModeCharDevice),
		})
	}
	return out
}

var wirelessModuleTargets = []string{
	"wlan.ko",
	"cfg80211.ko",
	"mac80211.ko",
	"btqca.ko",
	"hci_uart.ko",
}

func matchModule(name string) (string, bool) {
	base := name
	for _, ext := range []string{".xz", ".gz", ".zst"} {
		if strings.HasSuffix(base, ext) {
			base = strings.TrimSuffix(base, ext)
			break
		}
	}
	if slices.Contains(wirelessModuleTargets, base) {
		return base, true
	}
	return "", false
}

func wirelessModules(root string) map[string][]string {
	dir := root + "/lib/modules"
	st, err := os.Stat(dir)
	if err != nil || !st.IsDir() {
		return nil
	}
	walkRoot, err := filepath.EvalSymlinks(dir)
	if err != nil {
		walkRoot = dir
	}
	found := make(map[string][]string, len(wirelessModuleTargets))
	for _, t := range wirelessModuleTargets {
		found[t] = []string{}
	}
	_ = filepath.WalkDir(walkRoot, func(path string, d fs.DirEntry, walkErr error) error {
		if walkErr != nil {
			return nil
		}
		if d.IsDir() {
			if path != walkRoot && (d.Name() == "build" || d.Name() == "source") {
				return filepath.SkipDir
			}
			return nil
		}
		if target, ok := matchModule(d.Name()); ok {
			if rel, relErr := filepath.Rel(walkRoot, path); relErr == nil {
				found[target] = append(found[target], filepath.ToSlash(rel))
			}
		}
		return nil
	})
	for _, t := range wirelessModuleTargets {
		slices.Sort(found[t])
	}
	return found
}

var gate0Tools = []string{"iw", "ip", "bluetoothd", "btattach"}

func toolsOnPath(pathEnv string) map[string]string {
	out := make(map[string]string, len(gate0Tools))
	dirs := filepath.SplitList(pathEnv)
	for _, tool := range gate0Tools {
		status := "absent"
		for _, dir := range dirs {
			if dir == "" {
				continue
			}
			st, err := os.Stat(filepath.Join(dir, tool))
			if err == nil && st.Mode().IsRegular() && st.Mode()&0111 != 0 {
				status = "present"
				break
			}
		}
		out[tool] = status
	}
	return out
}

// Match the two published Panasonic board descriptions, never export raw DT
// strings. This is a consistency check, not proof of physical hardware.
func board(root string) string {
	for _, base := range []string{"/sys/firmware/devicetree/base/", "/proc/device-tree/"} {
		model, err := os.ReadFile(root + base + "model")
		compat, err2 := os.ReadFile(root + base + "compatible")
		if err != nil || err2 != nil || len(model) == 0 || len(compat) == 0 {
			continue
		}
		ids := strings.Split(string(compat), "\x00")
		if slices.Contains(ids, "linux,dummy-virt") {
			return "virt"
		}
		for _, id := range []string{"MC8223X", "MC8259"} {
			if strings.TrimSuffix(string(model), "\x00") == "Socionext pvc04v "+id &&
				slices.Contains(ids, "socionext,pvc04v-"+id+"-2ND") {
				return id
			}
		}
		return "other"
	}
	return "unknown"
}

func collectRuntime(root, pathEnv string) map[string]any {
	out := map[string]any{
		"source":              "runtime",
		"board_hint":          board(root),
		"arch":                runtime.GOARCH,
		"page_bytes":          os.Getpagesize(),
		"tun_node":            state(root+"/dev/net/tun", os.ModeDevice|os.ModeCharDevice),
		"dbus_socket":         state(root+"/run/dbus/system_bus_socket", os.ModeSocket),
		"ipv6_proc":           state(root+"/proc/net/if_inet6", 0),
		"radios":              radios(root),
		"net_interfaces":      netInterfaces(root),
		"bluetooth_count":     count(root+"/sys/class/bluetooth", "hci*"),
		"tty_usi_nodes":       ttyUSINodes(root),
		"sdio_functions":      sdio(root),
		"firmware_wlan":       names(root+"/lib/firmware", "wlan*"),
		"firmware_ar3k":       state(root+"/lib/firmware/ar3k", 0),
		"firmware_ar3k_count": count(root+"/lib/firmware/ar3k", "*"),
		"wireless_modules":    wirelessModules(root),
		"path_tools":          toolsOnPath(pathEnv),
	}
	if b, e := os.ReadFile(root + "/proc/sys/kernel/osrelease"); e == nil {
		out["kernel"] = strings.TrimSpace(string(b))
	}
	if c, e := config(root + "/proc/config.gz"); e == nil {
		out["options"] = c
	} else {
		out["config"] = "unavailable"
	}
	for _, m := range []string{"cfg80211", "mac80211", "wlan", "sdd", "sdhci_milbeaut", "ath10k_sdio", "tun", "btqca", "hci_uart"} {
		out["sys_module_"+m] = state(root+"/sys/module/"+m, os.ModeDir)
	}
	return out
}

func main() {
	path := flag.String("config", "", "inspect a resolved kernel config only (plain or gzip)")
	flag.Parse()
	if flag.NArg() != 0 {
		flag.Usage()
		os.Exit(2)
	}
	var out map[string]any
	if *path != "" {
		c, e := config(*path)
		if e != nil {
			fmt.Fprintln(os.Stderr, e)
			os.Exit(1)
		}
		out = map[string]any{
			"source":  "config",
			"options": c,
		}
	} else {
		out = collectRuntime("", os.Getenv("PATH"))
	}
	if e := json.NewEncoder(os.Stdout).Encode(out); e != nil {
		os.Exit(1)
	}
}
