package ble

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"io"
	"net"
	"os"
	"syscall"
	"testing"
	"time"
	"unsafe"
)

func TestFrames(t *testing.T) {
	for _, v := range []int{1, 3} {
		want := [27]byte{2, 1, 6, 23, 255, 76, 0, 5, 18, 17: byte(v)}
		if v == 3 {
			want[9] = 64
			copy(want[10:], []byte{1, 2, 3})
		}
		if Payload(v, [3]byte{1, 2, 3}) != want {
			t.Fatal(v)
		}
		for i := 0; i < 100; i++ {
			f, e := Frames(Config{Version: v, Baud: 115200, NonConnectable: true})
			if e != nil || f[1][9]&192 != 0 || f[2][8] != 3 || len(f[3]) != 36 {
				t.Fatal(f, e)
			}
		}
	}
}
func TestWakeTimeout(t *testing.T) {
	a, b := net.Pipe()
	defer a.Close()
	defer b.Close()
	go b.Read(make([]byte, 1))
	h := controller{a, Config{IBS: true}, false, time.Millisecond * 30}
	if e := h.command(off()); !os.IsTimeout(unwrap(e)) {
		t.Fatal(e)
	}
}
func unwrap(e error) error {
	if w, ok := e.(interface{ Unwrap() error }); ok {
		return w.Unwrap()
	}
	return e
}
func newPTY(t *testing.T) (*os.File, Config, func() syscall.Termios) {
	t.Helper()
	fd, e := syscall.Open("/dev/ptmx", syscall.O_RDWR|syscall.O_NONBLOCK|syscall.O_NOCTTY, 0)
	if e != nil {
		t.Fatal(e)
	}
	m := os.NewFile(uintptr(fd), "master")
	t.Cleanup(func() { m.Close() })
	var n uint32
	for _, op := range []uintptr{syscall.TIOCSPTLCK, syscall.TIOCGPTN} {
		if _, _, err := syscall.Syscall(syscall.SYS_IOCTL, uintptr(fd), op, uintptr(unsafe.Pointer(&n))); err != 0 {
			t.Fatal(err)
		}
	}
	cfg := Config{Port: fmt.Sprintf("/dev/pts/%d", n), Baud: 3000000, Version: 3, IBS: true}
	slave, e := os.OpenFile(cfg.Port, os.O_RDWR|syscall.O_NOCTTY, 0)
	if e != nil {
		t.Fatal(e)
	}
	t.Cleanup(func() { slave.Close() })
	term := func() (v syscall.Termios) {
		if e := ioctl(slave.Fd(), syscall.TCGETS, &v); e != nil {
			t.Fatal(e)
		}
		return
	}
	return m, cfg, term
}

func TestPTYTimeoutRecovery(t *testing.T) {
	_, cfg, term := newPTY(t)
	before := term()
	p, err := openPort(cfg)
	if err != nil {
		t.Fatal(err)
	}
	active := term()
	if active == before {
		p.Close()
		t.Fatal("test did not change serial settings")
	}
	if second, err := openPort(cfg); !errors.Is(err, syscall.EWOULDBLOCK) {
		if second != nil {
			second.Close()
		}
		p.Close()
		t.Fatalf("expected exclusive UART ownership, got %v", err)
	}
	if term() != active {
		p.Close()
		t.Fatal("second session changed UART settings")
	}

	// The simulated controller never acknowledges wake or shutdown.
	h := controller{p, cfg, false, 50 * time.Millisecond}
	err = h.run(context.Background(), nil, nil, time.Second, time.Second)
	if !errors.Is(err, os.ErrDeadlineExceeded) {
		t.Fatalf("expected timeout, got %v", err)
	}
	if term() != before {
		t.Fatal("settings not restored after timeout")
	}
	next, err := openPort(cfg)
	if err != nil {
		t.Fatalf("reopen after timeout: %v", err)
	}
	if err := next.Close(); err != nil {
		t.Fatal(err)
	}
	if term() != before {
		t.Fatal("settings changed after second session")
	}
}

func TestPTY(t *testing.T) {
	m, cfg, term := newPTY(t)
	before := term()
	p, e := openPort(cfg)
	if e != nil {
		t.Fatal(e)
	}
	h := controller{p, cfg, false, time.Second}
	hold := make(chan struct{})
	done := make(chan error, 1)
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	go func() { done <- h.run(ctx, nil, hold, 20*time.Millisecond, 10*time.Millisecond) }()
	m.SetDeadline(time.Now().Add(3 * time.Second))
	read := func(n int) []byte {
		b := make([]byte, n)
		if _, e := io.ReadFull(m, b); e != nil {
			t.Fatal(e)
		}
		return b
	}
	var addr, tag []byte
	for i := 0; i < 16; i++ {
		if i == 0 || i == 1 {
			if read(1)[0] != 253 {
				t.Fatal("wake")
			}
			m.Write([]byte{253})
			if read(1)[0] != 252 {
				t.Fatal("ack")
			}
			m.Write([]byte{252})
		}
		b := read(4)
		v := read(int(b[3]))
		if b[0] != 1 || b[1] != []byte{10, 5, 6, 8, 10}[i%5] || b[2] != 32 {
			t.Fatal(i, b)
		}
		switch b[1] {
		case 5:
			if bytes.Equal(v, addr) {
				t.Fatal("address")
			}
			addr = v
		case 8:
			if bytes.Equal(tag, v[11:14]) {
				t.Fatal("tag")
			}
			tag = v[11:14]
		case 10:
			if (v[0] == 1) != (i%5 == 4) {
				t.Fatal(i, v)
			}
		}
		if i == 0 {
			m.Write([]byte{254, 4, 255, 3, 252, 253, 254})
		}
		m.Write([]byte{4, 14, 4, 1, b[1], 32, 0})
		if i == 14 {
			m.Write([]byte{253})
			if read(1)[0] != 252 {
				t.Fatal("IBS idle ACK")
			}
			time.Sleep(50 * time.Millisecond)
			close(hold)
		}
	}
	if e := <-done; e != nil {
		t.Fatal(e)
	}
	if term() != before {
		t.Fatal("termios")
	}
}
