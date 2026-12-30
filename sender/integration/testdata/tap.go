// Lab fixture only. Hold a nonpersistent TAP open inside the ARM64 guest.
package main

import (
	"log"
	"os"
	"syscall"
	"time"
	"unsafe"
)

func main() {
	if os.Getppid() != 1 || os.Getenv("NOVA_VM") != "guest" {
		log.Fatal("guest init only")
	}
	f, err := os.OpenFile("/dev/net/tun", os.O_RDWR, 0)
	if err != nil {
		log.Fatal(err)
	}
	defer f.Close()
	var req struct {
		Name  [16]byte
		Flags uint16
		Pad   [22]byte
	}
	copy(req.Name[:], "awdl0")
	req.Flags = syscall.IFF_TAP | syscall.IFF_NO_PI
	if _, _, errno := syscall.Syscall(syscall.SYS_IOCTL, f.Fd(), syscall.TUNSETIFF, uintptr(unsafe.Pointer(&req))); errno != 0 {
		log.Fatal(errno)
	}
	time.Sleep(30 * time.Second)
}
