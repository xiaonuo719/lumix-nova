// Package ble controls a dedicated, already initialized H4 LE controller.
package ble

import (
	"context"
	"crypto/rand"
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"os"
	"time"
)

type Config struct {
	Port                      string
	Baud, Version             int
	Flow, IBS, NonConnectable bool
}

func (c Config) Validate() error {
	if c.Version != 1 && c.Version != 3 {
		return errors.New("BLE version must be 1 or 3")
	}
	if c.Baud != 115200 && c.Baud != 3000000 {
		return errors.New("unsupported UART speed")
	}
	return nil
}
func Payload(version int, tag [3]byte) [27]byte {
	p := [27]byte{2, 1, 6, 23, 255, 76, 0, 5, 18}
	p[17] = byte(version)
	if version == 3 {
		p[9] = 64
		copy(p[10:], tag[:])
	}
	return p
}
func Frames(c Config) ([][]byte, error) {
	if err := c.Validate(); err != nil {
		return nil, err
	}
	var a [6]byte
	var tag [3]byte
	for {
		if _, e := rand.Read(a[:]); e != nil {
			return nil, e
		}
		a[5] &= 63
		if a != [6]byte{} && a != [6]byte{255, 255, 255, 255, 255, 63} {
			break
		}
	}
	if _, e := rand.Read(tag[:]); e != nil {
		return nil, e
	}
	p := Payload(c.Version, tag)
	data := make([]byte, 32)
	data[0] = 27
	copy(data[1:], p[:])
	params := []byte{160, 0, 160, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 7, 0}
	if c.NonConnectable {
		params[4] = 3
	}
	return [][]byte{off(), frame(5, a[:]), frame(6, params), frame(8, data), frame(10, []byte{1})}, nil
}
func frame(op byte, p []byte) []byte { return append([]byte{1, op, 32, byte(len(p))}, p...) }
func off() []byte                    { return frame(10, []byte{0}) }

type port interface {
	io.ReadWriter
	SetDeadline(time.Time) error
	Close() error
}
type controller struct {
	port
	cfg   Config
	awake bool
	limit time.Duration
}

func (h *controller) write(p []byte) error {
	n, e := h.Write(p)
	if e == nil && n != len(p) {
		return io.ErrShortWrite
	}
	return e
}

const idleRead = 0xffff

// Decode IBS only between H4 packets. Never treat payload bytes as control bytes.
func (h *controller) wait(op uint16) error {
	for {
		var b [4]byte
		if _, e := io.ReadFull(h, b[:1]); e != nil {
			if op == idleRead && errors.Is(e, os.ErrDeadlineExceeded) {
				return nil
			}
			return e
		}
		if op == idleRead {
			// Allow a complete packet even if the first byte arrived just before timeout.
			if e := h.SetDeadline(time.Now().Add(h.limit)); e != nil {
				return e
			}
		}
		if h.cfg.IBS {
			switch b[0] {
			case 0xfd:
				if op == idleRead {
					return h.write([]byte{0xfc})
				}
				if e := h.write([]byte{0xfc}); e != nil {
					return e
				}
				continue
			case 0xfc:
				if op == idleRead {
					return nil
				}
				if op == 0 {
					h.awake = true
					return nil
				}
				continue
			case 0xfe:
				h.awake = false
				if op == idleRead {
					return nil
				}
				continue
			}
		}
		switch b[0] {
		case 4:
			if _, e := io.ReadFull(h, b[:2]); e != nil {
				return e
			}
			p := make([]byte, int(b[1]))
			if _, e := io.ReadFull(h, p); e != nil {
				return e
			}
			if len(p) >= 4 && b[0] == 14 && binary.LittleEndian.Uint16(p[1:]) == op && op != 0 {
				if p[3] != 0 {
					return fmt.Errorf("HCI %04x status %02x", op, p[3])
				}
				return nil
			}
			if len(p) >= 4 && b[0] == 15 && binary.LittleEndian.Uint16(p[2:]) == op && p[0] != 0 {
				return fmt.Errorf("HCI status %02x", p[0])
			}
		case 2, 3:
			n := 4
			if b[0] == 3 {
				n = 3
			}
			if _, e := io.ReadFull(h, b[:n]); e != nil {
				return e
			}
			size := int(b[2])
			if n == 4 {
				size += int(b[3]) << 8
			}
			if _, e := io.CopyN(io.Discard, h, int64(size)); e != nil {
				return e
			}
		default:
			return fmt.Errorf("unexpected H4 type %02x", b[0])
		}
		if op == idleRead {
			return nil
		}
	}
}
func (h *controller) command(f []byte) error {
	if e := h.SetDeadline(time.Now().Add(h.limit)); e != nil {
		return e
	}
	if h.cfg.IBS && !h.awake {
		if e := h.write([]byte{0xfd}); e != nil {
			return e
		}
		if e := h.wait(0); e != nil {
			return fmt.Errorf("IBS wake: %w", e)
		}
	}
	if e := h.write(f); e != nil {
		return e
	}
	return h.wait(binary.LittleEndian.Uint16(f[1:]))
}

// Run owns the port until hold or cancellation. Discovery stops address rotation.
func Run(ctx context.Context, c Config, found, hold <-chan struct{}) error {
	if e := c.Validate(); e != nil {
		return e
	}
	p, e := openPort(c)
	if e != nil {
		return e
	}
	return (&controller{p, c, false, time.Second}).run(ctx, found, hold, 8*time.Second, 2500*time.Millisecond)
}
func (h *controller) run(ctx context.Context, found, hold <-chan struct{}, pulse, gap time.Duration) (err error) {
	defer func() { err = errors.Join(err, h.command(off()), h.Close()) }()
	var tick <-chan time.Time
	paused, seen := false, false
	retries := 0
	start := func() error {
		fs, e := Frames(h.cfg)
		if e != nil {
			return e
		}
		if paused {
			fs = fs[1:]
		}
		for _, f := range fs {
			select {
			case <-ctx.Done():
				return nil
			case <-hold:
				return nil
			default:
			}
			if e = h.command(f); e != nil {
				return e
			}
		}
		paused = false
		if retries < 2 && !seen {
			tick = time.After(pulse)
		} else {
			tick = nil
		}
		return nil
	}
	if err = start(); err != nil {
		return err
	}
	for {
		select {
		case <-ctx.Done():
			return nil
		case <-hold:
			return nil
		case <-found:
			found = nil
			seen = true
			tick = nil
		default:
			if err = h.SetDeadline(time.Now().Add(10 * time.Millisecond)); err != nil {
				return err
			}
			if err = h.wait(idleRead); err != nil {
				return err
			}
		case <-tick:
			if paused {
				retries++
				if err = start(); err != nil {
					return err
				}
			} else {
				if err = h.command(off()); err != nil {
					return err
				}
				paused = true
				tick = time.After(gap)
			}
		}
	}
}
