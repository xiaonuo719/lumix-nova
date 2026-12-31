// A simulated, already initialized H4 controller. Never opens a physical UART.
package main

import (
	"bytes"
	"fmt"
	"io"
	"os"
	"syscall"
	"time"
	"unsafe"
)

func check(err error) {
	if err != nil {
		panic(err)
	}
}

func ioctl(fd int, op uintptr, arg unsafe.Pointer) {
	if _, _, err := syscall.Syscall(syscall.SYS_IOCTL, uintptr(fd), op, uintptr(arg)); err != 0 {
		panic(err)
	}
}

func main() {
	if os.Getppid() != 1 || os.Getenv("NOVA_VM") != "guest" {
		panic("guest init only")
	}
	fd, err := syscall.Open("/dev/ptmx", syscall.O_RDWR|syscall.O_NONBLOCK|syscall.O_NOCTTY, 0)
	check(err)
	m := os.NewFile(uintptr(fd), "ptmx")
	defer m.Close()
	var n uint32
	ioctl(fd, syscall.TIOCSPTLCK, unsafe.Pointer(&n))
	ioctl(fd, syscall.TIOCGPTN, unsafe.Pointer(&n))
	name := fmt.Sprintf("/dev/pts/%d", n)
	slave, err := os.OpenFile(name, os.O_RDWR|syscall.O_NOCTTY, 0)
	check(err)
	defer slave.Close()
	term := func() (v syscall.Termios) {
		ioctl(int(slave.Fd()), syscall.TCGETS, unsafe.Pointer(&v))
		return
	}
	before := term()
	check(m.SetDeadline(time.Now().Add(45 * time.Second)))
	check(os.WriteFile("/tmp/uart", []byte(name), 0600))
	read := func(n int) []byte {
		b := make([]byte, n)
		_, err := io.ReadFull(m, b)
		check(err)
		return b
	}
	if read(1)[0] != 0xfd {
		panic("missing IBS wake")
	}
	_, err = m.Write([]byte{0xfc})
	check(err)
	// In the first session the receiver stays offline through both retry gaps.
	cycles := 1
	if os.Getenv("LATE_RECEIVER") == "yes" {
		cycles = 3
	}
	commands := [][2]byte{{10, 1}, {5, 6}, {6, 15}, {8, 32}, {10, 1}}
	var enabled, disabled time.Time
	for i := 0; i <= cycles*len(commands); i++ {
		step := i % len(commands)
		cmd := commands[step]
		op, length := cmd[0], cmd[1]
		if !bytes.Equal(read(4), []byte{1, op, 32, length}) {
			panic("bad H4 command sequence")
		}
		payload := read(int(length))
		if op == 8 && (!bytes.Equal(payload[:10], []byte{27, 2, 1, 6, 23, 255, 76, 0, 5, 18}) || payload[18] != 3) {
			panic("bad advertisement")
		}
		if op == 10 && (payload[0] > 1 || (payload[0] == 1) != (step == 4)) {
			panic("wrong advertising state")
		}
		if step == 0 && i > 0 && i < cycles*len(commands) {
			if time.Since(enabled) < 8*time.Second {
				panic("advertising stopped early")
			}
			disabled = time.Now()
		}
		if step == 4 {
			if !disabled.IsZero() && time.Since(disabled) < 2500*time.Millisecond {
				panic("short retry gap")
			}
			enabled = time.Now()
		}
		_, err = m.Write([]byte{4, 14, 4, 1, op, 32, 0})
		check(err)
		if cycles == 3 && i == cycles*len(commands)-1 {
			check(os.WriteFile("/tmp/late-ready", []byte("ready\n"), 0600))
			fmt.Println("BLE_REPULSE_PASS")
		}
	}
	for i := 0; i < 100; i++ {
		if term() == before && syscall.Flock(int(slave.Fd()), syscall.LOCK_EX|syscall.LOCK_NB) == nil {
			fmt.Println("BLE_PTY_RESTORED")
			return
		}
		time.Sleep(10 * time.Millisecond)
	}
	panic("UART not restored")
}
