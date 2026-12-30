package main

import (
	"context"
	"errors"
	"flag"
	"nova/sender/ble"
	"os/exec"
	"sync"
)

type RadioController interface {
	Start(context.Context, string, context.CancelCauseFunc) (func() error, error)
}
type owlyRadio struct{}

func (owlyRadio) Start(ctx context.Context, bin string, cancel context.CancelCauseFunc) (func() error, error) {
	return startRadio(ctx, bin, cancel)
}

var bleMode = flag.String("ble-mode", "auto", "auto/bluez (Owly), uart, off")
var blePort = flag.String("ble-uart", "/dev/ttyUSI0", "exclusive H4 UART")
var bleIBS = flag.Bool("ble-ibs", false, "QCA IBS handshake")

type wirelessKey struct{}
type wireless struct {
	noBLE       bool
	found, hold chan struct{}
	once, stop  sync.Once
}

func settings(ctx context.Context) *wireless { w, _ := ctx.Value(wirelessKey{}).(*wireless); return w }
func backend(ctx context.Context, bin string, args ...string) *exec.Cmd {
	if w := settings(ctx); w != nil && w.noBLE {
		args = append([]string{args[0], "--no-ble"}, args[1:]...)
	}
	return exec.CommandContext(ctx, bin, args...)
}
func (w *wireless) discovered() {
	if w != nil && w.found != nil {
		w.once.Do(func() { close(w.found) })
	}
}
func (w *wireless) accepted() {
	if w != nil && w.hold != nil {
		w.stop.Do(func() { close(w.hold) })
	}
}
func withBLE(ctx context.Context, mode string, c ble.Config) (context.Context, func() error, error) {
	w := &wireless{}
	ctx = context.WithValue(ctx, wirelessKey{}, w)
	noop := func() error { return nil }
	switch mode {
	case "auto", "bluez":
		return ctx, noop, nil
	case "off":
		w.noBLE = true
		return ctx, noop, nil
	case "uart":
		w.noBLE = true
		w.found = make(chan struct{})
		w.hold = make(chan struct{})
		ctx, cancel := context.WithCancelCause(ctx)
		done := make(chan error, 1)
		go func() {
			err := ble.Run(ctx, c, w.found, w.hold)
			if err != nil {
				cancel(err)
			}
			done <- err
		}()
		return ctx, func() error { cancel(nil); return <-done }, nil
	default:
		return nil, nil, errors.New("无效的 -ble-mode")
	}
}
