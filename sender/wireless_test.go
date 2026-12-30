package main

import (
	"context"
	"io"
	"nova/sender/ble"
	"strings"
	"testing"
	"time"
)

func TestWirelessModes(t *testing.T) {
	for _, mode := range []string{"auto", "bluez", "off"} {
		ctx, cleanup, e := withBLE(context.Background(), mode, ble.Config{})
		if e != nil {
			t.Fatal(e)
		}
		for _, op := range []string{"send", "browse"} {
			args := backend(ctx, "owly", op, "--to", "test").Args
			if (args[2] == "--no-ble") != (mode == "off") {
				t.Fatal(args)
			}
		}
		if e = cleanup(); e != nil {
			t.Fatal(e)
		}
	}
	if _, _, e := withBLE(context.Background(), "invalid", ble.Config{}); e == nil {
		t.Fatal("mode")
	}
}
func TestWirelessEvents(t *testing.T) {
	w := &wireless{found: make(chan struct{}), hold: make(chan struct{})}
	_, e := parseDiscovery(strings.NewReader("{\"event\":\"receiver\",\"id\":\"one\"}\n"), false, w.discovered)
	if e != nil {
		t.Fatal(e)
	}
	select {
	case <-w.found:
	default:
		t.Fatal("still rotating")
	}
	calls := 0
	p := progress{out: io.Discard, onAccept: w.accepted, onComplete: func(time.Duration) { calls++ }}
	io.WriteString(&p, "accepted\n1 / 2 bytes\r2 / 2 bytes\r2 / 2 bytes\r")
	select {
	case <-w.hold:
	default:
		t.Fatal("advertising during upload")
	}
	if calls != 1 {
		t.Fatal(calls)
	}
}
