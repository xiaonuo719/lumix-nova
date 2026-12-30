package ble

import (
	"errors"
	"os"
	"syscall"
	"unsafe"
)

type uart struct {
	*os.File
	old syscall.Termios
}

func ioctl(fd uintptr, op uintptr, t *syscall.Termios) error {
	_, _, e := syscall.Syscall(syscall.SYS_IOCTL, fd, op, uintptr(unsafe.Pointer(t)))
	if e != 0 {
		return e
	}
	return nil
}
func (u *uart) Close() error {
	return errors.Join(ioctl(u.Fd(), syscall.TCSETS, &u.old), u.File.Close())
}
func openPort(c Config) (port, error) {
	fd, e := syscall.Open(c.Port, syscall.O_RDWR|syscall.O_CLOEXEC|syscall.O_NOCTTY|syscall.O_NONBLOCK|syscall.O_NOFOLLOW, 0)
	if e != nil {
		return nil, e
	}
	u := &uart{File: os.NewFile(uintptr(fd), c.Port)}
	if e = syscall.Flock(fd, syscall.LOCK_EX|syscall.LOCK_NB); e != nil {
		u.File.Close()
		return nil, e
	}
	if e = ioctl(uintptr(fd), syscall.TCGETS, &u.old); e != nil {
		u.File.Close()
		return nil, e
	}
	t := syscall.Termios{Cflag: syscall.CLOCAL | syscall.CREAD | syscall.CS8}
	t.Cc[syscall.VMIN] = 1
	if c.Baud == 3000000 {
		t.Cflag |= syscall.B3000000
	} else {
		t.Cflag |= syscall.B115200
	}
	if c.Flow {
		t.Cflag |= 1 << 31
	}
	if e = ioctl(uintptr(fd), syscall.TCSETS, &t); e != nil {
		u.File.Close()
		return nil, e
	}
	return u, nil
}
